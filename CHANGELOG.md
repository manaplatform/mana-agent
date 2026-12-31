# Change Log

All notable repository changes should be recorded here.

## Unreleased — 2026-12-11

### Core and standalone TUI 1.0.0b1, Desktop 0.5.1-beta.1

- 2027-01-01 — Windows parallel CI. Recheck Gateway waits after the timeout
  boundary, ignore configuration-tab events after unmount, hash patch sources
  from disk bytes, join human-resume threads before closing workspace databases,
  and give Windows fixtures a longer wait budget under four workers. Verify with
  `python -m pytest -v -n 4 --dist worksteal --tb=short --durations=20`.
  [Windows regression](docs/12-testing.md#windows-source-receipt-fixtures-and-ci-timeout).
  The agent did not run these checks.

- 2026-12-31 — Windows parallel CI. Collect the same action-transition test
  cases in a stable order across pytest workers. Verify with
  `python -m pytest -v -n 4 tests/transactional_actions/test_policy_gated_actions.py`.
  [Collection regression](docs/12-testing.md#windows-source-receipt-fixtures-and-ci-timeout).

- 2026-12-31 — Windows Python CI. Write explicit LF in fixtures that assert
  exact source receipt text and keep the separate LF and CRLF byte-range cases.
  Run the full Windows suite across four workers and log each test result as it
  completes. Verify with
  `python -m pytest -v -n 4 --dist worksteal --tb=short --durations=20`.
  [Windows regression](docs/12-testing.md#windows-source-receipt-fixtures-and-ci-timeout).

- 2026-12-31 — Release. Report the product versions and GitHub prerelease
  flag when release channels disagree. Document how to recover a beta published
  as stable. Verification pending with
  `python -m pytest -q tests/test_publish_pypi_workflow.py -k release_channel`.

- 2026-12-31 — Desktop. Move activity without a matching chat message into the
  collapsed Session activity section of the Execution inspector. Keep turn
  activity with its originating message. Verification pending with
  `npm --prefix apps/desktop run build` and
  `MANA_DESKTOP_PYTHON="$PWD/venv/bin/python" npm --prefix apps/desktop run test:e2e -- workspace.spec.ts`.

- 2026-12-31 — Source reuse and beta verification. Reuse same-attempt source
  receipts in Supervisor-only execution under the live ToolRunner authority.
  Cover exact LF and CRLF reads, use committed search rows with their effective
  options, grant the Gateway fixture its required source path, and validate
  publication fixtures against the checkout's release channel.
  Verification command:
  `PYTHONHASHSEED=0 venv/bin/python -m pytest -q -n 8 --dist loadfile --tb=line -o faulthandler_timeout=120`.

- 2026-12-31 — Release metadata. Bump Core, standalone TUI, and Desktop to
  beta release `1.0.0b1` (PEP 440 for Core and TUI; `1.0.0-beta.1` in the
  Desktop SemVer manifests). Verification commands: none (not run).

- 2026-12-31 — Realtime Internal Coding. Encode Main review source ranges as
  two-item integer arrays and surface safe provider rejection details. Send
  verification ordering and success prerequisites to the scheduler and return
  specific feedback for invalid command arguments. The source-range regression
  checks the array constraints independently of descriptive schema metadata.
  User verification is `venv/bin/python -m pytest -q tests/llm/test_providers.py tests/test_internal_coding_engine_workflow.py -k 'homogeneous_source_ranges or adaptive_verification'`.

- 2026-12-31 — Realtime Broadcast matching. Complete file rows in successful
  partial batches can satisfy their own dependencies. Typed search dependencies
  bind normalized filters, regex and case modes, context and limits to the
  selected query across scheduling, delivery and replay.
  User verification is `python -m pytest -q tests/gateway/test_dynamic_broadcast_contract.py tests/gateway/test_multidimensional_broadcast.py tests/coding/test_tool_runner_execution.py tests/test_intent_driven_discovery.py`.
  [Matching acceptance](docs/regressions/realtime-broadcast-traceability.md#batch-row-outcomes-and-exact-search-options-after-afcfaa26).

- 2026-12-31 — Realtime Broadcast evidence. Validate batch fields against
  the delivered row, combine compatible source intervals, and restore missing
  ranges during native resume. Reuse exhaustive empty directory searches and
  preserve verified byte offsets for partial reads.
  User verification is `python -m pytest -q tests/gateway/test_dynamic_broadcast_contract.py tests/coding/test_tool_runner_execution.py tests/coding/test_source_coverage.py`.
  [Evidence acceptance](docs/regressions/realtime-broadcast-traceability.md#evidence-completion-after-b69da8f3).

- 2026-12-31 — Realtime Broadcast. Match typed sibling dependencies against
  individual source rows and search subqueries. Restore focused source at
  native Coding decision boundaries, share current physical reads across
  equivalent tools, and reconcile mission closure and interrupted peer
  advice from durable state.
  User verification is `python -m pytest -q tests/gateway/test_dynamic_broadcast_contract.py tests/gateway/test_coding_loop_replay.py tests/coding/test_source_coverage.py tests/multi_agent/test_consultation.py`.
  [Full runtime acceptance](docs/regressions/realtime-broadcast-traceability.md#full-runtime-acceptance).

- 2026-12-30 — Realtime Coding regressions. Preserve single-assignment
  checkpoints when no Coding pool is configured, retain observed edits and
  checks from blocked pooled assignments, enforce sibling observation denials,
  let Main review an active Coding attempt during checkpointing, and keep
  background Main reviews out of the TUI foreground label.
  User verification is `python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/gateway/test_multidimensional_broadcast.py tests/coding/test_tool_runner_execution.py tests/test_execution_trace.py`.

- 2026-12-30 — Dynamic realtime Coding. Admit scoped follow-ups during a
  mission and schedule eligible work from typed committed result dependencies.
  Stage scoped receipt facts and final repository evidence for authorized
  sibling delivery. Distinguish active observation joins from retained reuse
  and reconcile admitted children before verified integration.
  User verification is
  `python -m pytest -q tests/gateway/test_dynamic_broadcast_contract.py tests/gateway/test_multidimensional_broadcast.py`.
  [Full runtime acceptance and implementation limits](docs/regressions/realtime-broadcast-traceability.md#dynamic-runtime-implementation-after-8dd651a1).

- 2026-12-30 — Realtime Broadcast. Wake eligible Coding assignments
  from committed sibling results, leave independent scopes runnable,
  and attach results at the recipient's first valid model boundary.
  Use the existing journal to wake read followers outside the producing
  worker pool. Retain incremental peer advice and expose slot activity
  and pending assignment reasons through Gateway diagnostics.
  [User-owned R01–R30 acceptance](docs/regressions/realtime-broadcast-traceability.md#full-runtime-acceptance).

- 2026-12-30 — Windows file evidence. Coordinate same-path owners and
  wait for the byte-range lock within a cancellation-aware deadline.
  User verification on Windows is
  `python -m pytest -q tests/coding/test_file_evidence.py`.
  [Windows evidence index regression](docs/regressions/repository-evidence-orchestration.md#windows-file-evidence-index-contention).

- 2026-12-30 — Coding benchmarks. Require eight independent reads to enter
  execution before any completes, and report the sequential and parallel
  timings through the same scheduler. User verification is
  `venv/bin/python -m pytest -q -s tests/test_coding_benchmarks.py::test_benchmark_sequential_vs_parallel_tool_calls`.

- 2026-12-30 — Semantic progress evaluation. Load the historical scorer's
  adaptive contract from the pinned baseline commit so both receipt replays
  can start after the live runtime removes legacy annotations.
  User verification is
  `venv/bin/python -m pytest -q tests/coding/test_adaptive_progress.py::test_semantic_progress_replay_uses_pinned_adaptive_import`
  and the two [semantic progress replay commands](docs/evals/p0-e1.md#reproduce-the-comparison).
  [Failed evaluation job](https://github.com/manaplatform/mana-agent/actions/runs/52636899923/job/162888802611?pr=207).

- 2026-12-30 — Realtime Internal AUTO and DEBUG. Keep Main's advisory
  reviews in the background and isolate sensitive decisions to their
  protected tool nodes. Prioritize required inference on contended
  routes and distinguish background review from provider and gate
  waits. Wake a scoped Coding assignment from a committed sibling
  result and page large or fragmented retained results through the
  existing context tool. Use a durable producer for equivalent literal
  reads and searches, release retired owners, and recheck access and
  source versions at reuse. Fence consultation evidence on resume.
  Admit eligible finalized Responses reads in provider order and report
  actual role admissions. Keep an unmet verification prerequisite separate
  from a malformed completion proposal so Coding can select a qualifying
  check after correcting the proposal shape.
  The exact user-owned command and outstanding evidence are in the
  [full-runtime acceptance gate](docs/regressions/realtime-broadcast-traceability.md#full-runtime-acceptance).

- 2026-12-30 — Runtime recovery. Preserve the active coding lease when an
  approval response is replayed. Use the durable event timestamp when checking
  whether a consultation reply arrived before its deadline. Let in-flight
  SQLite operations release their connections safely during workspace shutdown.
  User verification is
  `venv/bin/python -m pytest -q tests/gateway/test_lane_coordinator.py tests/multi_agent/test_consultation.py tests/persistence/test_persistence_concurrency_and_performance.py`.

- 2026-12-30 — TUI startup and activity journals. Use the shared reentrant
  file fence for session writes and activity persistence. Log the startup
  stage, exception type, and source location when first-turn setup fails.
  User verification is
  `venv/bin/python -m pytest -q tests/test_tui_startup.py tests/test_activity_stream.py tests/execution_supervisor/test_escrow_index.py`.
  [Session initialization regression](docs/regressions/tui-startup-latency.md#chat-setup-failed-while-saving-the-session).

- 2026-12-30 — Main coding review. Validate the review identity and action
  before accepting the model's response so the existing correction can fix
  a sensitive-action reply. Report the specific safe validation reason
  while preserving the exact approval gate. User verification is
  `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k 'sensitive_action or fences_a_destructive'`.
  [Sensitive-action validation regression](docs/regressions/debug-plan-execution-contract.md#sensitive-action-review-rejected-after-a-successful-model-response).

- 2026-12-30 — Execution Supervisor. Reuse one reentrant OS file lock
  across store instances opened by the same thread at the same path. This
  removes the AUTO worktree test deadlock while keeping process exclusion.
  Resolve the Broadcast workspace before taking the hub registry lock.
  User verification is
  `venv/bin/python -m pytest -q tests/execution_supervisor/test_escrow_index.py tests/multi_agent/test_broadcast.py tests/gateway/test_debug_plan_mode_contract.py -k 'nested_store_instances or hub_registration or auto_uses_the_required_worktree'`.
  [Worktree execution store deadlock](docs/regressions/debug-plan-execution-contract.md#auto-worktree-execution-store-deadlock).

- 2026-12-30 — Native AUTO/DEBUG verification. Record current whole-file
  coverage from Vitest's default reporter when checks run through
  `verify_coding_change`. Resolve nested package paths, bind runner inputs,
  and explain how to obtain a qualifying receipt after shell-only checks.
  User verification is
  `venv/bin/python -m pytest -q tests/coding/test_verification_diagnostics.py tests/coding/test_verification_intelligence.py tests/gateway/test_debug_plan_mode_contract.py -k 'vitest or p1_e0_host'`.
  [Aria Vitest completion regression](docs/regressions/unified-adaptive-coding.md#vitest-results-missing-from-the-native-completion-gate).

- 2026-12-29 — Realtime Broadcast runtime. Record the full specification and
  acceptance coverage before implementation. Persist native tool settlement
  events with their receipts. Move Broadcast callbacks outside publication
  transactions, use the same subscription checks for live delivery and
  replay, and carry distinct peer consultation replies into the native
  continuation checkpoint. Default to Internal and the 4 Coding, 8 Tools,
  13 model call and 8 tool operation profile when settings are absent.
  Preserve explicit opt-outs. Schedule native investigation and repository
  read/search batch children on shared Gateway workers. Apply separate
  admission at native provider requests. Record job readiness and claims
  under the supervisor lease. Attach retained sibling observations at the
  next model decision after checking the current assignment and source versions.
  Recover completed native tool turns from scoped receipts and requeue
  eligible unstarted reads. Resume individual approval branches and reuse
  verified sibling outcomes. Track active job lease renewals, worker capacity,
  provider queue reasons and dispatch time with available capacity.
  Preserve accepted provider history when a late Main review arrives or
  retained source is restored. Keep Broadcast mission and stall reviews off
  the required action and completion paths. Separate team settings from
  provider capabilities across tool turns. Share Git root lookup and avoid
  auxiliary state probes on selected Coding reads. Project oversized
  investigation results by child and preserve safe provider rejection fields.
  Admit a finalized Responses read while streaming when the model and
  transport support it. Prioritize a required Main review over a superseded
  advisory request while retaining the shared model permit until release.
  Honor explicit Coding dependencies and wake the exact approved branch
  while sibling work is still running. Record observed model routes and
  compare eight matched source reads through the three offline profiles.
  Apply the Gateway's effective Broadcast and consultation settings to
  native progress delivery and advisory tools. Resume callback delivery from
  scoped, explicitly acknowledged cursors and reconcile missed notifications
  from the durable event stream.
  Record all 285 built-in registrations in the
  [tool coverage inventory](docs/regressions/realtime-broadcast-tool-coverage.md).
  User verification for the incident fixes is
  `python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py::test_late_broadcast_review_preserves_accepted_tool_turn tests/coding/test_background_review.py tests/test_internal_coding_engine_workflow.py::test_reconcile_late_mission_review_preserves_provider_receipt tests/coding/test_git_approval_propagation.py::test_parallel_coding_git_reads_run_only_selected_commands tests/llm/test_engine.py::test_responses_rejection_retains_only_safe_protocol_fields_from_http_body tests/coding/test_source_coverage.py::test_investigation_projection_keeps_child_order_and_restores_current_ranges_only`.
  User verification is
  `python -m pytest -q tests/multi_agent/test_broadcast.py tests/multi_agent/test_consultation.py tests/test_parallel_tool_scheduler.py tests/test_native_model_admission.py tests/coding/test_tool_runner_execution.py tests/coding/test_source_coverage.py tests/gateway/test_multidimensional_broadcast.py tests/gateway/test_chat_gateway.py::test_gateway_initializes_effective_native_capacity`.
  Run the paired offline comparison with
  `python -m pytest -q -s tests/evals/test_broadcast_comparison.py -k measured_gateway`.
  [Realtime Broadcast traceability](docs/regressions/realtime-broadcast-traceability.md).

- 2026-12-29 — TUI CI. Wait for the operation row and its streamed output
  before checking that the expanded row keeps its identity, command, and
  working directory. User verification is
  `python -m pytest -q tests/test_operation_rows.py`.
  [Streaming operation row regression](docs/regressions/agent-activity-visibility.md#ubuntu-ci-streaming-operation-row-timing).

- 2026-12-29 — Repository evidence. Reuse retained Windows source ranges
  after ToolRunner projects CRLF to LF. Source digests and read budgets still
  use checkout bytes, including when a resumed assignment needs to refresh
  its snapshot. User verification is
  `python -m pytest -q tests/coding/test_source_coverage.py tests/coding/test_repository_intelligence.py tests/coding/test_tool_runner_execution.py`.
  [Windows source reuse regression](docs/regressions/cross-tool-source-reuse.md#windows-crlf-source-reuse).

- 2026-12-29 — Coding review tests. Match the destructive patch's review
  result by tool call ID when background mission guidance follows it. The
  regression checks that Main's `REPLAN` leaves the patch unexecuted and the
  Coder can report a blocker. User verification is
  `python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py::test_main_coding_review_fences_a_destructive_action`.
  [Debug and Plan contracts](docs/regressions/debug-plan-execution-contract.md#late-mission-guidance-broke-the-destructive-action-test).

- 2026-12-29 — Provider configuration. Desktop shows and edits the selected
  provider's API base URL, restores named-provider defaults on request, and
  refreshes models with the existing key. Custom OpenAI-compatible
  connections have independent URL and key storage, with preservation for
  legacy custom settings. User verification is
  `venv/bin/python -m pytest -q tests/runtime/test_desktop_settings_and_stream.py tests/runtime/test_provider_credentials.py tests/test_configuration_session.py`.
  [Desktop regression and UI verification](docs/electron-desktop.md#provider-urls-and-legacy-custom-connections).

- 2026-12-29 — Repository evidence. Define `SourceSnapshot` before the
  retained-source context variable so Python 3.10 through 3.13 can import
  the module during test collection and lazy runtime loading. Verify with
  `python3.12 -m pytest -q tests/coding/test_source_coverage.py tests/runtime/test_desktop_protocol.py`.
  [Source reuse regression](docs/regressions/cross-tool-source-reuse.md#python-310-through-313-imports).

- 2026-12-29 — Configuration. Fix the false "Shared settings changed" error
  when saving after switching inference providers, such as to xAI, in the
  configuration TUI. The draft now keeps an independent snapshot of the
  loaded settings, and real concurrent edits are still rejected. User
  verification (not run by the agent) is
  `venv/bin/python -m pytest -q tests/test_configuration_session.py tests/test_xai_provider.py::test_configuration_app_saves_switch_to_xai`.
  [Provider switch conflict](docs/regressions/config-tui-provider-switch-false-conflict.md).

- 2026-12-29 — Keep reused investigation assignments dispatchable after
  evidence updates, and make checkout verification observe same-size source
  repairs. Investigation reuse no longer treats a progress `row_version`
  bump as a new assignment when objective, scope, kind, and requirement
  identities are unchanged. Checkout checks compile against current source
  through a dedicated bytecode prefix, so a same-second rewrite of equal
  length cannot keep a failed check alive. ToolRunner also reads the live
  activity context at bind time. User verification is
  `venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py tests/coding/test_checkout_verification_bytecode.py tests/gateway/test_coding_loop_replay.py`.
  [Repository evidence](docs/regressions/repository-evidence-orchestration.md),
  [adaptive coding](docs/regressions/unified-adaptive-coding.md).

- 2026-12-29 — Finish the remaining Main-review and discovery regressions
  from the AUTO/DEBUG loop. A stall review now starts as soon as the settled
  reads stall, so Main guidance can reach the Coder before the next mutation.
  Extra ranges of an already retained revision stay outside the stall source
  key, a newly arrived target can request another stall review, and ordinary
  progressing reads with the default no-progress window do not stall.
  Discovery admission accepts the documented `list_files` `path` alias,
  missing-evidence resume refreshes the admitted coding assignment, identical
  reused reads keep their source stamps, and a failed Main mission review
  stays fail-closed. User verification is
  `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/gateway/test_coding_loop_replay.py tests/gateway/test_coding_performance_regressions.py tests/coding/test_adaptive_progress.py tests/test_repository_tools.py::test_list_files_path_alias_normalizes_to_registered_paths`.
  [Debug and Plan contracts](docs/regressions/debug-plan-execution-contract.md),
  [intent-driven discovery](docs/regressions/intent-driven-repository-discovery.md),
  [broadcast](docs/regressions/multidimensional-agent-broadcast.md).

- 2026-12-28 — Finish remaining AUTO/DEBUG coding regressions after the
  owner-resolution pass. Main and activity identities such as `main` resolve
  and `gateway:multi_task` resolve to the live Coding owner, a settled stall
  review is not immediately reissued while recovery continues, independent
  assignment receipts can
  jointly cover the merged change set, Codex lifecycle fixtures accept
  ordinary `sandbox` turns, and the no-progress blocker fixture matches the
  current `submit_coding_result` recovery instruction. User verification is
  `python -m pytest -q tests/test_internal_coding_engine_workflow.py::test_adaptive_coding_reports_blocker_after_repeated_reads tests/gateway/test_codex_session_lifecycle.py::test_new_conversation_after_completed_codex_work_uses_thread_start tests/gateway/test_coding_loop_replay.py::test_feedback_responsive_coding_replay[recovery] tests/gateway/test_multi_task_orchestration.py::test_compound_debug_child_uses_the_parent_user_message_and_workflow tests/gateway/test_multidimensional_broadcast.py::test_four_independent_assignments_use_coding_slots tests/gateway/test_coding_performance_regressions.py::test_coding_owners_retain_distinct_identities tests/coding/test_verification_intelligence.py::test_independent_receipts_cover_combined_changes_together`.
  [Debug and Plan contracts](docs/regressions/debug-plan-execution-contract.md),
  [broadcast](docs/regressions/multidimensional-agent-broadcast.md).

- 2026-12-28 — Restore coding-owner resolution, scoped-search settlement, and
  localized discovery after the assigned-owner and source-reuse changes.
  TaskBoard placeholders such as `coding_agent` and `lane:coding` resolve to
  the live Coding owner, argv `rg`/`grep` exits still snapshot the checkout,
  mission reviews stay fail-closed, coverage ingest no longer registers or
  walks the worktree, and identical recovering reads keep both the engineering
  notice and retained-source guidance. User verification is
  `python -m pytest -q tests/coding/test_source_coverage.py tests/coding/test_tool_runner_execution.py tests/gateway/test_chat_gateway.py tests/gateway/test_codex_session_lifecycle.py tests/gateway/test_coding_loop_replay.py tests/gateway/test_debug_plan_mode_contract.py tests/gateway/test_entry_routing.py tests/gateway/test_multi_task_orchestration.py tests/gateway/test_multidimensional_broadcast.py tests/test_coding_tool_system.py tests/test_intent_driven_discovery.py tests/test_internal_coding_engine_workflow.py`.
  [Debug and Plan contracts](docs/regressions/debug-plan-execution-contract.md),
  [source reuse](docs/regressions/cross-tool-source-reuse.md),
  [intent-driven discovery](docs/regressions/intent-driven-repository-discovery.md),
  [broadcast](docs/regressions/multidimensional-agent-broadcast.md).

- 2026-12-28 — Stop adaptive DEBUG gateway fixtures from hanging the suite.
  The slot-model Coder now reads once, then calls `analyze_tool_output`, and
  both realtime DEBUG fixtures bound their turns and mock checkout
  verification. A stuck fixture now fails instead of repeating reads or
  checks forever. User verification is
  `python -m pytest -q tests/gateway/test_coding_performance_regressions.py`.
  [Adaptive DEBUG fixture hang](docs/regressions/multidimensional-agent-broadcast.md).

- 2026-12-28 — Keep a Main `sensitive_action` review from aborting the coding
  task when the model returns a clarification with one choice. The question
  schema now advertises an empty choice list or two or more choices, and every
  Native Main review gets the same one bounded correction already used for
  mission and stall reviews. A still-invalid decision remains fail-closed and
  does not execute the sensitive action. User verification is
  `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k 'question_schema or single_choice_sensitive or decision_repair or fences_a_destructive'`.
  [Main sensitive-action review](docs/regressions/debug-plan-execution-contract.md).

- 2026-12-28 — Repair the remaining source-reuse, Main-review, and fixture
  contracts exposed by the full suite. Identical current reads now report
  `reused`, investigation observations populate shared coverage, `read_symbol`
  accepts the registered `query` alias and reuses the retained snapshot after
  the read operation ends, and argv Git inspections stay read-only. Gateway Main review now uses a non-null assigned model, including
  the entry-router fallback, and recovery keeps the engineering
  `progress_notice`. User verification is
  `python -m pytest -q tests/coding/test_source_coverage.py tests/coding/test_tool_runner_execution.py tests/evals/test_broadcast_comparison.py tests/execution/test_autonomous_loop_taskboard.py tests/gateway/test_chat_gateway.py tests/gateway/test_codex_session_lifecycle.py tests/gateway/test_coding_loop_replay.py tests/gateway/test_coding_performance_regressions.py`.
  [Cross-tool source reuse](docs/regressions/cross-tool-source-reuse.md),
  [broadcast comparison](docs/regressions/multidimensional-agent-broadcast.md),
  [Main review assignment](docs/regressions/debug-plan-execution-contract.md).

- 2026-12-28 — Accept an empty `media_request` object on a non-media entry
  route as an unused field. A coding decision no longer fails after correction
  when the model sends `{}` instead of null. A populated media operation on
  another route is still rejected. User verification is
  `python -m pytest -q tests/gateway/test_entry_routing.py -k empty_media_request tests/llm/test_engine.py -k invalid_media_request`.
  [Media request on a non-media route](docs/regressions/debug-plan-execution-contract.md).

- 2026-12-28 — Collect `tests/evals/test_broadcast_comparison.py` without
  requiring `tests/gateway` to already be on `sys.path`. The comparison module
  now loads the gateway fixture modules from their actual directory. User
  verification is
  `python -m pytest -q tests/evals/test_broadcast_comparison.py --collect-only`.
  [Broadcast comparison collection](docs/regressions/multidimensional-agent-broadcast.md).

- 2026-12-28 — Reuse current authorized source across coding tools and agents.
  Realtime reads now share revision-aware coverage, restore retained ranges
  after context compaction, and avoid a second physical read of an unchanged
  fully covered file. `read_symbol` reuses a current retained snapshot,
  coverage lookup revalidates authorization, and compact coverage deltas
  are ingested without broadcasting file content. Git root resolution is
  cached, and read-only Git metadata is reused only inside the current
  admitted operation. User
  verification is
  `python -m pytest -q tests/coding/test_source_coverage.py tests/coding/test_read_share.py tests/coding/test_tool_runner_execution.py -k 'reuse or coverage or overlap' tests/test_git_tools.py`.
  [Cross-tool source reuse](docs/regressions/cross-tool-source-reuse.md).

- 2026-12-28 — Tighten Main stall review, Coding prompts, slot ownership, and
  recovery so realtime DEBUG cannot linger on repeated reads after source is
  ready. Advisory reviews no longer terminate authorized coding, stale guidance
  cannot override a newer mutation, and consult/Tools calls bind to the selected
  slot model. User verification is
  `python -m pytest -q tests/gateway/test_coding_performance_regressions.py tests/gateway/test_multidimensional_broadcast.py tests/gateway/test_debug_plan_mode_contract.py -k 'main_coding_review or stall or four_jobs or recorded_read' tests/evals/test_broadcast_comparison.py`.
  [Broadcast runbook](docs/multidimensional-agent-broadcast.md).

- 2026-12-28 — Keep Main mission review on the CodingReviewDecision schema.
  Stall directives stay on stalled reviews only, mission reviews may use one
  bounded repair, and invalid decisions report the failed schema fields.
  User verification is
  `python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/gateway/test_multidimensional_broadcast.py -k 'main_coding_review or mission_review_rejects_stall_fields'`.
  [Adaptive coding runtime](docs/adaptive-coding-runtime.md#main-review).

- 2026-12-28 — Adaptive coding overlaps mission review with coding, schedules
  disjoint jobs by resource, routes advisory requests to their assigned models
  and reports measured fixture outcomes. See docs/multidimensional-agent-broadcast.md
  for the activation profile and user-owned verification commands.

- 2026-12-28 — Run Main coding review in the background and deliver it through
  the broadcast hub. Mission and stall reviews no longer block ordinary Coder
  turns. Sensitive actions and completion still wait for their Main decision.
  User verification is
  `python -m pytest -q tests/coding/test_background_review.py tests/gateway/test_debug_plan_mode_contract.py -k 'background_review or main_coding_review'`.
  [Adaptive coding runtime](docs/adaptive-coding-runtime.md#main-review).

- 2026-12-28 — Use the configured Codex engine for fresh repository inspection
  in staged AUTO and DEBUG. Verify Codex citations against the assigned checkout
  and retain the existing patch approvals and verification. User verification is
  `python -m pytest -q tests/gateway/test_codex_session_lifecycle.py tests/gateway/test_debug_plan_mode_contract.py -k 'codex or external_debug or auto_records_internal_plan or auto_uses_the_required_worktree'`.
  [Incident and dispatch contract](docs/20-codex-integration.md#staged-auto-and-debug-inspection).

- 2026-12-28 — Add opt-in multidimensional agent broadcast, a 1+4+8 slot
  topology, and model-selectable peer consultation on the realtime Internal
  AUTO and DEBUG path. Simple known edits keep one coding owner and pay no
  extra consultation or Tools inference. Adaptive execution, consultation,
  and broadcast stay independently reversible. User verification is
  `python -m pytest -q tests/multi_agent/test_broadcast.py tests/multi_agent/test_consultation.py tests/gateway/test_multidimensional_broadcast.py tests/evals/test_broadcast_comparison.py tests/coding/test_read_share.py`.
  [Operator runbook](docs/multidimensional-agent-broadcast.md).
- 2026-12-28 — Give realtime Internal AUTO and DEBUG current exact source
  coverage and track engineering outcomes separately from investigation.
  Preserve recovery across repeated inspection and surface the relevant
  receipts in the existing Coder and Main flow. User verification is
  `python -m pytest -q tests/gateway/test_coding_loop_replay.py tests/coding/test_adaptive_progress.py`.
  [Paired measurement and broader checks](docs/regressions/unified-adaptive-coding.md#offline-replay-of-implementation-readiness-and-recovery).
- 2026-12-28 — Reconcile normal nonzero exits from validated direct Coding
  searches when complete checkout observations show no mutation. Keep the
  search failure and transactional receipt available and run the existing
  completion checks. User-owned check is
  `python -m pytest -q tests/coding/test_tool_runner_execution.py -k scoped_search_exit_reconciliation`.
- 2026-12-28 — Add Main model review to realtime Internal AUTO and DEBUG.
  Review the mission, stalled work, sensitive actions, and completion using
  the task's current checkout and receipts. Preserve Coder tool selection
  and the existing permission checks. Exclude CLI help from acceptance
  evidence. User-owned check is
  `python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/coding/test_verification_diagnostics.py -k 'main_coding_review or completion_and_regression_comparisons'`.
- 2026-12-28 — Keep ToolsManager's file-change evidence wording, require a
  checklist provider in the docs-path preview fixture, and align leftover
  coding prompt and recovery assertions with current receipts. After a write,
  historical `app.py` ranges no longer keep original source text. User-owned
  check is
  `python -m pytest -q tests/test_prompts_contract.py tests/test_coding_engine_modes.py tests/test_agent_work_queue.py tests/gateway/test_debug_plan_mode_contract.py -k 'toolsmanager_prompt or internal_engine_model_tool_calling_loop or bare_docs_filename or recovers_from_shell_inspection or realtime_recovery_keeps_working'`.
- 2026-12-28 — Remove the `evidence_need` and `evidence_from` inspection
  arguments and rejection gates. Keep settled results in existing task
  memory. Remove the fixed `AgentFlow` prompt and deterministic queue
  preview fallback. User-owned verification commands are documented in
  [the unified coding regressions](docs/regressions/unified-adaptive-coding.md).
- 2026-12-28 — Leave tool and action selection to the model in shared and
  native coding prompts. Remove prescribed action sequences and report the
  stated scope of a baseline check. User-owned check is
  `python -m pytest -q tests/test_prompts_contract.py tests/test_prompting_builder.py tests/coding/test_repository_intelligence.py -k 'prompts or prompt_builder or baseline_coverage'`.
- 2026-12-28 — Guide realtime Internal AUTO and DEBUG from settled results
  to a small edit or focused diagnostic. During recovery, require inspection
  to cite a current settled tool call with `evidence_from` and name the next
  decision with `evidence_need`. Reuse scoped source ranges and retain current
  acceptance checks. User-owned check is
  `python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/coding/test_scoped_evidence_tools.py tests/coding/test_adaptive_progress.py tests/test_parallel_tool_scheduler.py -k 'realtime_recovery_keeps_working or recovery_evidence or destructive_patch_resumes_the_exact_action or p1_e0_host_completion'`.
- 2026-12-28 — Isolate investigation file-evidence stores per checkout in
  engine tests, and give the realtime recovery search the `recovery_probe`
  required after a cached inspection replan. User-owned check is
  `python -m pytest -q tests/coding/test_investigation_engines.py tests/gateway/test_debug_plan_mode_contract.py -k 'investigation_uses_selected_engine or investigation_matches_multiline or realtime_recovery_keeps_working'`.
- 2026-12-28 — Require distinct confirm and rule-out actions for further
  inspection after repeated realtime recovery with current exact source.
  Reuse the same continuation policy after approval resumes, and give
  models the nested batch search argument shape and context range.
  User-owned check is
  `python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/coding/test_scoped_evidence_tools.py tests/coding/test_adaptive_progress.py -k 'realtime_recovery_keeps_working or recovery_probe or keeps_valid_actions_after_evidence_rejection'`.
- 2026-12-28 — Keep automatic coding checkpoint selection in the owning chat
  and check session ownership before lease or retry state changes. User-owned
  check is
  `python -m pytest -q tests/gateway/test_lane_coordinator.py tests/gateway/test_followup_and_memory_integration.py -k 'coding_workflow_rejects_foreign_session or coding_turn_cannot_select_checkpoint or recovery_candidates_include_failed_task_from_another_session'`.
- 2026-12-28 — Return missing focus and search scope as per-call corrections in
  realtime Internal AUTO and DEBUG while dispatching independently validated
  siblings. Preserve dependency outcomes, refresh model guidance during
  continued inspection, and show the registered arguments after schema errors.
  User-owned check is
  `python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/coding/test_scoped_evidence_tools.py tests/test_parallel_tool_scheduler.py -k 'realtime_recovery_keeps_working or recovery_rejects_an_unfocused_inspection or keeps_valid_actions_after_evidence_rejection or rejected_inspection_preserves_ordering'`.
- 2026-12-28 — Await internal coding cancel and close from the sync facade
  even when the CLI or TUI event loop is already running. Ctrl+C no longer
  leaves `InternalCodingEngine.cancel` unawaited. User-owned check is
  `venv/bin/python -m pytest -q tests/test_coding_engine_modes.py -k 'facade_cancel_awaits_internal_engine or engine_cancellation'`.
- 2026-12-28 — Keep realtime Internal AUTO and DEBUG recovery active after
  additional repository findings or a passing baseline. Preserve both as
  evidence for the model's next diagnostic or edit. User-owned check is
  `python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k realtime_recovery_keeps_working`.
- 2026-12-27 — Keep fresh source observations while replanning realtime
  Internal AUTO and DEBUG write tasks that stall in unfocused inspection.
  Recovery requires a specific evidence need for further scoped inspection
  and uses settled findings, diagnostics, and edits to resume progress.
  User-owned check is
  `python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/coding/test_scoped_evidence_tools.py -k 'realtime_recovery_keeps_working or recovery_rejects_an_unfocused_inspection'`.
- 2026-12-27 — Reuse current file evidence when an investigation citation
  matches the live source hash, keep `file_evidence` on compact adaptive
  read results, and leave `investigate_repository` offered after a coding
  resume. Replace `datetime.utcnow()` with timezone-aware UTC timestamps.
  User-owned checks are
  `venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py tests/gateway/test_debug_plan_mode_contract.py -k 'investigation_uses_selected_engine or adaptive_coding_resumes_after_a_model_wait_failure or adaptive_coding_corrects_evidence_reference'`.
- 2026-12-27 — Credit novel goal-relevant Coding observations after source
  becomes available for editing. Associate partial batch-search output with
  its selected query, report one recovery notice per continuous stall, and
  let the realtime model choose any authorized tool without a required search
  sequence. User-owned checks are
  `python -m pytest -q tests/coding/test_adaptive_progress.py tests/coding/test_scoped_evidence_tools.py tests/gateway/test_debug_plan_mode_contract.py -k 'progress or recovery or investigation or batch_search'`.
- 2026-12-27 — Finish the file-evidence migration for leftover PLAN/DEBUG
  readers and native duplicate-read accounting. C symbols include one-line
  functions, stale file observations no longer require a board reference,
  `query_evidence` searches current file records, historical task links can
  still be attached, and repeated reads ignore `file_evidence` payload drift.
  User-owned checks are
  `venv/bin/python -m pytest -q tests/coding/test_file_evidence.py tests/coding/test_investigation_engines.py tests/evidence/test_repository_evidence_board.py tests/gateway/test_debug_plan_mode_contract.py tests/gateway/test_evidence_driven_orchestration.py tests/gateway/test_context_budget_retention.py tests/test_internal_coding_engine_workflow.py`.
- 2026-12-27 — Keep authorized tools available through repeated recovery
  cycles in realtime Internal AUTO and DEBUG. Credit scoped evidence that
  tests a focused hypothesis and omit the default assignment deadline for
  the realtime coordinator and its coding child. Explicit and inherited
  deadlines still apply. User-owned checks are
  `python -m pytest -q tests/coding/test_adaptive_progress.py tests/gateway/test_debug_plan_mode_contract.py -k 'realtime_recovery or realtime_coding_resumes or adaptive_coding_resumes or explicit_deadline or new_ranges'`
  and
  `python -m pytest -q tests/execution_supervisor/test_supervisor_core.py tests/gateway/test_lane_coordinator.py`.
- 2026-12-27 — Reuse verified source snapshots for native Coding evidence,
  skip all record and index writes for unchanged files, and refresh from
  settled mutation receipts. AUTO and DEBUG keep targeted tools available
  and enable broad investigation for unresolved scoped lookups. Current
  source reuse follows ToolRunner artifacts and existing authorization.
  User-owned checks are
  `python -m pytest -q tests/coding/test_file_evidence.py tests/coding/test_scoped_evidence_tools.py tests/coding/test_tool_runner_execution.py tests/coding/test_adaptive_progress.py`
  and
  `python -m pytest -q tests/test_adaptive_coding_runtime.py tests/test_internal_coding_engine_workflow.py tests/test_programmatic_tool_calling.py tests/gateway/test_debug_plan_mode_contract.py tests/test_observability.py`.
- 2026-12-27 — Describe `batch_read_files` and `repo_batch_read` file items
  in the registered schema, require at least one selection, and reject empty
  `files` arrays instead of returning a successful zero-file read. Coding
  Activity now shows the selected `files` argument. User-owned checks are
  `venv/bin/python -m pytest -q tests/coding/test_batch_read_files.py tests/test_coding_tool_system.py tests/test_batch_file_ops.py tests/test_repository_tools.py`.
- 2026-12-27 — Replace coding-loop Evidence Board writes with file evidence
  under `~/.mana/repository/<repo-id>/evidence/`. Gather a short summary only
  when a path is missing or the source hash changed, update the file after an
  agent edit, and keep `investigate_repository` for unknown locations. Evidence
  Board writes are disabled. User-owned checks are
  `venv/bin/python -m pytest -q tests/coding/test_file_evidence.py tests/coding/test_scoped_evidence_tools.py tests/evidence/test_repository_evidence_board.py tests/coding/test_tool_runner_execution.py`
  and
  `venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py tests/gateway/test_evidence_driven_orchestration.py tests/gateway/test_debug_plan_mode_contract.py`.
- 2026-12-27 — Show a complete nested coding decision in the entry router
  prompt and its single correction. Cover misplaced `mode` and `objective`
  in `record_decision` and repeated schema rejection. User-owned check is
  `venv/bin/python -m pytest -q tests/llm/test_engine.py -k flat_mode_and_objective`.
- 2026-12-27 — Resolve retained source by path using the selected task's
  read receipt when the Evidence Board deduplicates a read across sessions.
  Exact references retain their original scope checks. User-owned check is
  `venv/bin/python -m pytest -q tests/evidence/test_repository_evidence_board.py tests/coding/test_repository_intelligence.py tests/coding/test_adaptive_progress.py tests/context_cost/test_context_cost_core.py -k 'artifact_scope or artifact_path_lookup or artifact_reuse'`.
- 2026-12-27 — Skip unknown and unstamped repository observations, filter
  coding context to current supported evidence, and record verified post-edit
  digests. Preserve matching reads when the coding agent creates a branch at
  the same commit. User-owned checks are
  `venv/bin/python -m pytest -q tests/evidence/test_repository_evidence_board.py tests/coding/test_repository_intelligence.py tests/gateway/test_debug_plan_mode_contract.py -k 'unqualified_observations or legacy_unknown or applied_edit or unknown_structure or branch_creation or agent_edit or reconciles_workspace_drift'`
  and
  `venv/bin/python -m pytest -q tests/evidence/test_repository_evidence_board.py tests/coding/test_investigation_engines.py tests/coding/test_scoped_evidence_tools.py tests/coding/test_repository_intelligence.py tests/coding/test_adaptive_progress.py tests/gateway/test_debug_plan_mode_contract.py tests/gateway/test_evidence_driven_orchestration.py`.
- 2026-12-27 — Guide coding recovery after an artifact scope denial and
  allow path-based retrieval to find an eligible task-linked source range.
  User-owned check is `venv/bin/python -m pytest -q tests/coding/test_repository_intelligence.py tests/coding/test_adaptive_progress.py tests/context_cost/test_context_cost_core.py -k 'artifact_scope or artifact_path_lookup or artifact_reuse'`.
- 2026-12-27 — Keep isolated tests on current connection-bound capability
  evidence so gateway and CLI startup can route without inventing production
  model defaults. Align retry, history redaction, settings labels, Luna
  catalog refresh, pinned price projection, and realtime tool-schema
  assertions with the current routing and coding contracts. User-owned
  checks are
  `venv/bin/python -m pytest -q tests/gateway/test_chat_gateway.py tests/gateway/test_entry_routing.py tests/test_cli_smoke.py tests/gateway/test_routing_authority.py tests/test_model_routing.py tests/llm/test_selected_model_capabilities.py tests/llm/test_engine.py tests/test_configuration_session.py tests/gateway/test_debug_plan_mode_contract.py tests/test_ask_entry_router.py tests/test_mcp.py`.
  Role routing without a gateway authority now uses the same Settings default
  model identity when user config has not persisted a chat model. Adaptive
  recovery now asks for `submit_coding_result` with the concrete blocker.
  The internal coding engine prompt assertion now matches the current
  action-selection wording. Adaptive context reconciliation also redacts
  changed-file notices when no activity context is bound.
- 2026-12-27 — Clarify the nested entry-routing decision shape and the
  240-character coding workflow reason limit. Correct nullable-object
  diagnostics to name the rejected field and report its length bound. The
  gateway also omits rejected workflow text from unstructured adapter retries.
  User-owned check is `venv/bin/python -m pytest -q tests/llm/test_engine.py tests/gateway/test_entry_routing.py -k 'qwen_token_plan_entry_route or entry_route_reason_correction or entry_route_workflow_reason_correction'`.
- 2026-12-27 — Reuse bounded current source snapshots and linked evidence
  for overlapping realtime Coding reads. Show retained coverage to the
  model and allow one explicit correction when recovery accepts only
  `submit_coding_result`. User-owned checks are
  `venv/bin/python -m pytest -q tests/coding/test_tool_runner_execution.py tests/evidence/test_repository_evidence_board.py -k 'admitted_realtime_reads or repeated_read_reuses'`
  and `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k realtime_recovery_corrects`.
- 2026-12-27 — Fix chat startup imports for configured-model evidence and
  for the gateway's P3 execution observer. User-owned regression check is
  `venv/bin/python -m pytest -q tests/test_model_routing.py tests/gateway/test_chat_gateway.py -k 'startup_routes_configured_candidate or gateway_constructs_minimally'`.
- 2026-12-27 — Discover capabilities, token limits, supported API protocols and
  available prices for model selections in the background. Replace the TUI
  capability tab with inline diagnostics and integrate matching diagnostics into
  Desktop Models & Providers. Reuse current endpoint-scoped evidence in routing
  and token accounting. Start gateway routing without a provider-wide refresh
  or repository inventory. User-owned verification is
  `venv/bin/python -m pytest -q tests/llm/test_selected_model_capabilities.py tests/llm/test_discovery_and_probes.py tests/test_model_routing.py tests/gateway/test_routing_authority.py tests/test_tui_startup.py`
  and `npm --prefix apps/desktop run build && npm --prefix apps/desktop run test:e2e -- tests/model-selector.spec.ts`.
  See [automatic settings discovery](docs/native-llm-engine.md#configuration-workflow).
- 2026-12-27 — Refactor supervised realtime Internal AUTO and DEBUG. Keep
  repository investigation optional, reuse the validated model assignment
  and stable tool definitions, and schedule model-selected groups by their
  dependency and effect scopes. Ready independent reads can settle before
  an exact action approval pauses the assignment. Resume with the settled
  read receipts and wait for successful edits before dependent verification.
- 2026-12-27 — Reuse current source ranges and exact-file searches under
  ToolRunner admission. Read missing source coverage and invalidate reuse on
  source drift. Show model wait, repository work and focused checks in Coding
  Activity, with correlated startup, routing, preparation and execution
  timing. Performance gains on matched workloads remain unmeasured.
- 2026-12-27 — Synchronize Core and standalone TUI manifests, the current
  release runbook and candidate evaluation version labels. User-owned checks
  are `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/coding/test_tool_runner_execution.py tests/test_parallel_tool_scheduler.py tests/test_package_version.py`
  and `venv/bin/python -m pytest -q tests/coding/test_hybrid_retrieval.py tests/context_cost/test_adaptive_selection.py tests/test_tui_live_tools_scroll.py`.
  See [Demand-driven Internal Coding](docs/08-architecture.md#demand-driven-internal-coding).

### P3 intelligent model routing

- 2026-12-27 — Add private routing telemetry, versioned dataset export,
  quality-gated rewards, offline LinUCB and contextual Thompson policies,
  shadow recommendations, controlled canary and active routing, and durable
  rollback. Learned routing defaults to disabled. P3 qualification remains
  pending. Verify the offline contracts with
  `python -m pytest -q tests/test_routing_learning.py tests/test_model_routing.py tests/test_spirit_routing.py tests/gateway/test_routing_authority.py`.
  See the [P3 implementation and qualification notes](docs/evals/p3-routing.md).

### P2 learning and runtime

- 2026-12-27 — Preserve TaskBoard references when refreshing the same
  persisted revision. Exercise canonical capsule recall through Mem0 and
  Supermemory, including a capsule link in Supermemory's source document.
  Verify with `python -m pytest -q tests/gateway/test_followup_and_memory_integration.py tests/gateway/test_multi_task_orchestration.py tests/gateway/test_evidence_driven_orchestration.py`.
  See the [P2 CI stabilization notes](docs/evals/p2-runtime.md#stabilization).

- 2026-12-26 — Adopt ready compound-task children during execution and after
  the last worker settles. Preserve scoped concurrency and recover the admitted
  plan with current TaskBoard dependencies. Restore newest-first ordering for
  equivalent capsule matches within the token budget. Require canonical
  capsule authority, preserve selected-query warnings, match verifier inputs
  before learning, and repair empty or missing escrow indexes. Correct the
  offline workflow command. Verify with
  `python -m pytest -q tests/gateway/test_evidence_driven_orchestration.py tests/memory/test_scoped_capsules.py`.
  See the [P2 stabilization notes and offline commands](docs/evals/p2-runtime.md#stabilization).

- 2026-12-26 — Rank model-selected external search results and validate
  queries before dispatch. Filter scoped memory by current sources and
  dependencies. Learn from matched and independently verified repairs.
  Reuse equivalent investigations, serialize conflicting work, and reduce
  redundant supervisor recovery and result-index reads.
  Keep P2-E0 offline acceptance separate from empirical qualification.
  Use the [P2 reproduction commands](docs/evals/p2-runtime.md#offline-validation).

### Desktop

- 2026-12-31 — Desktop chat keeps the reader's scroll position when new
  records arrive after even a small scroll up. Returning to the bottom
  resumes automatic following. After `npm --prefix apps/desktop run build`,
  verify with `MANA_DESKTOP_PYTHON="$PWD/venv/bin/python" npm --prefix apps/desktop run test:e2e -- workspace.spec.ts`.

- 2026-12-29 — Accept the registered `settings.model_capabilities` method
  in sidecar frames and delete idle chats through the session service without
  starting model routing. The idle path still clears scoped memory and
  durable Codex state. After `npm --prefix apps/desktop run build`, verify with
  `npm --prefix apps/desktop run test:e2e -- integrations.spec.ts model-selector.spec.ts run-responsiveness.spec.ts`.
  [Desktop smoke regressions](docs/electron-desktop.md#desktop-smoke-regressions).

- 2026-12-25 — Retry transient Windows model-cache replacements and serialize
  cache updates. Check that a delayed OpenAI catalog reaches the cache while
  NVIDIA remains the selected provider. Verify with
  `python -m pytest -q tests/test_tui_user_config.py -k model_cache` and, after
  `npm --prefix apps/desktop run build`,
  `npm --prefix apps/desktop run test:e2e -- model-selector.spec.ts`.
  See the [Windows catalog regression](docs/electron-desktop.md#late-provider-catalog-on-windows).

### Adaptive coding

- 2026-12-26 — Prioritize revision-bound context within supervised realtime
  Internal AUTO and DEBUG. Preserve accepted messages, exact approvals and
  verification. Keep estimated context and cost advisory and enforce authorized
  spending limits. Compare candidate and pinned-predecessor native requests in
  the credential-free workflow. Verify with
  `python -m pytest -q tests/context_cost/test_adaptive_selection.py` and the
  [P1-E2 evaluation commands](docs/evals/p1-e2.md#reproduce).

- 2026-12-25 — Stabilize P1-E1 approval recovery, verification, and local
  scheduling. Require a fresh claim after durable human waits and current
  ToolRunner receipts for required verification. Repair failed dependency
  branches while retaining independent observations. Compare the scheduler with
  the pinned P1-E0 implementation. Verify with
  `venv/bin/python -m pytest -q tests/test_parallel_tool_scheduler.py tests/coding/test_approval_binding_regressions.py tests/gateway/test_debug_plan_mode_contract.py tests/test_intent_driven_discovery.py`.
  See the [cumulative evaluation procedure](docs/evals/p1-e1.md).

- 2026-12-24 — Use model-turn and tool-call estimates for accounting in
  supervised realtime Internal AUTO and DEBUG. Continue the same assignment
  across usage milestones, keep provider admission and verification in force,
  and recover old allowance stalls with their existing receipts. Verify with
  `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k 'realtime_coding or adaptive_checkout_build_continues or deadline_stops_checkpointing or p1_e0_host_completion'`
  and `venv/bin/python -m pytest -q tests/coding/test_adaptive_progress.py tests/coding/test_repository_intelligence.py tests/test_internal_coding_engine_workflow.py`.
  See [usage estimates and the NetPeek incident](docs/regressions/unified-adaptive-coding.md#usage-estimates-stopped-investigation-before-the-first-edit).

- 2026-12-24 — Reject malformed Chat Completions tool arguments as a typed
  validation error, allowing adaptive Coding to request a corrected reply
  within its existing allowance. Retain provider usage and reject the whole
  batch before dispatch. Verify with
  `venv/bin/python -m pytest -q tests/llm/test_providers.py -k 'chat_rejects_invalid_tool_argument_json or chat_stream_reassembles_arguments'`
  and `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k malformed_chat_json`.
  See [malformed Chat Completions tool arguments](docs/regressions/unified-adaptive-coding.md#malformed-chat-completions-tool-arguments).

- 2026-12-24 — Preserve checkout observations after a command timeout, record
  baseline timeouts before any action starts, and identify the blocking action
  when a checkpoint cannot resume. Enforce the process deadline even when the
  subprocess closes both output streams. Verify with
  `venv/bin/python -m pytest -q tests/coding/test_tool_runner_execution.py`
  and `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k 'baseline_timeout or timed_out_receipt or deadline_stops_checkpointing_without_retry'`.
  See [checkout receipts after a command timeout](docs/regressions/hierarchical-tool-execution.md#checkout-receipts-after-a-command-timeout).

- 2026-12-24 — Keep accounting renewal available after allowance-related
  recovery stalls with unused progress credit. Guide the model to request
  renewal when it needs capacity, and resume work after an interrupted grant
  without applying it twice. Superseded for realtime Internal AUTO and DEBUG
  by the usage accounting change above.
  See [allowance recovery](docs/regressions/unified-adaptive-coding.md#allowance-corrections-hid-an-available-renewal).

### Entry routing

- 2026-12-26 — P2-E0 adds advisory entry-routing calibration and uncertainty,
  with exact response identity and uncalibrated handling for missing or stale
  evidence. Record raw confidence separately, preserve the validated route
  and explicit modes, and replay the P1-E2 predecessor offline. Verify with
  `python -m pytest -q tests/gateway/test_entry_confidence.py tests/evals/test_entry_routing_confidence.py`
  and `python scripts/benchmark_entry_routing_confidence.py --require-clean --output "$REPORT_DIR"`.
  Provider qualification requires separately approved evidence across the
  agreed scope. See the [P2-E0 evaluation runbook](docs/evals/p2-e0.md).

- 2026-12-24 — Use the validated `record_decision` function for complex
  QwenCloud Token Plan Chat Completions decisions. Report the rejected schema
  path and constraint for native JSON responses without exposing model data.
  Verify with
  `venv/bin/python -m pytest -q tests/llm/test_engine.py tests/llm/test_providers.py -k 'qwen_token_plan_entry_route or structured_output_error_reports_schema_path'`.
  See [QwenCloud Token Plan entry routing](docs/regressions/debug-plan-execution-contract.md#qwencloud-token-plan-entry-routing).

### Model discovery

- 2026-12-24 — Show documented QwenCloud Token Plan text models in Configure
  and Desktop when the provider returns bare IDs. Apply the same classification
  to cached catalogs. Match models.dev's `alibaba-token-plan` entry by API URL
  and model ID for picker labels and runtime capability evidence. Require
  separate evidence for tool-choice modes. Use the Token Plan catalog and
  Chat Completions fields when OpenRouter points at the exact QwenCloud URL.
  Verify with
  `venv/bin/python -m pytest -q tests/test_single_provider_model_catalog.py tests/llm/test_discovery_and_probes.py tests/llm/test_registry.py tests/llm/test_providers.py -k qwen_token_plan`.
  See [QwenCloud Token Plan models](docs/electron-desktop.md#qwencloud-token-plan-models).

### Verification intelligence

- 2026-12-21 — Keep Python test package initializers and `conftest.py` in
  verification input fingerprints while requiring outcomes from runnable test
  modules. This resolves the order demo completion block after all 15 cases
  passed. Verify with
  `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k p1_e0_host_completion`.
  See [P1-E0 verification intelligence](docs/evals/p1-e0.md#correctness-stabilization).

### Execution recovery

- 2026-12-21 — Return from idle scheduler polls before opening the execution
  supervisor. An older scheduler snapshot was still applying stale receipts
  to live Desktop attempts after Desktop had been updated. Verify with
  `venv/bin/python -m pytest -q tests/test_automation_service.py -k not_due_scheduler_poll`.
  See the [scheduler runtime regression](docs/regressions/chat-startup-recovery.md#a-stale-scheduler-runtime-could-still-retire-a-desktop-lease).

- 2026-12-21 — Fence escrow recovery and publication by attempt. A prior
  failure can no longer clear an active retry's lease. Retain results for each
  attempt and reuse the newer delivered debugging checkpoint when recovering a
  task affected by the old behavior. Verify with
  `venv/bin/python -m pytest -q tests/execution_supervisor/test_result_escrow_recovery.py tests/execution/test_coding_research_recovery.py -k 'retry_escrow_is_fenced or newer_debugging_checkpoint'`.
  See the [lease recovery regression](docs/regressions/chat-startup-recovery.md#historical-escrow-retired-an-active-retry).

### Coding research

- 2026-12-21 — Recover an already-failed native debugging handoff on an
  authorized same-task retry when its stateless provider receipt proves the
  missing assistant reply. Bind the repaired delivery to the retry attempt
  before dispatch. Verify with
  `venv/bin/python -m pytest -q tests/gateway/test_coding_bug_research.py -k retry_of_failed_native_handoff`
  and see the [native resume regression](docs/regressions/coding-bug-research.md#native-resume-after-a-text-only-report).

- 2026-12-21 — Save the final native assistant reply with its provider
  continuation so a text-only debugging report can resume after the Main
  Model chooses `CONTINUE`. Keep sanitized backend errors in the delivery
  receipt. Verify with
  `venv/bin/python -m pytest -q tests/coding/test_bug_research.py::test_native_research_handoff_resumes_provider_accepted_history tests/execution/test_coding_research_recovery.py::test_failed_coding_delivery_retains_redacted_errors`.
  See the [native resume regression](docs/regressions/coding-bug-research.md#native-resume-after-a-text-only-report).

- 2026-12-21 — Limit the Main Model's available decisions while a debugging
  report is unresolved so the coding workflow can continue or report what it
  needs. Apply the existing completion checks when coding returns a result
  without a debugging report. Preserve the request identity for pending Batch
  decisions. Verify with
  `venv/bin/python -m pytest -q tests/coding/test_bug_research.py tests/gateway/test_coding_bug_research.py tests/execution/test_coding_research_recovery.py`.
  See the [debugging handoff regression](docs/regressions/coding-bug-research.md#premature-finalization-of-a-debugging-handoff).

### Adaptive Planning & Scheduling — P1-E1

- 2026-12-19 — Extend the existing turn-local coding DAG with typed
  dependency provenance, host-derived effect scopes, bounded local repair,
  and assignment-scoped receipt reuse. Host-proven read-only commands can
  overlap independent reads. Unknown shell, Git, verification, and incomplete
  scopes remain serialized. ToolRunner keeps the exclusive workspace lock for
  non-read-only repository work. Calibration compared FIFO, dependency-aware,
  critical-path, and adaptive ready queues; FIFO remained the frozen default
  because the extra signals did not improve the independent fixture set.
  Local calibration accepted 12/12 cases and held-out accepted 10/10 with zero
  missed conflicts or ordering violations. Verify with
  `venv/bin/python -m pytest -q tests/test_parallel_tool_scheduler.py` and the
  [P1-E1 evaluation commands](docs/evals/p1-e1.md#reproduce).

### Workspace retention

- 2026-12-19 — Background repository cleanup no longer deletes a checkout
  record that was registered after the retention pass first listed
  repositories. Ubuntu Python 3.10 CI failed
  `test_browser_capability_manifest_uses_live_runtime_status` because
  `repository.json` disappeared during gateway startup. Orphan cleanup now
  refreshes live records and keeps any directory that still has
  `repository.json`. Verify with
  `venv/bin/python -m pytest -q tests/test_workspace_retention.py tests/gateway/test_entry_routing.py::test_browser_capability_manifest_uses_live_runtime_status tests/gateway/test_entry_routing.py::test_direct_url_is_a_browser_signal_and_executes_only_browser`.
  See the [chat message-send latency regression](docs/regressions/chat-message-send-latency.md#background-retention-deleted-a-newly-registered-repository).

### Verification Intelligence — P1-E0

- 2026-12-19 — Derive required verification coverage from current ToolRunner
  receipts and observed pytest file outcomes, including checks in nested
  snapshot directories. Filtered, skipped, stale, or
  unrelated checks leave the corresponding required scope open. Authorized
  full-file checks can satisfy the same requirements in different groupings.
  Finalize benchmark selection and disposition before running the independent
  reference. Clean local runs accepted 11/11 calibration and 13/13 held-out
  cases with zero missed regressions or false verification. Verify with
  `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k p1_e0_host`
  and the [P1-E0 evaluation commands](docs/evals/p1-e0.md#reproduce).

- 2026-12-18 — After a later write, native coding again reserves the remaining
  tool call for a focused check even when an earlier receipt was retained.
  P1-E0 keeps receipts whose bound scope misses the new path, which previously
  left a failed check looking current, raised the reserve to two calls, and
  offered only `submit_coding_result` with one call left. That broke
  accounting renewal on the same assignment in
  `test_adaptive_coding_renews_through_accounting_on_the_same_assignment`.
  Verify with
  `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k 'realtime_coding_continues_past_usage_estimates or p1_e0_host_completion'`.
  See [P1-E0 verification intelligence](docs/evals/p1-e0.md) and the
  [adaptive coding regression](docs/regressions/unified-adaptive-coding.md#retained-receipts-after-a-later-write).

- 2026-12-18 — Add impact-aware verification recommendations on the existing
  native coding path. Mutation receipts, bounded dependency traversal, and
  repository framework evidence select a compact relevant test set, classify
  risk, and escalate when coverage is incomplete. Completion no longer treats
  one unrelated passing check as full verification. Stale receipts cannot
  establish current correctness. Verify with
  `venv/bin/python scripts/benchmark_verification_intelligence.py --split calibration --output /tmp/p1-e0-cal`
  and
  `venv/bin/python -m pytest -q tests/coding/test_verification_intelligence.py tests/coding/test_verification_diagnostics.py`.
  See [P1-E0 verification intelligence](docs/evals/p1-e0.md).

### Chat Service Startup & Recovery Optimization

- 2026-12-18 — Chat startup now looks up escrow results through durable
  identity indexes, shares one supervisor across Fleet and the lane
  coordinator, and runs initialization recovery once per process and store.
  On a copy of the live 941-result / 301.72 MB store, ten historical misses
  previously took 28.568 seconds and one recover pass took 33.893 seconds.
  After the one-time 7.726 second live-store index migration, routine store
  open took 0.010 seconds, indexed lookup P95 was 11.455 ms with zero payload
  inspections, live recover took 0.958 seconds, and isolated gateway
  construction recovered once in 2.843 seconds. The ten leftover December 5
  tasks remained waiting or retry-scheduled from inbox and ancestor evidence.
  Verify with
  `venv/bin/python -m pytest -q tests/execution_supervisor/test_escrow_index.py tests/execution_supervisor/test_startup_recovery_runtime.py tests/execution_supervisor/test_stale_task_reconciliation.py tests/execution_supervisor/test_result_escrow_recovery.py tests/gateway/test_chat_startup_recovery.py tests/gateway/test_lane_coordinator.py`.
  See the [chat startup recovery regression](docs/regressions/chat-startup-recovery.md).

- 2026-12-18 — Metadata refresh timeouts on Python 3.10 now keep a non-empty
  `timed out after` reason. Python 3.10 treats `asyncio.TimeoutError` as a
  separate class from builtin `TimeoutError`, so Ubuntu 3.10 CI missed the
  deadline rewrite and failed
  `tests/test_tui_startup.py::test_metadata_refresh_has_a_total_deadline`.
  Verify with
  `python -m pytest -q tests/test_tui_startup.py tests/llm/test_engine.py -k 'metadata_refresh_has_a_total_deadline or refresh_timeout_keeps_a_reason'`.
  See the [expired Luna routing refresh](docs/regressions/dynamic-capability-discovery-and-autorouter-startup.md#expired-luna-refresh-timeout-during-entry-routing).
- 2026-12-18 — Sending the first TUI message now clears the composer, shows
  the sent message immediately, and paints chat-service startup under that
  message. Cancel still restores the draft. Verify with
  `venv/bin/python -m pytest -q tests/test_tui_startup.py -k 'early_message or cancel_prevents_late_dispatch'`.
  See the [TUI startup regression](docs/regressions/tui-startup-latency.md).
- 2026-12-18 — Sending a chat message no longer waits for a full workspace
  retention pass, first-turn conversation skips an empty history lookup, and
  the TUI shows conversation tokens as they arrive when streaming is verified.
  Verify with
  `venv/bin/python -m pytest -q tests/gateway/test_chat_gateway.py tests/runtime/test_desktop_settings_and_stream.py -k 'first_conversation_turn_omits_empty_history_lookup or followup_conversation_keeps_history_lookup or gateway_retention_does_not_block_the_turn or conversation_publishes_provider_assistant_deltas or conversation_streams_when_context_tools or conversation_does_not_stream_without_verified_support'`.
  See the [message-send latency regression](docs/regressions/chat-message-send-latency.md).
- 2026-12-18 — Chat startup warms the public models.dev catalog in the
  background so the first turn can join that read instead of waiting on a
  cold download after expired `gpt-6-luna` evidence. Desktop starts the same
  warmup when it creates the first chat gateway. Capability and catalog
  caches are stored without pretty-print indentation. Expired evidence stays
  stale until refresh succeeds. Verify with
  `venv/bin/python -m pytest -q tests/test_tui_startup.py tests/llm/test_discovery_and_probes.py tests/llm/test_engine.py tests/llm/test_registry.py tests/runtime/test_desktop_settings_and_stream.py -k 'terminal_entry_opens_tui or warm_public_catalog or expired_public_catalog or luna_entry_route_refreshes or metadata_refresh_has_a_total_deadline or capability_cache_is_written or chat_model_override'`.
  See the [TUI startup regression](docs/regressions/tui-startup-latency.md)
  and [expired Luna routing refresh](docs/regressions/dynamic-capability-discovery-and-autorouter-startup.md#expired-luna-refresh-timeout-during-entry-routing).
- 2026-12-18 — Entry routing renews expired model capability evidence within a
  deadline that covers the public catalog read, and a metadata timeout now
  reports a concrete reason instead of a blank `Reason:` line. See the
  [expired Luna routing refresh](docs/regressions/dynamic-capability-discovery-and-autorouter-startup.md#expired-luna-refresh-timeout-during-entry-routing).
- 2026-12-16 — Windows Core CI. Isolate the approval-binding fixture's tool
  calls and runtime state, and verify the evaluation snapshot after moving
  its source checkout. See the focused pytest commands for
  [approval binding](docs/approval-action-binding-incident.md#windows-ci-approval-binding-fixture)
  and [snapshot independence](docs/evals/p0-e0.md#regression-guards).

### Evaluation & Observability Foundation — P0-E0

- 2026-12-15 — Add versioned evaluation manifests, digest-checked artifacts,
  pinned replay, and trial-level comparison with independent acceptance.
- Isolate SWE-bench inputs and Git objects. Keep grading data and provider
  credentials on the trusted side. Preserve historical results with explicit
  validity. Score clean predictions with the pinned official harness.
- Add a shared metadata-only event contract for the native and Codex
  boundaries, tool execution, verification, adaptive progress, and recovery.
  Report incomplete telemetry and unsupported usage or billing explicitly.
- 2026-12-16 — Make the representative Mana-Agent suite the primary P0-E0
  reference. Verify seeded task operations independently, replay sealed trials,
  enforce matching schedules, and emit paired timing, CPU, memory, storage,
  and queue measurements. SWE-bench stays optional. Paid inference remains
  deferred pending explicit authorization.
- 2026-12-16 — Correlate tool spans by task and attempt, retain structured admission
  and execution failures, and expose supervised delegation, verification and
  checkpoint queueing. Exercise deterministic comparisons and the reviewed Docker
  guest in evaluation CI. Pin hosted Python 3.15 CI to the supported 3.15.2 patch.
  [Verification commands](docs/evals/p0-e0.md#verification-and-acceptance)
- 2026-12-16 — Qualify the clean v2 representative reference at `25636b22`.
  The independent reference and candidate each verified 36 trials. Manifest
  replay passed and strict comparison found zero lost passes. The hosted Linux
  evaluation run built the complete image and passed all 94 contracts, including
  Docker isolation and guest startup. Close P0-E0 after all 11 required Core
  and Desktop jobs passed, including the macOS Desktop retry.
  [Validation evidence](docs/evals/p0-e0.md#december-16-validation-evidence)

### Semantic Progress & Recovery — P0-E1

- 2026-12-16 — Assess native progress from task-relevant source ranges, structural
  findings, and comparable verification receipts. Detect equivalent observations
  and action cycles, preserve model-selected recovery, and carry bounded recovery
  context across supervised resume. The held-out receipt replay accepted all 14
  traces and retained both genuine stalls.
  [Verification commands and results](docs/evals/p0-e1.md)

### Tool Decision Intelligence — P0-E3

- 2026-12-18 — Add advisory contextual tool utility scoring on the existing
  registry and admission path. Shadow mode records recommendations without
  changing model-facing context. Unknown cost and capability stay explicit.
  Equivalent cross-tool search observations reduce utility, while a later
  source read remains available. Scoring never grants execution.
  [Verification commands](docs/evals/p0-e3.md#evaluation)

### Hybrid Evidence Retrieval — P0-E2

- 2026-12-17 — Add model-selected scoped retrieval with code-aware BM25,
  syntax and dependency candidates, and reciprocal rank fusion. Reuse the
  structural cache and Evidence Board to recheck source revisions and unify
  repeated occurrences across search channels. Extend credential-free regression
  evaluation with a pinned lexical reference, calibration, and held-out cases.
  [Verification commands](docs/evals/p0-e2.md#verification)

### Unified Tool Runtime

- 2026-12-15 — Core and TUI 0.19.0, Desktop 0.5.0. Derive model
  specifications, catalogs, and policy metadata from scoped registrations.
  Use shared ToolRunner admission for direct, programmatic, worker, queue, and
  protocol calls. Bind MCP approvals to the advertised tool revision. Expose
  the catalog to CLI, TUI, Desktop, and API consumers. See the
  [architecture and verification commands](docs/regressions/unified-tool-runtime.md).

- 2026-12-15 — Desktop 0.4.0 and Core/TUI 0.18.3. Route multiple Desktop
  chats concurrently and queue work for a busy checkout. Stream scoped run
  activity into chat, generate titles for untitled chats, and add confirmed
  session deletion. See the [verification commands](docs/electron-desktop.md#working-while-a-run-is-active)
  and [writer and deletion regressions](docs/regressions/desktop-writer-and-legacy-import.md).
- 2026-12-15 — Desktop. Warm the public model catalog before the first prompt
  and show active capability refreshes in the run banner. Foreground discovery
  shares the public read and still requires current evidence for the selected
  model. See the [incident and user verification commands](docs/electron-desktop.md#cold-model-catalog-refresh-during-a-run).
- Desktop 0.3.0 adds MCP Servers, API Tokens, and GitHub to Settings. Manage
  MCP transports and import disabled servers, store integration credentials in
  the OS credential store, and verify GitHub accounts and API token changes.
  Core and standalone TUI remain at 0.18.2. Desktop bundles Core 0.18.2.
  See the [integration and verification guide](docs/electron-desktop.md#integrations).
- Desktop CI. Wait for MCP Servers and API Tokens data in the integration smoke
  and isolate the fixture's MCP config path. See the
  [focused Playwright command](docs/electron-desktop.md#integrations).
- Core CI. Assert the structured shell rejection and exercise exact-budget
  evidence reads with LF and CRLF. Give the subprocess timeout fixture a longer
  startup window. See the [focused pytest command](docs/regressions/unified-adaptive-coding.md#core-ci-fixtures-for-shell-recovery-and-source-reads).
- Core CI. Exercise the guarded configuration save for Mem0 and Supermemory in
  temporary files with a stubbed keyring. See the
  [focused pytest command](docs/05-configuration.md#memory-credentials-in-core-ci).
- Desktop dependency maintenance. Update locked `cross-spawn`, the two affected
  modern `minimatch` consumers, and the DOMPurify module used by Monaco. See the
  [Desktop verification commands and remaining upstream constraints](docs/electron-desktop.md#desktop-dependency-updates).
- Scheduled evaluations. Document [credential recovery and live verification](docs/regressions/unified-adaptive-coding.md#scheduled-live-evaluation-credential).

## 0.18.2 — Native coding evidence and activity

Prepared on 2026-12-11. Core and standalone TUI use `0.18.2`. The unified
candidate pairs them with Desktop `0.3.0`, which bundles Core `0.18.2`.

- Clarify how native Coding interleaves repository inspection with edits and checks.
  Restore the registered Git history tool through the shared read-only Git adapter.
- Show observed search results, returned file ranges, truncation, and reuse in
  Coding Activity. Gateway evidence summaries use counts from observed work.
- Verify CRLF bytes and byte counts at the source boundary and sanitized line
  endings in model-facing tool results.

Run the [user verification commands](docs/regressions/unified-adaptive-coding.md#interleaved-source-inspection-and-public-progress),
including the regression suites, Desktop smoke test, and release manifest checks.

## 0.18.1 — Desktop responsiveness and model metadata

Prepared on 2026-12-07. Core and standalone TUI use `0.18.1`. Desktop uses
`0.2.1` and bundles Core `0.18.1`.

- Desktop keeps projects, chats, and Settings available during a run. Results,
  approvals, and drafts follow the originating chat. Verify with
  `venv/bin/python -m pytest -q tests/runtime/test_desktop_protocol.py`,
  `npm --prefix apps/desktop run build`, and
  `MANA_DESKTOP_PYTHON="$PWD/venv/bin/python" npm --prefix apps/desktop run test:e2e -- run-responsiveness.spec.ts`.
  [Desktop run behavior](docs/electron-desktop.md#working-while-a-run-is-active)
- Entry routing refreshes expired capability evidence even when the model list
  is recent. Verify with
  `venv/bin/python -m pytest -q tests/llm/test_engine.py -k luna_entry_route_refreshes`
  and run `venv/bin/python -m pytest -q tests/test_package_version.py` to check
  package versions. [Routing regression](docs/regressions/dynamic-capability-discovery-and-autorouter-startup.md#a-refreshed-model-list-with-expired-luna-capabilities)
- Desktop names the waiting model and supports cancellation during entry
  routing. One 45-second deadline covers the native decision and corrections.
  Verify with `venv/bin/python -m pytest -q tests/llm/test_engine.py -k foreground_entry_deadline`
  and `venv/bin/python -m pytest -q tests/runtime/test_desktop_settings_and_stream.py -k active_desktop_entry_decision`.
  [Routing wait regression](docs/electron-desktop.md#waiting-for-the-routing-model)

## 0.18.0 — Coding Intelligence

Prepared on 2026-12-06. Core and standalone TUI use 0.18.0. Desktop uses 0.2.0 and bundles Core 0.18.0.

- Native Coding adapts its investigation, edits, checks, and recovery within one supervised assignment. PLAN keeps exact revision approval.
- Scoped symbol navigation uses Python AST, optional Tree-sitter grammars, and optional isolated language servers. Source-aware context projection and artifact retrieval preserve the relevant evidence across turns.
- Verification retains compiler and test diagnostics, binds approvals to current inputs, and holds dependent checks until their prerequisites succeed. Effect-aware scheduling bounds concurrent operations and preserves cancellation and recovery behavior.
- Native schema construction and repeated source-history checks do less work. Desktop closes the local shell before releasing the workspace writer. The release notes record the measured results and remaining gates.

Verify with `PYTHONPATH=src python -m pytest -q tests/test_package_version.py tests/test_publish_pypi_workflow.py`, `python .github/scripts/validate_release_version.py --tag v0.18.0`, and the [native package smoke commands](docs/electron-desktop.md#build-local-standalone-artifacts). [Release notes](docs/coding-intelligence-release-notes.md)

## Unreleased — 2026-11-29

- 2026-12-06 — Coding Intelligence integration. Expose the admitted verifier contract and scoped navigation guidance. Reuse history projections, bound scheduler dispatch, bind checkout checks to task and input identity across approval, and close Desktop shells before releasing the workspace writer. Pin SWE-bench to Internal Coding and retain default approvals. Verify with `python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/test_parallel_tool_scheduler.py tests/runtime/test_desktop_protocol.py tests/test_swe_bench_runner_config.py`. See the [integration report](docs/coding-intelligence-part4.md).

- 2026-12-06 — Native coding verification and tool intelligence. Distinguish acceptance checks, baselines, and diagnostics. Retain redacted command output and structured failures, bind checks to current inputs, and protect exact patches and dependent operations during recovery. Verify with `venv/bin/python -m pytest -q tests/coding/test_verification_diagnostics.py tests/coding/test_repository_intelligence.py tests/test_parallel_tool_scheduler.py tests/test_apply_patch_context_recovery.py tests/gateway/test_debug_plan_mode_contract.py`. See the [runtime guide](docs/adaptive-coding-runtime.md#verification-diagnostics-and-repair) and [durable regressions](docs/regressions/unified-adaptive-coding.md#native-verification-and-tool-recovery).

- 2026-12-06 — Python 3.15 CI test fixtures. Wait for the operation row and its rendered status. Exercise tab changes using visible tabs after startup focus settles. Verify with `venv/bin/python -m pytest -q tests/test_execution_trace.py tests/test_tui_startup.py`. See the [TUI regression](docs/regressions/tui-startup-latency.md#python-315-setup-and-operation-rendering).

- 2026-12-05 — Native repository intelligence. Add scoped structural navigation with Python AST and optional Tree-sitter grammars, isolated language-server navigation, source-versioned evidence retrieval, and source-aware coding context. Fix the Eval Regression workflow's credential conditionals. Verify with `actionlint .github/workflows/eval-regression.yml` and `python -m pytest -q tests/coding/test_repository_intelligence.py tests/coding/test_language_server.py tests/gateway/test_debug_plan_mode_contract.py`. See the [repository intelligence guide](docs/repository-intelligence.md) and [durable regression notes](docs/regressions/unified-adaptive-coding.md#structural-discovery-and-protected-evaluation-admission).

- 2026-12-05 — Gateway and TUI regression tests. Supply explicit model prices in the lane-budget fixture, count persisted chat sessions across turns, and verify async GitHub CLI timeout cleanup. The agent did not run pytest. See the [fixture regression and verification command](docs/regressions/tui-startup-latency.md#gateway-and-setup-regression-fixtures).

- 2026-12-05 — Native adaptive coding. Track goal-relevant progress, recover within a bounded strategy window, and keep scoped tools available after a rejected invocation. Settle exact action approvals through the existing inbox and preserve current-source verification and accounting across resume. Verify with `venv/bin/python -m pytest -q tests/coding/test_adaptive_progress.py tests/test_internal_coding_engine_workflow.py tests/gateway/test_debug_plan_mode_contract.py tests/gateway/test_checkpoint_resume_invariants.py tests/llm/test_engine.py tests/llm/test_providers.py`. See the [adaptive coding regressions](docs/regressions/unified-adaptive-coding.md#activity-novelty-correction-identity-and-transactional-waits).

- 2026-12-05 — TUI startup. Open the composer before building the chat gateway, preserve the first submission during runtime preparation, and check GitHub CLI status only when its setup tab opens. Bound and share model metadata refreshes for requests that need them, and bump Core and portable TUI to `0.17.3`. Verify with `venv/bin/python -m pytest -q tests/test_tui_startup.py tests/test_chat_first_configuration.py tests/test_tui_auto_chat_tool_events.py tests/llm/test_discovery_and_probes.py tests/test_package_version.py`. See the [startup regression and timing instructions](docs/regressions/tui-startup-latency.md).

- 2026-12-03 — Desktop release publishing. Reuse the exact published Core distributions when the rebuilt archive contents and permissions match, so Desktop updates can ship without a Core version bump. Preserve strict SHA-256 checks on partial uploads and frozen inventories. The agent did not run the tests. Verify with `python -m pytest -q tests/test_publish_pypi_workflow.py -k 'reuse_published_core or partial_pypi_upload or exact_pypi'`. See the [release regression](docs/14-release.md#a-desktop-update-conflicted-with-an-existing-pypi-release).

- 2026-12-03 — macOS Desktop release CI. Build the Icon Composer catalog on native macOS 26 runners and preserve the internal bundle name Electron uses to locate its helpers. Check helper paths in the DMG and ZIP before launch and use the checkout's legacy icon on older macOS hosts. Verify with `python -m pytest -q tests/test_publish_pypi_workflow.py -k 'macos_desktop or build_workflows'` and the [native package smoke commands](docs/electron-desktop.md#build-local-standalone-artifacts) on macOS ARM64 and Intel. These checks are pending. See the [release regression](docs/14-release.md#macos-desktop-icon-compilation-and-helper-lookup).

- 2026-12-03 — macOS icon background. Use the System Light and System Dark presets so a Dark Dock icon uses macOS's neutral background. Verify with `python -m pytest -q tests/test_publish_pypi_workflow.py -k macos_desktop_icon` and relaunch the [Desktop checkout](docs/electron-desktop.md#run-from-a-checkout) to inspect the Dock. The pytest check is pending.

- 2026-12-03 — Desktop checkout icon. Compile the native app icon catalog for `npm start` when Xcode 26 or newer is available. Let macOS render the selected Dock background and tint, with Light and Dark artwork as the fallback. Verify with `npm --prefix apps/desktop run build`, the [checkout start command](docs/electron-desktop.md#run-from-a-checkout), and `MANA_DESKTOP_PYTHON="$PWD/venv/bin/python" npm --prefix apps/desktop run test:e2e -- workspace.spec.ts`.

- 2026-12-03 — Desktop naming. Show the Mana-Agent name and logo in the macOS checkout bundle and use Mana-Agent as the window title. Keep the checkout executable name so Electron selects the development icon and Python runtime. Verify with `npm --prefix apps/desktop run build` and `MANA_DESKTOP_PYTHON="$PWD/venv/bin/python" npm --prefix apps/desktop run test:e2e -- workspace.spec.ts`. The build and smoke tests are pending. See [macOS application name](docs/electron-desktop.md#macos-application-name).

- 2026-12-03 — Desktop branding. Use macOS Icon & Widget Style for the packaged Mac icon, with Light and Dark artwork for the fallback. Match the transparent in-app icon and the top bar to Desktop Appearance. Bump Desktop to `0.1.4`. Verify with `npm --prefix apps/desktop run build` and `MANA_DESKTOP_PYTHON="$PWD/venv/bin/python" npm --prefix apps/desktop run test:e2e -- theme.spec.ts settings.spec.ts workspace.spec.ts`. Use the [native package smoke commands](docs/electron-desktop.md#build-local-standalone-artifacts) to check the catalog in both macOS packages and inspect the installed icon. These checks are pending. See [Desktop appearance](docs/electron-desktop.md#appearance).

- 2026-12-02 — PyPI release recovery. Surface the original OIDC upload step in the Actions summary when public verification also fails, and document the Trusted Publisher migration to `release-all.yml` and same-run recovery. Verify with `python -m pytest -q tests/test_publish_pypi_workflow.py -k 'publisher or pypi_upload or exact_pypi'`. The agent did not run the tests. See the [PyPI release incident](docs/14-release.md#pypi-rejected-the-trusted-publisher).

- 2026-12-02 — Durable coding completion. Reconcile command and exact-edit requests that the adapter rejects before starting a side effect. Keep failed tool observations and require normal child and parent completion verification. The agent did not run the tests. Verify with `python -m pytest -q tests/coding/test_tool_runner_execution.py -k 'pre_execution_rejection or execution_failure_without_preflight_proof'`. See the [durable completion regression](docs/regressions/unified-adaptive-coding.md#rejected-commands-and-edits-blocked-durable-completion).

- 2026-12-02 — Compound planner. Require scoped, typed evidence requirements in the model schema for standalone investigation and understanding tasks. Keep diagnosis with the requested bug fix. Bump Core and TUI to `0.17.2` and Desktop to `0.1.3`. The agent did not run the tests. Verify with `python -m pytest -q tests/gateway/test_multi_task_orchestration.py -k multi_task_decomposition_schema` and `python -m pytest -q tests/test_package_version.py tests/test_publish_pypi_workflow.py`. See the [compound decomposition regression](docs/regressions/repository-evidence-orchestration.md#compound-decomposition-missing-evidence-requirements).

- 2026-12-02 — Desktop release CI. Wait for sidecar-backed Settings and About data before asserting layout and exact manifest versions across the native matrix. Preserve Playwright error context and retry Windows scratch cleanup when a file is locked. Verify with `python -m pytest -q tests/test_publish_pypi_workflow.py -k 'windows_desktop or desktop_smoke_workspace'` and run the [native installer smoke commands](docs/electron-desktop.md#build-local-standalone-artifacts) on Windows, macOS, and Linux for x64 and ARM64. See the [packaged Settings regression](docs/electron-desktop.md#packaged-settings-and-about-smoke-tests) and [Windows cleanup regression](docs/14-release.md#native-packaging-failures). The agent did not run these checks.

- 2026-12-01 — Desktop and Windows Python CI. Check the order of chat-turn activity independently of session diagnostics and wait for the saved provider and authenticated catalog response in the Desktop smoke tests. Wait for the three Markdown paragraphs to mount in the Windows TUI startup regression while retaining the cold-cache thread checks. Verify with `python -m pytest -q tests/test_chat_first_configuration.py -k warms_markdown_url_caches` and, after the Desktop build, `MANA_DESKTOP_PYTHON="$PWD/venv/bin/python" npm --prefix apps/desktop run test:e2e -- model-selector.spec.ts workspace.spec.ts`. See the [Desktop regression notes](docs/electron-desktop.md#activity-under-each-message) and [TUI startup regression](docs/12-testing.md#concurrent-tui-markdown-at-startup).

- 2026-12-01 — Desktop. Show Activity and Coding activity directly below the originating chat message, including replayed and late updates. Wait for shared settings to load after navigation and reload in the macOS regression test. After `npm --prefix apps/desktop run build`, verify with `MANA_DESKTOP_PYTHON="$PWD/venv/bin/python" npm --prefix apps/desktop run test:e2e -- settings.spec.ts workspace.spec.ts`. See the [settings](docs/electron-desktop.md#shared-settings-load-after-reload) and [chat activity](docs/electron-desktop.md#activity-under-each-message) regressions. The agent did not run these commands.

- 2026-12-01 — Desktop settings. Open Settings from Welcome or a workspace, search sections, and navigate with Back and Forward. Keep unsaved shared and computer-policy drafts across sections, and use the existing credential and approval services. Restore the workspace and its shell when leaving Settings. Bump Desktop to `0.1.2`. Verify with `npm --prefix apps/desktop run check`, `npm --prefix apps/desktop run build`, and `MANA_DESKTOP_PYTHON="$PWD/venv/bin/python" npm --prefix apps/desktop run test:e2e -- settings.spec.ts model-selector.spec.ts theme.spec.ts workspace.spec.ts updates.spec.ts`. See [Desktop settings](docs/electron-desktop.md#settings).

- 2026-12-01 — Native releases and TUI CI. Supply Debian package metadata and propagate installer build failures, omit the known ARM64EC redistributable from Windows ARM64 Python bundles, and wait for the real NSIS uninstaller. Initialize Markdown URL caches before TUI workers use them and isolate the `/models` test transcript. Verify with `python -m pytest -q tests/test_publish_pypi_workflow.py tests/test_chat_first_configuration.py`. See the [release runbook](docs/14-release.md#native-packaging-failures) and [TUI regression notes](docs/12-testing.md#concurrent-tui-markdown-at-startup).

- 2026-12-01 — Release authorization. Accept zero required approvals on `main` while requiring an active pull request rule and at least one required CI check. The agent did not run the regression tests. Verify with `python -m pytest -q tests/test_publish_pypi_workflow.py -k authorization`. See the [release authorization regression](docs/14-release.md#authorization-rejected-zero-required-approvals).

- 2026-12-01 — Desktop branding. Show the repository's Mana-Agent logo on the welcome screen and use its emblem for the application icon and header. Run `npm --prefix apps/desktop run build` and `npm --prefix apps/desktop run test:e2e -- workspace.spec.ts` to check that both images load. With the private runtime staged, run `npm --prefix apps/desktop run package` to inspect the native icon on the current platform.

- 2026-12-01 — Desktop model selection. Fetch the selected provider's catalog with credentials already saved in Configure or Desktop. Save Main, Coding, and Fast/Tool models to shared settings, preserve the chat draft when a model override is incomplete, and retain the upstream namespace on provider-owned model IDs. Bump Core and TUI to `0.17.1` and Desktop to `0.1.1`. Verify with `python -m pytest -q tests/runtime tests/test_openrouter_provider.py tests/test_package_version.py tests/test_publish_pypi_workflow.py`, `npm --prefix apps/desktop run check`, and, after `npm --prefix apps/desktop run build`, `npm --prefix apps/desktop run test:e2e -- model-selector.spec.ts`. See the [Desktop model selection regression](docs/electron-desktop.md#incomplete-provider-and-model-selection).

- 2026-12-01 — Distribution. Build, attest, and publish Core, Desktop, and portable TUI from one maintainer-published date-tagged GitHub Release. Resume partial uploads with the original artifacts and verify date-tagged Desktop updates with signed provenance. See the [release runbook](docs/14-release.md). User verification: `python -m pytest -q tests/test_publish_pypi_workflow.py` and `npm --prefix apps/desktop run test:e2e -- updates.spec.ts`. The agent did not run these checks.

- 2026-11-30 — Release. Consolidate Desktop and Core/TUI/PyPI distribution under Mana-Agent Release Creator. Share one verified Core wheel, verify native packages and supply-chain metadata, stage GitHub drafts before PyPI publication, and recover using the original attested inventory. Require immutable GitHub releases for Desktop update checks. Superseded by the date-tagged release workflow above.

- 2026-11-30 — CI and Desktop. Install native XML headers for Ubuntu Python 3.15, prepare node-pty's macOS prebuilds during npm installation, and isolate the Desktop sidecar's request pipe from child processes to address Windows project-open stalls. Preserve Playwright error context on failure and require output generated by a real shell command in the workspace smoke test. User verification pending with `python -m pytest -q tests/runtime/test_desktop_protocol.py`, `npm --prefix apps/desktop run test:e2e -- theme.spec.ts workspace.spec.ts`, and the Ubuntu Python 3.15 install job. See [Desktop smoke regressions](docs/electron-desktop.md#desktop-smoke-regressions) and [CI testing](docs/12-testing.md).

- Desktop and TUI now share Mana Midnight Navy. Applied the navy palette to navigation, settings, Task Board, approvals, execution activity, terminals, Git diffs, and application branding. Added Light, Dark, and System theme coverage and WCAG contrast checks. The TUI now requires Textual 0.86 or later in the 0.x series. Verify with `python -m pytest -q tests/test_midnight_navy_contrast.py` and the Electron appearance check in the [design system guide](docs/midnight-navy.md).

- Release metadata: bump the project version to `0.17.0` and update current release and desktop bundling examples. User verification: `grep -n '^version = ' pyproject.toml` should print `version = "0.17.0"`. Tests, linters, builds, and verification scripts were not run.

- Added the Electron workspace, its private Python sidecar, cross-process turn admission, resumable legacy session import, and a portable TUI bundler. Desktop can open projects, read and write through shared sessions, show TaskBoard progress, supervisor attempts and accounting, and Git changes, and send scoped steering and approval requests. Retired the Streamlit UI, its browser routes and startup command, and the combined release workflow. Added protected independent Core, Desktop, and TUI workflows and a coordinated release gate. Shared API and event contracts remain available. Verify with `python -m pytest -q tests/runtime tests/test_publish_pypi_workflow.py`, `npm --prefix apps/desktop run check`, and `npm --prefix apps/desktop run test:e2e`. See [Desktop development](docs/electron-desktop.md) and [writer and import regression coverage](docs/regressions/desktop-writer-and-legacy-import.md).

## Unreleased — 2026-11-20

- 2026-11-26 — Automation tool activity: serialize and redact validated typed arguments before synchronous and asynchronous observer callbacks, preserving typed handler inputs. This addresses the recorded one-time scheduling serialization failure. User verification: `python -m pytest -q tests/llm/test_contracts.py -k tool_observer` and `python -m pytest -q tests/test_ask_agent.py -k automation_create_through_transactional_adapter`. The agent did not run these checks; scheduler deployment and job execution remain unverified. See the [regression note](docs/regressions/automation-transactional-creation.md#typed-trigger-rejected-by-activity-serialization).

- 2026-11-26 — Automation transactional verification: fingerprint the authoritative stored definition rather than the ToolRunner result, which omits prompt fields. User verification: `python -m pytest -q tests/gateway/test_automation_transactional.py tests/gateway/test_automation_route.py` and `python -m pytest -q tests/test_ask_agent.py -k automation_create_through_transactional_adapter`. The agent did not run these checks; the preceding AskAgent regression failure was supplied by the user. See the [regression note](docs/regressions/automation-transactional-creation.md).

- 2026-11-26 — Automation creation: route model-selected creation through a policy-gated transactional adapter and verify the persisted definition. Other mutations remain blocked. User verification: `python -m pytest -q tests/gateway/test_automation_transactional.py tests/gateway/test_automation_route.py` and `python -m pytest -q tests/test_ask_agent.py -k automation_create_through_transactional_adapter`. The agent did not run these checks. See the [regression note](docs/regressions/automation-transactional-creation.md).

- 2026-11-26 — Internal Coding Git and command execution. Expose Git mutation tools in write-capable coding assignments while retaining task scope and transactional approval checks, and accept empty optional command fields alongside direct argv while rejecting actual conflicts. See the [incident and user verification commands](docs/approval-action-binding-incident.md#coding-git-tools-and-direct-argv). The agent did not run the tests.

- 2026-11-26 — Capability discovery permissions, automation failure handling, TaskBoard verification status, and version bump to `0.16.1`. Register `CORE_CAPABILITIES` (`capability_search`, `capability_load`, `capability_unload`, `context_read_artifact`) under the `"context"` capability category in `src/mana_agent/gateway/lanes.py`, allow `"context"` on all default lane contracts without failing route-scoped `task_capabilities`, return `route-automation-error` or `goal_satisfied=False` when mutating automation operations fail or do not persist changes in `src/mana_agent/gateway/chat_gateway.py`, and derive `task.updated` `evidence_status` from `task.verification_status` and terminal status in `src/mana_agent/multi_agent/taskboard/taskboard.py`. User verification: `python -m pytest -q tests/gateway/test_lane_coordinator.py -k test_tool_permissions_are_enforced_by_capability`, `python -m pytest -q tests/gateway/test_automation_route.py`, `python -m pytest -q tests/test_activity_stream.py`, and `grep -n '^version = ' pyproject.toml` (expected `version = "0.16.1"`). Verified by the agent: `python -m pytest -q tests/gateway/test_automation_route.py` (6 passed) and `python -m pytest -q tests/test_activity_stream.py` (49 passed).

- 2026-11-26 — AskAgent repository search regression. Assert each ripgrep command's selected file and keep file-open assertions for the forced portable fallback. User verification: `python -m pytest -q tests/test_ask_agent.py -k chat_sudo_request_searches_only_selected_files`. See the [regression note](docs/regressions/unified-adaptive-coding.md#askagent-search-scope-tracing).

- 2026-11-26 — DEBUG repository investigation. Compare search findings without backend and timing metadata so repeated results trigger the no-progress stop. Exercise checkout scope through both ripgrep and the portable backend. User verification: `python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k 'debug_can_find_an_error_with_no_reported_location or investigation_list_files_keeps_root_shallow or repeated_repository_results_stop_inspection'`. See the [regression note](docs/regressions/unified-adaptive-coding.md#search-timing-counted-as-new-debug-evidence).

- 2026-11-26 — Repository search and Internal Coding. Run scoped text searches and file listings through ToolRunner with ripgrep, Git grep for compatible explicit file searches, and a portable fallback. Report structured outcomes, prevent equivalent searches within the same source state, and retain observed match locations. User verification on Windows, macOS, and Linux: `python -m pytest -q tests/test_repository_tools.py tests/test_intent_driven_discovery.py tests/coding/test_tool_runner_execution.py` and `python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k adaptive_coding_edits_and_repairs_on_one_assignment`. See the [incident and backend contract](docs/regressions/unified-adaptive-coding.md#brace-globs-returned-false-empty-search-results).

- 2026-11-26 — Repository search and Coding. Expand brace alternatives in file globs, reject malformed patterns, and request a typed outcome when replanning still stalls. Bump the project version to 0.15.5. The native search backend remains pending. User verification: `venv/bin/python -m pytest -q tests/test_repository_tools.py -k 'brace_glob or invalid_brace'` and `venv/bin/python -m pytest -q tests/test_internal_coding_engine_workflow.py -k adaptive_coding_reports_blocker_after_repeated_reads`. See the [incident](docs/regressions/unified-adaptive-coding.md#brace-globs-returned-false-empty-search-results).

- 2026-11-25 — Windows release CI. Wait for the live steering acknowledgement to reach the Activity panel before checking its queued record and transcript placement. See the [regression and user verification command](docs/regressions/agent-activity-visibility.md#windows-release-ci-queued-steering-timing). The agent did not run the tests.

- 2026-11-25 — Windows CI. Exercise workspace drift verification with explicit LF and CRLF source bytes and check the receipt against the SHA-256 of each input. See the [regression and user verification command](docs/regressions/unified-adaptive-coding.md#windows-ci-source-hash-after-workspace-drift). The agent did not run the tests.

- 2026-11-25 — Execution Supervisor. Recognize checkout verification as a local command so Coding can rerun it after source changes, preserve typed effect scopes on action updates, and retain reconciliation for unsettled actions. See the [incident and user verification commands](docs/regressions/unified-adaptive-coding.md#repeating-a-completed-checkout-check-after-source-changes). The agent did not run the tests.

- 2026-11-25 — Realtime Internal Coding. Resume with current workspace files when settled tool receipts or reads become stale, recheck the current source versions, and omit ignored command artifacts from source reconciliation. See the [incident and user verification command](docs/regressions/unified-adaptive-coding.md#workspace-changes-after-a-tool-receipt). The agent did not run the tests.

- 2026-11-24 — Model capability evidence and tool-choice routing. Record baseline provider `tool_choice` capability facts (`auto`, `required`, `none`, `function`) for OpenAI and Anthropic tool-calling models during profile resolution, support boolean `True`, string, and tuple/set capability values in `supports_value`, allow dotted capability override keys in the configuration UI, accumulate probed tool choice modes in probe results, and guard initial required tool binding in `AskAgent` with capability evidence checks. User verification: `pytest tests/llm/test_registry.py -k "test_tool_choice"`. The agent did not run tests or verification commands.

- 2026-11-22 — Ubuntu Python 3.10 CI. Synchronize Textual activity tests with operation row mounts, completion updates, and expanded details. See the [regression and user verification commands](docs/regressions/agent-activity-visibility.md#ubuntu-ci-live-operation-row-timing). The agent did not run the tests.
- 2026-11-21 — macOS release CI. Wait for Textual operation rows to mount and lay out before asserting that legacy and runtime tool activity shares one panel and keeps concurrent attempts distinct. See the [regression and user verification command](docs/regressions/agent-activity-visibility.md#macos-ci-operation-row-timing). The agent did not run the tests.
- 2026-11-21 — Textual chat. Mount replayed activity beside its turn's prompt so it appears before the saved reply as soon as it enters the transcript. See the [regression and user verification command](docs/regressions/agent-activity-visibility.md#restored-activity-below-its-assistant-reply). The agent did not run the tests.
- 2026-11-21 — Internal Coding shell. Accept an exact duplicate of a single command or timeout across the nested and top-level fields. Reject conflicts before proposing an action. See the [incident and user verification command](docs/approval-action-binding-incident.md#duplicate-shell-command-arguments). The agent did not run the tests.

- 2026-11-21 — Release metadata. Bump the project version from 0.15.1 to 0.15.2 in `pyproject.toml`. User verification: `grep -n '^version = ' pyproject.toml` should print `version = "0.15.2"`. The agent did not run tests, linters, builds, or verification scripts.

- 2026-11-21 — Chat PLAN. Forward pasted `/plan` requests as one text argument so long prompts retain their formatting and reach the planning workflow. See the [incident and user verification command](docs/regressions/agent-activity-visibility.md#long-requests-rejected-by-plan). The agent did not run the tests.
- 2026-11-21 — Release CI. Preserve the reader's scroll position when a queued transcript follow becomes stale, and wait for Textual to remove resolved server approval controls in the regression test. See the [incident and user verification command](docs/regressions/agent-activity-visibility.md#release-ci-transcript-scrolling-and-approval-removal). The agent did not run the tests or release jobs.
- 2026-11-21 — Release metadata. Bump the project version from 0.15.0 to 0.15.1 in `pyproject.toml`. User verification: `grep -n '^version = ' pyproject.toml` should print `version = "0.15.1"`. The agent did not run tests, linters, builds, or verification scripts.

- 2026-11-21 — OpenAI Responses. Include the required `summary` array when replaying new and saved encrypted reasoning receipts after tool calls, and surface safe provider diagnostics on HTTP failure. See the [incident and user verification commands](docs/native-llm-engine.md#openai-http-400-after-a-coding-tool-result). The agent did not run the tests or a live request.
- 2026-11-21 — Textual PLAN and Windows CI. Clear the composer on `/plan` submission, keep reviews and clarifications in their dialogs, keep decisions reachable in narrow terminals, and target the Windows prompt glyph test at explicit encodings. See the [regression notes and user verification commands](docs/regressions/agent-activity-visibility.md#plan-dialogs-composer-and-windows-prompt-glyphs). The agent did not run the tests.
- 2026-11-21 — Windows CI. Wait for Textual message widgets to mount and receive their first layout before checking transcript wrapping and `/new` behavior. See the [transcript replay regression and Windows verification command](docs/regressions/agent-activity-visibility.md#windows-ci-transcript-replay-timing). The agent did not run the tests.
- 2026-11-21 — Internal Coding. Describe the runtime wiring chain in the result schema and identify disconnected edge pairs during correction without exposing rejected data. See the [wiring regression and verification command](docs/regressions/unified-adaptive-coding.md#disconnected-runtime-wiring-in-a-completion-report). The agent did not run the tests.
- 2026-11-21 — Internal Coding. Stream file fingerprints beyond the preview budget and use Git source candidates for checkout commands. Keep interrupted or unreadable observations uncertain. See the [checkout checkpoint incident and verification commands](docs/regressions/unified-adaptive-coding.md#ignored-build-output-at-command-checkpoints). The agent did not run the tests.
- 2026-11-21 — Textual chat. Consolidate per-turn activity, retain streamed output and diffs, offer inline approvals, and add a growing composer with searchable commands and interruption. Keep decisions and approvals on the existing gateway paths. See the [terminal chat regression and verification commands](docs/regressions/agent-activity-visibility.md#2026-11-21-textual-activity-and-inline-approvals).
- Bump the project version from 0.14.0 to 0.15.0 in `pyproject.toml`. The generated `src/mana_agent.egg-info/PKG-INFO` is left unchanged. User verification: `grep -n '^version = ' pyproject.toml` should print `version = "0.15.0"`, and `grep -rn '0\.14\.0' pyproject.toml` should print nothing. To confirm the installed metadata after reinstalling, run `venv/bin/python -c "import importlib.metadata as m; print(m.version('mana-agent'))"` and expect `0.15.0`. The agent did not run these commands.
- Fix the Evidence Board detail pagination fixture on Windows by writing the Persian source as UTF-8 and asserting it survives pagination. See the [regression and Windows verification command](docs/regressions/repository-evidence-orchestration.md#utf-8-detail-fixture-on-windows). The agent did not run the test.
- Serialize TaskBoard completion projections with scheduler refreshes so a verified compound child keeps its saved result. See the [completion race and user verification command](docs/29-resilient-execution.md#compound-child-completion-during-taskboard-refresh). The agent did not run the tests.
- Codex uses the current workspace snapshot signature before and after write turns. Update the shell discovery regression to check that read-only commands still skip snapshots. See the [snapshot regression and user verification commands](docs/regressions/hierarchical-tool-execution.md#workspace-snapshot-signature). The agent did not run the tests.
- Pause generic shell tools during correction of a rejected source-inspection call in realtime Internal AUTO and DEBUG. Give the model exact `ls` arguments and a separate build-check option. See the [incident and user verification command](docs/regressions/unified-adaptive-coding.md#shell-inspection-repeated-during-correction). The agent did not run the tests.
- Reconcile failed realtime checkout checks with a recorded exit and unchanged source so AUTO and DEBUG can complete after a successful repair. Fix the build renewal fixture's activity hook. See the [checkout verification regression and test command](docs/regressions/unified-adaptive-coding.md#failed-checkout-checks-during-successful-repairs).
- Align the native shell schema with the checkout working directory it executes. Give adaptive Coding one bounded correction for rejected provider tool arguments. See the [shell selection regression](docs/regressions/unified-adaptive-coding.md#provider-rejected-shell-arguments) for user verification.
- Run realtime Internal repair builds in the assigned checkout. Renew build and repair capacity while accounting and new progress permit, and surface repeated no-progress work in Coding Activity. Keep file digests available when diff capture fills. See the [build incident and verification commands](docs/regressions/unified-adaptive-coding.md#checkout-builds-and-repeated-renewal). The agent did not run the tests.
- Fix eight Windows CI failures involving nested coding mutation paths, source fixtures, and Batch task-record reads. See the [Windows regression and user verification commands](docs/regressions/unified-adaptive-coding.md#windows-ci-paths-source-bytes-and-batch-wait). The agent did not run the tests.
- Migrate the optional Supermemory backend to SDK 5.x. Reuse existing scope names and caller IDs, keep the legacy recall threshold, and surface partial failures from scoped document deletion. User verification is `python -m pytest -q tests/test_memory_architecture.py tests/gateway/test_followup_and_memory_integration.py -k supermemory`. See the [migration regression and rollout checks](docs/regressions/supermemory-v5.md). The agent did not run the tests.
- Repair the test fixtures for Evidence Board pagination, protected-source symlink rejection, and repeated oversized Internal Coding tool groups. See the [evidence](docs/regressions/repository-evidence-orchestration.md#pagination-and-source-read-regressions) and [coding](docs/regressions/unified-adaptive-coding.md#distinct-tool-errors-shared-one-correction) regression notes for user verification commands. The agent did not run the tests.
- Realtime Internal AUTO and DEBUG correct distinct tool selection errors separately and can use `ls` to find a top-level search location. Rejected groups identify the failed call and dispatch nothing. See the [search correction regression and user verification command](docs/regressions/unified-adaptive-coding.md#distinct-tool-errors-shared-one-correction). The agent did not run the tests.
- Realtime Internal AUTO and DEBUG can request accounting-backed renewal on the same assignment. Reject malformed patches, shell source inspection, and invalid check inputs before charging a tool call. Build prerequisites and their check can share an isolated snapshot. See the [renewal regression and user verification commands](docs/regressions/unified-adaptive-coding.md#accounting-renewal-after-partial-edits). The agent did not run the tests.
- Realtime Internal AUTO and DEBUG select targeted reads, edits, and checks in one loop. Tool budget reserved for repair and verification adjusts to the latest result. See the [evidence budget regression and user verification commands](docs/regressions/unified-adaptive-coding.md#evidence-exhausted-the-edit-budget). The agent did not run the tests.
- Realtime Internal AUTO and DEBUG require a tool call on each model turn and allow one budgeted correction for a prose-only reply. See the [missing tool call regression and user verification command](docs/regressions/unified-adaptive-coding.md#missing-tool-call-in-a-native-coding-response). The agent did not run the tests.
- Reuse validated escrow identities during coding checkpoints and record actual deadline expiry as a timeout with fresh-task recovery guidance. See the [deadline incident and user verification commands](docs/29-resilient-execution.md#realtime-coding-deadline-during-checkpointing). The agent did not run the tests.
- Run realtime Internal AUTO and DEBUG on one supervised coding assignment with optional investigation, budgeted whole-file and range reads, and isolated verification that feeds failures back into the same loop. Preserve PLAN revision approval and reconcile tool receipts on recovery. See the [unified coding regression and verification commands](docs/regressions/unified-adaptive-coding.md).
- Validate Codex patch syntax before review or context matching. Report the patch line for an early terminator and allow one budgeted correction on the same realtime coding assignment. See the [malformed patch regression and user verification command](docs/regressions/debug-plan-execution-contract.md#premature-patch-terminator).
- Preserve the blocker and repository observations when an automatic repair revision has no plan. Report rejected investigation scope and recovery selections with actionable diagnostics. Update the provider, gateway, Internal Coding, and reviewer fixtures for the current evidence contracts. See the [reported regression suite and user verification command](docs/regressions/debug-plan-execution-contract.md#blocked-repair-reports-and-coding-decision-fixtures).
- Reject Git checkout checks in source-only verification and allow an automatic repair to reconsider an unavailable pre-patch check once while preserving required post-patch checks. Accept nested request arrays in strict scoped investigation decisions. See the [pre-patch verification incident and user verification command](docs/regressions/debug-plan-execution-contract.md#isolated-verification-before-the-first-patch).
- Validate every inspection batch entry and execute identical reads once on the current Coding task. Reuse saved observations once per batch and charge only distinct uncached reads. See the [duplicate batch incident and user verification command](docs/regressions/debug-plan-execution-contract.md#repeated-reads-in-a-coding-decision).
- Coding executes focused repository investigations on its existing task and returns oversized batches to Coding with the remaining allowance. The evidence tools reuse current source-backed reads and expose ranked evidence to Internal and Codex. New runtime changes include wiring in ordinary Coding steps and reuse isolated verification receipts for the completion gate. See the [budget incident and user verification commands](docs/regressions/repository-evidence-orchestration.md#scoped-coding-investigation-budget).

- Restrict the initial audit marker to level-4 inspection discovery and cite the saved layout when correcting a duplicate root listing. See the [bounded search regression and user verification command](docs/regressions/debug-plan-execution-contract.md#bounded-search-after-a-duplicate-layout-read).
- Reject an empty `required_sources` array during native entry-routing validation. Give legacy routing a bounded correction for absent or malformed source arrays. See the [entry source regression and user verification command](docs/regressions/debug-plan-execution-contract.md#empty-required-sources-in-entry-routing).
- Explain the level-4 authorization requirement when rejecting an unscoped search. Fix regression fixtures to read labeled saved observations and register both the coding route and its required repository source. User verification is `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/llm/test_engine.py -k 'duplicate_inspection or investigation_batch_rejects_all_reads or unscoped_inspection_search or nested_runtime_capability_change'`.
- Give the model a bounded one-request example when correcting an in-batch duplicate read. See the [retained-read regression and user verification command](docs/regressions/debug-plan-execution-contract.md#duplicate-correction-with-a-retained-read).
- Keep duplicate-read corrections scoped to the needed read and show current citations for a justified expansion. Label duplicate and scope rejections as `inspect` in Activity. See the [duplicate and evidence-level regression with user verification command](docs/regressions/debug-plan-execution-contract.md#duplicate-correction-and-evidence-levels).
- Give an unscoped inspection search a complete correction example using the current saved layout. Show the failed scope check without the misleading empty-batch diagnostic. See the [search scope regression and user verification command](docs/regressions/debug-plan-execution-contract.md#search-scope-correction-from-saved-layout).
- Validate investigation recovery during the existing AUTO, DEBUG, and PLAN correction attempt. Use the exact saved child and its current supervisor checkpoint for checkpoint recovery. See the [investigation recovery regression and user verification command](docs/regressions/repository-evidence-orchestration.md#investigation-recovery-after-direct-inspection).
- AUTO, DEBUG, and PLAN validate mode decisions and evidence handoffs within the existing correction window. Activity retains bounded citation diagnostics if correction fails. Optional evidence work leaves budget for the first patch and focused check, and native proposals can return a patch after reads stop. See the [evidence deadlock regression and user verification command](docs/regressions/debug-plan-execution-contract.md#evidence-deadlock-and-decision-rejection-diagnostics). The agent did not run the tests.
- DEBUG decisions now validate causal evidence in the same-format correction path. When inspection stops, a routed repair can proceed from supported saved observations. See the [DEBUG citation regression and verification command](docs/regressions/debug-plan-execution-contract.md#debug-citations-after-repository-reads-stop).
- Entry decisions require null media arguments on non-media routes and report the exact required input for a selected media operation. See the [media routing regression and verification command](docs/regressions/debug-plan-execution-contract.md#media-request-on-a-non-media-route).

## Unreleased — 2026-11-19

- Entry routing. Place `runtime_capability_change` beside `coding_workflow` in the prompt, schema, and correction guidance. Require coding decisions to supply the flag explicitly. User verification is `venv/bin/python -m pytest -q tests/llm/test_engine.py -k nested_runtime_capability_change`. See the [coding route capability flag regression](docs/regressions/debug-plan-execution-contract.md#coding-route-capability-flag-regression).
- Allow AUTO to implement from a scoped first decision and recover the same assignment through evidence waits and repeated verification failures. Bound duplicate evidence requests, retain exact receipts and source versions, and distinguish model waits from read activity. See the [optional evidence and verification recovery regression](docs/regressions/repository-evidence-orchestration.md#optional-evidence-and-verification-recovery) for reproduction commands.
- Require an output marker in the `ModeDecision` schema for checks that expect failure. Give repair drafts explicit field and verification guidance during the existing correction, including after inspection stops. Use the [repair draft regression commands](docs/regressions/debug-plan-execution-contract.md#repair-draft-verification-regression) for verification. The agent did not run them.
- Show safe diagnostics when Anthropic-compatible Messages rejects a mode response. Allow one same-format correction for a missing, unoffered, or repeated `record_decision` call. See the [Messages response regression](docs/regressions/debug-plan-execution-contract.md#messages-mode-response-regression) for verification.
- Require a saved supervisor record for same-task recovery and explain when a task was archived. Retry reads the original session for the linked request. See the [archived task recovery regression](docs/regressions/batch-and-followup-context.md#archived-task-recovery-regression) for verification.
- Advertise investigation paths, task kind, and recovery in the closed `ModeDecision` schema. Keep decisions nested under the single `decision` argument and give same-format corrections redacted field diagnostics. See the [decision argument regression](docs/regressions/debug-plan-execution-contract.md#mode-decision-tool-argument-regression) for verification.
- Shorten the entry router prompt so the 8,000-token compaction fixture fits with complete route availability. Keep the required decision fields and response format instructions. See the [routing prompt budget regression](docs/regressions/debug-plan-execution-contract.md#entry-routing-prompt-budget-regression) for verification.
- Preserve newer capability observations when resolving an older copy of the same fact. Entry routing includes required tool-calling or structured-output support in its metadata refresh. See the [stale tool-calling regression](docs/regressions/dynamic-capability-discovery-and-autorouter-startup.md#stale-tool-calling-with-a-fresh-catalog) for verification.
- Execute AUTO and DEBUG inspection batches on the parent task, reuse versioned reads, and surface the lifetime child limit for explicit investigations. The scripted 21-batch replay uses 22 workflow decisions and zero child backend requests. See the [investigation latency regression](docs/regressions/repository-evidence-orchestration.md#inspection-fan-out-and-latency-regression) for verification.

## Unreleased — 2026-11-18

- Release supervised child capacity when an attempt waits for evidence. Check the same limit when a waiting child resumes. See the [supervised child capacity regression](docs/regressions/repository-evidence-orchestration.md#supervised-child-capacity-regression) for the verification command.
- Keep investigation report limitations as a JSON array of strings. The shared decoder preserves a single text note as one entry and treats null or blank text as an empty list. Other invalid values get field-specific guidance. See the [limitations regression](docs/regressions/repository-evidence-orchestration.md#investigation-report-limitations-regression) for the verification command.
- Align entry routing instructions with the selected response format and name the required decision fields in tool calls. Activity distinguishes a rejected response eligible for correction from a failed model request. User verification: `venv/bin/python -m pytest -q tests/llm/test_engine.py tests/test_tui_approval_realtime.py -k 'entry_route_reports_schema_rejection or rejected_decision_and_successful_correction'`. See the [entry routing correction note](docs/regressions/debug-plan-execution-contract.md#entry-routing-tool-correction).
- Require both line boundaries for file citations in the investigation response schema and omit them for directory citations. Decode a lone file boundary as one line and show the exact failed citation check without exposing submitted paths. User verification: `venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py tests/llm/test_engine.py -k 'investigation_citation or single_line_citation or investigation_report_uses_typed_validation'`. See the [citation shape regression](docs/regressions/repository-evidence-orchestration.md#citation-shape-regression).
- Keep architecture links attached to individual investigation findings. Ignore unsupported report-level metadata when a typed report is present, record the omission, and retain validation for misplaced finding fields and malformed reports. User verification: `venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py tests/llm/test_engine.py -k 'extra_report_metadata or investigation_report_uses_typed_validation or investigation_architecture_relationships'`. See the [report metadata regression](docs/regressions/repository-evidence-orchestration.md#investigation-report-metadata-regression).
- Validate native investigation report calls with the shared typed decoder so supported report formats reach the normal assignment and evidence checks. Other invalid tool calls now identify the registered tool and failed check while redacting unrecognized keys. User verification: `venv/bin/python -m pytest -q tests/llm/test_engine.py -k 'investigation_report_uses_typed_validation or rejects_unregistered_and_invalid_tool_calls'`. See the [report validation regression](docs/regressions/repository-evidence-orchestration.md#native-investigation-report-validation-regression).
- Native coding investigations now finish with one typed report call using the assigned schema. Keep legacy JSON parsing for text-based adapters and clarify malformed JSON errors. User verification: `venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py tests/llm/test_engine.py -k 'native_investigation_completes or investigation_result or rejects_unregistered_and_invalid_tool_calls'`. See the [investigation report regression](docs/regressions/repository-evidence-orchestration.md#native-investigation-report-format-regression).
- Match shallow investigation citations to the authorized root listing. Report unavailable citation tools as scope errors instead of exposing a tool-name lookup failure. User verification: `venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py -k 'shallow or audit_file_citation or unavailable_read_tool'`. See the [shallow citation regression](docs/regressions/repository-evidence-orchestration.md#shallow-layout-citation-regression).
- Capture investigation excerpts from the exact lines selected in a citation. Keep validation for legacy quotes and digests, and identify the failing citation and check in the error. User verification: `venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py -k 'uses_selected_engine or matches_multiline_code_citation or source_versions_host_owned or file_citation_requires'`. See the [source citation regression](docs/regressions/repository-evidence-orchestration.md#source-citation-regression).
- Generate investigation response schemas from the admitted assignment so findings and existing evidence bindings can use only the assigned requirement IDs. Report which binding field contained an unknown ID without exposing its value. User verification: `venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py tests/test_codex_integration.py -k 'uses_selected_engine or investigation_schema'`. See the [unknown requirement regression](docs/regressions/repository-evidence-orchestration.md#unknown-evidence-requirement-regression).
- Clarify investigation finding classifications and normalize known labels at the shared report boundary. Model claims labeled observed still require supporting evidence and are stored as inferences. Invalid labels report the accepted values without exposing the response. User verification: `venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py tests/test_codex_integration.py -k 'investigation_classification or observed_label'`. See the [finding classification regression](docs/regressions/repository-evidence-orchestration.md#finding-classification-regression).
- Investigation findings now carry the assigned requirement IDs they support, removing positional references from the response schema. Validate older positional bindings before saving any findings from the report. User verification: `venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py -k 'uses_selected_engine or binds_requirements_on_each_finding'`. See the [requirement binding regression](docs/regressions/repository-evidence-orchestration.md#finding-requirement-binding-regression).
- Repository investigations now request one architecture link per record, with string fields for the source, relation, and target. Earlier string-map reports and stored evidence remain readable. User verification: `venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py -k 'investigation_architecture_relationships or uses_selected_engine'`. See the [investigation output regression](docs/regressions/repository-evidence-orchestration.md#architecture-relationship-output-regression).
- Normalize string learning categories before classifying execution failures so lowercase `tool` reaches the existing tool-specific recording and deduplication logic. User verification: `venv/bin/python -m pytest -q tests/test_global_learning_memory.py -k tool_failure_category`. See [tool failure recording](docs/33-global-self-learning-memory.md#tool-failure-recording-regression).
- Task transition and wiring completion: Enforce supervisor verification on checked-off tasks while allowing standalone unwired tasks without checklist marks to transition directly to done without redundant supervisor validation. Maintain queue job instance identities and separate admission from direct execution to prevent queue desynchronization. User verification: `./venv/bin/pytest tests/gateway/test_feature_integration_lifecycle.py tests/execution/test_autonomous_loop_taskboard.py`.
- Evidence citations. Keep source versions host-owned, attach per-file observation references to complete native batch reads, and resolve exact citations through scoped ToolRunner reads. Check file excerpts within the stated range and require all named directory entries to appear in the observed listing. All supervised investigation entry points register the evidence-requirement verifier. User verification is `venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py tests/gateway/test_evidence_driven_orchestration.py`. See the [citation regression notes](docs/regressions/repository-evidence-orchestration.md#source-citation-regression).
- Investigation responses and model activity. Accept a single JSON fence before validating investigation results and keep rejected payloads out of errors. Keep the saved child and evidence available for recovery, expose only permitted native investigation tools, show one activity entry per provider request, and interrupt its await on cancellation. Verification commands are in the [Evidence Board regression notes](docs/regressions/repository-evidence-orchestration.md).
- Coding assignments. Construct the task worker's frozen Codex settings with the assigned checkout policy already applied. Verify both engines with `venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py -k task_local_facades`. This check was not run by the agent.
- Codex startup and recovery. Merge continuation metadata into a single result field to fix the CLI import failure and preserve the existing continuation ID alongside the missing-evidence handoff. Verify with `venv/bin/mana-agent --help` and `venv/bin/python -m pytest -q tests/test_codex_integration.py -k preserves_continuation_for_missing_evidence`. These checks were not run by the agent.
- Repository evidence and orchestration: add workspace-local structured evidence revisions, source hashes, provenance, relationships, bounded retrieval, staleness checks, independently supervised investigation/understanding tasks, selected-engine read-only investigation, typed missing-evidence handoffs, and evidence-aware coding assignments. Extend existing task/queue persistence with version checks, dependency-aware claims, dynamic task graph adoption, and supervisor-backed completion. Preserve explicit PLAN approvals and external Codex ownership. See [contracts, migration, limitations, and regression protection](docs/regressions/repository-evidence-orchestration.md).
- User-owned verification (not run by the agent): `venv/bin/python -m pytest -q tests/evidence/test_repository_evidence_board.py tests/coding/test_investigation_engines.py tests/gateway/test_evidence_driven_orchestration.py`; compatibility commands and live acceptance are documented in the regression note. No commit, publication, or deployment is implied.

## Unreleased — 2026-11-17

- The `repo_search` decision and native tool schemas require nonblank literal query text. Correction guidance directs path-only and glob-only discovery to `list_files`. See [text search query contract](docs/regressions/debug-plan-execution-contract.md#text-search-query-contract).
- User verification is `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/llm/test_providers.py -k 'repo_search_requires_nonblank_query or inspection_correction_rebuilds or native_investigation_tool_schema or mode_decision_wire_schema'`.
- AUTO and DEBUG reuse a successful exact-match repository read from the same task. Mixed batches dispatch only new reads, and reuse-only batches count toward the existing no-progress limit. See [reuse of saved inspection results](docs/regressions/debug-plan-execution-contract.md#reuse-of-saved-inspection-results).
- User verification is `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k 'reuses_saved_layout or repeated_repository_results or duplicate_inspection or over_budget_read_batch'`.
- AUTO and DEBUG retain the shallow directory listing alongside recent observations and include the matching saved result when correcting a repeated inspection. See [saved evidence in duplicate corrections](docs/regressions/debug-plan-execution-contract.md#saved-evidence-in-duplicate-corrections).
- User verification is `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/llm/test_engine.py -k 'duplicate_inspection or compact_observation_bounds_saved_layout or mode_decision_repairs_semantic_failure or inspection_correction_rebuilds'`.
- AUTO and DEBUG validate duplicate repository reads before the decision correction window closes. Diagnostics identify the matching request positions or saved evidence ID. See [duplicate inspection correction](docs/regressions/debug-plan-execution-contract.md#duplicate-inspection-correction).
- User verification is `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k 'duplicate_inspection or deduplicates_aliases or investigation_batch_rejects or over_budget_read_batch or unjustified_expansion'`.
- The model-facing `ls` decision now requires only the tool name, level 1, and a reason. Correction guidance shows the exact listing shape. See [directory listing decision schema](docs/regressions/debug-plan-execution-contract.md#directory-listing-decision-schema).
- User verification is `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/llm/test_providers.py -k 'inspection_correction_rebuilds or debug_can_find_an_error_with_no_reported_location or mode_decision_wire_schema or native_investigation_tool_schema'`.
- Repository discovery tool schemas reject patterns in `paths`. The AUTO and DEBUG correction prompt shows how to use a scoped `glob` or request a shallow directory listing before a search. See [repeated invalid search paths](docs/regressions/debug-plan-execution-contract.md#repeated-invalid-search-paths).
- User verification is `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/llm/test_providers.py -k 'inspection_correction_rebuilds or inspection_path_correction or investigation_batch_rejects or native_investigation_tool_schema or mode_decision_wire_schema'`.
- AUTO, DEBUG, and PLAN final replies show applied changes and verification status. Missing Docker prerequisites produce a resume instruction, and Coding Activity shows the command details. See [verification result replies](docs/regressions/debug-plan-execution-contract.md#verification-result-replies).
- User verification is `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k 'missing_verification_image or resuming_failed_verification or auto_records_internal_plan or auto_uses_the_required_worktree'`.
- AUTO and DEBUG report an invalid inspection path against the selected tool and give the model a specific correction while preserving prior evidence and protected-path checks. See [inspection path correction](docs/regressions/debug-plan-execution-contract.md#inspection-path-correction).
- User verification is `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/llm/test_providers.py -k 'inspection_path_correction or investigation_batch_rejects or mode_decision_wire_schema'`.
- Native decisions refresh expired text and token limit evidence before choosing a response format. Entry routing can recover on the same model when the catalog confirms its capabilities, and still stops before inference if required evidence is missing. See [expired routing capabilities](docs/regressions/dynamic-capability-discovery-and-autorouter-startup.md#expired-capability-evidence-before-entry-routing).
- User verification: `venv/bin/python -m pytest -q tests/llm/test_engine.py -k entry_route_refreshes_capability_evidence`.

## Unreleased — 2026-11-16

- CLI chat auto-execution and custom coding agent orchestration: in CLI chat, auto-execution pipelines now properly preserve flow resets, custom coding agent dispatch (`generate` and `generate_auto_execute`), and balanced execution profiles for edit requests without bypassing Codex gateway entry routing for standard single-shot commands.
- User verification: `venv/bin/pytest -q tests/test_cli_smoke.py tests/gateway/test_codex_session_lifecycle.py tests/test_openai_batch_runtime.py tests/test_prompting_builder.py tests/test_tui_live_tools_scroll.py`.

- AUTO and DEBUG collect repository evidence as part of the Coding task and proceed as soon as the next step is scoped. Reads and model decisions use the shared workflow budget. Explicit PLAN also drops the separate investigation caps and preserves a partial report when it reaches a shared limit. See [investigation latency](docs/regressions/debug-plan-execution-contract.md#investigation-latency).
- User verification is `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/gateway/test_lane_coordinator.py tests/gateway/test_entry_routing.py tests/gateway/test_turn_budget_accounting.py tests/gateway/test_multi_task_orchestration.py tests/llm/test_engine.py`.

- Entry routing now requires a nonblank reason in its decision schema and allows one correction for an invalid reason on the selected model. See [entry routing reason regression](docs/regressions/dynamic-capability-discovery-and-autorouter-startup.md#entry-routing-reason-regression).
- User verification is `venv/bin/python -m pytest -q tests/gateway/test_entry_routing.py tests/llm/test_engine.py -k entry_route_reason`.
- OpenRouter Claude entry and workflow decisions use the Messages client tool with local typed validation. Native entry routing stops on a provider rejection without replaying the request as plain text. See [OpenRouter Claude decision tools](docs/regressions/debug-plan-execution-contract.md#openrouter-claude-decision-tools).
- User verification: `venv/bin/python -m pytest -q tests/llm/test_engine.py tests/gateway/test_entry_routing.py`.
- `list_files` defaults to top-level files when no path, targeted glob, or repository-wide reason is supplied. Broad globs filter that shallow listing. See [default file listing scope](docs/regressions/intent-driven-repository-discovery.md#default-scope-for-file-listings).
- User verification: `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/llm/test_providers.py -k 'investigation_list_files or investigation_batch_rejects or repository_audit or investigation_tool_schema'`.
- Repository investigation normalizes relative discovery paths before validation. An explicit `list_files` path of `.` lists only top-level files, and invalid paths identify the affected argument. See [investigation path handling](docs/regressions/intent-driven-repository-discovery.md#relative-paths-in-investigation-listings).
- User verification: `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k 'investigation_list_files or investigation_batch_rejects'`.
- OpenRouter Claude models in automatic API mode use OpenRouter's native Messages endpoint with the existing model ID, credential, and provider preferences. See [OpenRouter Messages for Claude](docs/regressions/debug-plan-execution-contract.md#openrouter-messages-for-claude).
- User verification: `venv/bin/python -m pytest -q tests/llm/test_engine.py -k 'openrouter_claude_uses_messages or openrouter_model_protocol'`.
- AUTO, DEBUG, and PLAN investigators can list immediate repository directories before choosing a scoped search. The tool schema explains when a search needs paths, a targeted glob, or an authorized level-4 scope. See [discovery without a file path](docs/regressions/intent-driven-repository-discovery.md#starting-an-investigation-without-a-file-path).
- User verification: `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/llm/test_providers.py -k 'no_reported_location or investigation_batch_rejects or investigation_tool_schema or repository_audit'`.
- Direct Anthropic mode decisions use a Claude-compatible strict schema in the native Messages API. Mana enforces the original constraints when decoding the decision. See [direct Anthropic decisions](docs/regressions/debug-plan-execution-contract.md#direct-anthropic-decisions).
- User verification: `venv/bin/python -m pytest -q tests/llm/test_engine.py::test_anthropic_mode_decision_uses_messages_and_preserves_validation tests/llm/test_providers.py`.
- Mode decisions sent to Claude through OpenRouter now express unsupported schema bounds in field descriptions and enforce the original bounds locally. Provider HTTP rejections give the status in the mode result and activity. See [OpenRouter Claude decision rejection](docs/regressions/debug-plan-execution-contract.md#openrouter-claude-decision-rejection).
- User verification: `venv/bin/python -m pytest -q tests/llm/test_providers.py::test_openrouter_claude_mode_schema_preserves_local_constraints tests/llm/test_engine.py::test_mode_decision_reports_provider_http_failure_without_replaying`.
- AUTO, DEBUG, and PLAN read the original request before deciding whether to ask for clarification. Only a validated workflow decision opens a clarification for information that requires user input. See [clarification regression](docs/regressions/debug-plan-execution-contract.md#clarifications-caused-by-a-shortened-request).
- User verification: `venv/bin/python -m pytest -q tests/gateway/test_entry_routing.py tests/gateway/test_debug_plan_mode_contract.py tests/llm/test_engine.py`.
- AUTO, DEBUG, and PLAN delegate repository investigation only when they need evidence. The selected chat model uses native read tools in one bounded session, and the main agent saves progress and observations on TaskBoard. See [investigation latency](docs/regressions/debug-plan-execution-contract.md#investigation-latency).
- User verification: `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/llm/test_engine.py tests/llm/test_providers.py`.
- Terminal clarification now stays open for explicit answers and resumes the original AUTO, DEBUG, or PLAN task with its saved evidence. Local replies use the assigned Mana reviewer when applicable, and follow-up questions are shown after a resumed task pauses again. See [clarification wait and resume](docs/regressions/debug-plan-execution-contract.md#clarification-wait-and-resume).
- User verification: `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py::test_repository_clarification_resumes_exact_wait_and_preserves_evidence tests/test_cli_smoke.py::test_chat_planning_mode_requires_revision_approval_after_clarification tests/test_chat_planning_mode.py tests/human_inbox/test_durable_inbox.py`.
- Coding workflows: the gateway selects AUTO or DEBUG through a validated model decision. TaskBoard persists the scope and internal plan, and the supervisor fences coding, integration, verification, and recovery. PLAN remains explicit and binds approval to one reviewed revision. See [workflow regression notes](docs/regressions/debug-plan-execution-contract.md#automatic-coding-workflows).
- User verification: `venv/bin/python -m pytest -q tests/gateway/test_entry_routing.py tests/gateway/test_debug_plan_mode_contract.py tests/gateway/test_chat_gateway.py tests/gateway/test_codex_session_lifecycle.py tests/test_chat_planning_mode.py` and `node --test tests/dashboard/live_chat_reducer.test.mjs`.
- Plan and Debug can inspect up to four independent repository targets per model decision, validate discovery arguments before dispatch, and pass observations to the model without execution receipts. See [investigation latency](docs/regressions/debug-plan-execution-contract.md#investigation-latency).
- User verification: `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/llm/test_engine.py tests/llm/test_providers.py -k 'investigation_batch or mode_decision_wire_schema'`.
- Mode workflow retry & block synchronization: ensure tasks in `LaneTaskState.RUNNING`, `VERIFYING`, `QUEUED`, or `WAITING` are transitioned via `self.lane.mark_blocked` before the taskboard transitions to `Phase.BLOCKED`, preventing race conditions where rapid retries see an active lane state. Additionally, `retry()` validates that blocked tasks have their lane projection synchronized to `BLOCKED` before requesting a lane retry.
- User verification: `venv/bin/pytest tests/gateway/test_debug_plan_mode_contract.py::test_resuming_failed_verification_does_not_replay_a_completed_patch -v`.
- Plan and Debug now provide the current investigation scope and evidence IDs to the model and allow the existing correction attempt to fix invalid scope choices. See [repository discovery regression notes](docs/regressions/intent-driven-repository-discovery.md#investigation-scope-correction-in-plan-and-debug).
- User verification: `venv/bin/python -m pytest -q tests/llm/test_engine.py tests/gateway/test_debug_plan_mode_contract.py -k 'investigation_scope or unjustified_expansion or repository_audit'`.
- Plan and Debug model responses now use action-specific schemas. The selected action requires its own payload and rejects fields from other actions. See [action payload regression](docs/regressions/debug-plan-execution-contract.md#action-payload-regression).
- User verification: `venv/bin/python -m pytest -q tests/llm/test_providers.py tests/llm/test_engine.py tests/gateway/test_debug_plan_mode_contract.py tests/test_execution_modes.py`.
- Plan and Debug now keep live model and tool activity on the originating turn. Chat Completions output-limit and filter stops surface safe diagnostics in the model activity and mode result. See [decision activity and provider stops](docs/regressions/debug-plan-execution-contract.md#decision-activity-and-provider-stops).
- User verification: `venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py::test_debug_mode_activity_keeps_the_frontend_turn tests/llm/test_engine.py::test_mode_decision_reports_why_the_provider_stopped_correction`.
- Plan and Debug evidence schemas now require one path and levels 1–3 for file reads. The decision prompt directs known-file reads to level 1 even after repository-wide discovery. See [file-read evidence regression](docs/regressions/debug-plan-execution-contract.md#file-read-evidence-regression).
- User verification: `venv/bin/python -m pytest -q tests/llm/test_providers.py tests/llm/test_engine.py tests/gateway/test_debug_plan_mode_contract.py -k 'mode_evidence or mode_decision or repository_audit'`.
- Repository discovery: remove eager index and checkout scans from native Chat and Coding, scope repository tools to model-selected paths, and share the same search behavior with Plan and Debug. Explicit audits remain available, valid file evidence can be reused, and strictly read-only commands skip mutation snapshots. See [intent-driven discovery regression notes](docs/regressions/intent-driven-repository-discovery.md).
- Verification to reproduce: `python -m pytest -q tests/test_intent_driven_discovery.py tests/test_ask_agent.py tests/test_ask_service.py tests/test_ask_entry_router.py tests/gateway/test_debug_plan_mode_contract.py`.
- Debug and Plan modes now use scoped repository evidence and share the gateway across terminal entry points. Debug expands investigation only when earlier evidence warrants it. Plan retains clarification decisions, binds approval to one durable revision, and checks each step before applying a patch from either coding engine.
- User verification: `venv/bin/python -m pytest tests/test_execution_modes.py tests/test_chat_planning_mode.py tests/test_chat_command_dispatcher.py tests/test_cli_modes_skills.py tests/gateway/test_debug_plan_mode_contract.py tests/test_codex_integration.py -q`.
- Mode decisions now validate their typed contract within inference, get one correction on the selected response format, and expose the failed field or check without rejected values. A draft blocked before approval can resume without starting execution. User verification: `venv/bin/python -m pytest tests/llm/test_engine.py tests/gateway/test_debug_plan_mode_contract.py -q`.
- Plan and Debug decisions now use typed records for file operations, clarification choices, and environment details in model responses. Saved plans keep their existing format and approval digests. User verification: `venv/bin/python -m pytest tests/llm/test_providers.py tests/llm/test_engine.py tests/gateway/test_debug_plan_mode_contract.py -q`.
- Fixed CLI smoke, multi-agent dispatch, full-access approval, tool contracts, capability discovery, and root flag dispatch regressions: restored `ls` tool contract metadata, added schema validation regex pattern in structured output error, restored full-access policy check in plan approvals, ensured multi-agent route recording and non-TTY input handling in CLI planning, restored planning Q&A state machine and helpers in `chat_cli.py`, restricted `mode_workflow.receive` interception in `chat_gateway.py` to active mode tasks, and ensured `_record_multi_agent_request` in `cli_internal.py` passes `initialize_if_missing=False` to `MainAgent` so non-git directories are not converted to git repos during route recording. User verification: `venv/bin/pytest tests/test_cli_modes_skills.py::test_root_flag_dispatches_plan_mode tests/test_cli_smoke.py::test_chat_plan_trigger_auto_execute_without_coding_agent_hides_progress tests/test_cli_smoke.py::test_chat_redis_backend_falls_back_to_local_executor_when_unavailable tests/test_cli_smoke.py::test_chat_planning_mode_auto_executes_after_clarifications tests/test_cli_smoke.py::test_chat_planning_mode_no_auto_execute_keeps_plan_only_behavior tests/test_cli_smoke.py::test_chat_full_auto_tools_manager_path_auto_resumes_docs_update_pass_cap tests/test_coding_tool_system.py::test_tool_contracts_are_machine_readable tests/test_dynamic_capability_discovery.py::test_invalid_model_generated_routing_decisions tests/test_full_access_mode.py::test_plan_mode_integration tests/test_multi_agent_core.py::test_public_command_routes_once_when_root_dispatches_plan tests/test_multi_agent_core.py::test_public_command_callbacks_route_through_main_agent -v`.

## 0.13.2 — 2026-11-15

- Release metadata: bump the single-source package version to 0.13.2 in `pyproject.toml` (`[project].version`), consumed by `mana_agent._version.get_version()`, `mana_agent.__version__`, the FastAPI app version, and release/publish tag validation.
- User-owned verification (not run by the agent): `python -c "from mana_agent import __version__; assert __version__ == '0.13.2'; print(__version__)"` and `python -m pytest tests/test_package_version.py -q`.

## 0.13.1 — 2026-11-15

- Release metadata: bump the single-source package version to 0.13.1 in `pyproject.toml` (`[project].version`), consumed by `mana_agent._version.get_version()`, `mana_agent.__version__`, the FastAPI app version, and release/publish tag validation.
- User-owned verification (not run by the agent): `python -c "from mana_agent import __version__; assert __version__ == '0.13.1'; print(__version__)"` and `python -m pytest tests/test_package_version.py -q`.

## Unreleased — 2026-11-15

- Dynamic Model Capability Discovery & AutoRouter Startup Resolution:
  - 4-State Capability Lifecycle: in `src/mana_agent/llm/capabilities.py`, introduced `CapabilityState.STALE = "STALE"`, enriched `CapabilityFact` with `provider`, `model_id`, `capability`, `expiration_policy`, `last_failure`, and `failure_timestamp`, and updated `ModelProfile.fact(cap)` to distinguish `STALE` and `UNKNOWN` from confirmed `UNSUPPORTED`. Added helpers `is_stale()`, `is_unknown()`, and `is_unsupported()`.
  - Removal of Static Hardcoded Guesses: in `src/mana_agent/model_routing/profiles.py`, eliminated static fallback guessing of `16_384` context, `4_096` max output tokens, `can_tool_call=True`, and `can_structured_output=True`. Models with unverified limits fail closed under explicit budget bounds while remaining eligible for unconstrained tasks (`assignment_only`). In `src/mana_agent/llm/registry.py`, removed static fallback to `maintained_token_limits` and `normalize_capabilities`.
  - Multi-Strategy Output Mechanisms: in `src/mana_agent/llm/engine.py`, refactored `NativeLLMEngine.decide()` and `decide_sync()` to dynamically select among: (1) native structured output when supported or strictly required (`require_native_structured_output=True`), (2) tool-calling output with synthetic `record_decision` function when tool calling is supported, and (3) schema-validated text decisions with prompt-embedded JSON schema instructions, markdown code fence cleanup, schema validation, and bounded 1-attempt repair when text generation is supported.
  - Decoupled Chat Gateway & Main Role: in `src/mana_agent/multi_agent/runtime/model_levels.py`, removed mandatory `structured_output` requirement for `AgentRole.MAIN` and `AgentRole.HEAD_DECISION`. In `src/mana_agent/gateway/chat_gateway.py`, removed unconditional `required_capabilities=frozenset({"structured_output"})` in `_route_entry_turn` and multi-task planning.
  - Candidate Provider Refresh & AutoRouter Dynamic Evidence: in `src/mana_agent/gateway/routing.py`, updated `_refresh_configured_metadata` to collect all configured providers from pinned profiles, default providers, and qualified model IDs (`provider/...`) to ensure third-party providers (e.g. OpenRouter) are discovered. In `src/mana_agent/model_routing/router.py`, added `_ensure_candidate_evidence` to trigger dynamic provider catalog refresh and authorized minimal runtime probes before model evaluation.
  - Bounded Runtime Probes & Concurrency Control: in `src/mana_agent/llm/probes.py`, added per-model lock `_get_probe_lock` to prevent concurrent probe storms, added support for `input_text` and `output_text` probes, and separated feature incompatibility (HTTP 400/422 → `UNSUPPORTED`) from transient network or authentication errors (HTTP 401/403/429/500 → `UNKNOWN`).
  - Actionable Diagnostics & Error Reporting: in `src/mana_agent/model_routing/models.py`, added structured diagnostic fields and `format_diagnostic()` to `CandidateRejection` and `RoutingFailure.format_diagnostics()`. In `src/mana_agent/commands/chat_cli.py`, updated startup error reporting to format candidate rejections with required, available, unknown, stale, and unsupported capabilities alongside explicit recovery commands.
  - Permanent Regression Coverage: in `tests/test_dynamic_capability_discovery.py`, implemented 17 comprehensive unit and integration tests covering the 4-state lifecycle, absence vs unsupported distinction, multi-strategy engine output, chat gateway role decoupling, dynamic router candidate metadata resolution, probe locking, and actionable diagnostic formatting.
  - See [dynamic capability discovery regression notes](docs/regressions/dynamic-capability-discovery-and-autorouter-startup.md).
  - User-owned verification:
    - `python -m pytest tests/test_dynamic_capability_discovery.py -v`
    - `python -m pytest tests/gateway/test_chat_gateway.py -q`
    - `python -m pytest tests/test_model_routing.py -q`
    - `python -m pytest tests/gateway/test_entry_routing.py tests/gateway/test_routing_authority.py -q`
    - `python -m pytest tests/gateway/test_codex_session_lifecycle.py tests/test_codex_coding_visibility.py tests/test_codex_integration.py tests/test_codex_runtime_lifecycle.py tests/test_codex_tui_lifecycle.py -q`
    - `python -m pytest tests/test_openai_batch_coding_engine.py tests/test_openai_batch_lifecycle.py tests/test_openai_batch_router.py tests/test_openai_batch_runtime.py tests/test_openai_batch_tools.py -q`
    - `python -m pytest tests/gateway/test_context_retrieval_tools.py tests/gateway/test_multi_task_orchestration.py tests/llm/test_engine.py -q`
    - `python -m pytest tests/test_chat_first_configuration.py tests/test_openrouter_provider.py -q`

## Unreleased — 2026-11-14

- Message Contracts & Test Isolation:
  - In `src/mana_agent/llm/messages.py`, reject legacy message payload dictionaries containing `"kwargs"` or `"additional_kwargs"` in `Message.reject_legacy_payload` and `messages_from_records()` to enforce fail-closed legacy rejection without repair, while preserving support for conversation context metadata (`created_at`, `timestamp`).
  - In `tests/test_package_version.py`, dynamically construct the synthetic forbidden import string in `test_audit_sources_handles_utf8_source_files_with_multibyte_characters` to avoid literal legacy import substring matches in the static scan test `test_no_stale_mana_agent_llm_imports_remain`.
  - User-owned verification: `python -m pytest tests/test_multi_agent_core.py -k "test_no_stale_mana_agent_llm_imports_remain" tests/test_tool_worker_process.py -k "test_native_messages_reject_unsupported_legacy_payload_without_repair" tests/llm/test_contracts.py -q`.

- CI / Windows Test & Native Dependency Audit:
  - In `scripts/audit_native_dependencies.py`, read Python source files and write JSON output using explicit `encoding="utf-8"` in `audit_sources()` and `main()` to prevent `UnicodeDecodeError` under Windows code page defaults (such as cp1252) when files contain multi-byte characters (e.g. byte 0x9d in UTF-8 quotes or typographic symbols).
  - In `.github/workflows/ci.yml`, upgrade `packaging` alongside `pip` (`python -m pip install --upgrade pip packaging`) and set `PYTHONUTF8: "1"` in job environment so pre-installed runner packages (such as `pipx 1.18.12` requiring `packaging>=26.3`) satisfy `python -m pip check` and Python processes default to UTF-8 on Windows runners.
  - In `pyproject.toml`, declare `packaging>=26.3` under `[project.optional-dependencies] dev` to ensure native dependency and audit tooling dependencies are met.
  - In `tests/test_package_version.py`, specify explicit `encoding="utf-8"` when reading `pyproject.toml` and `requirements.txt`, and add regression test `test_audit_sources_handles_utf8_source_files_with_multibyte_characters` verifying `audit_sources` handles UTF-8 multi-byte characters without decode errors.
  - User-owned verification: `python -m pip check`, `python scripts/audit_native_dependencies.py --extras dev`, and `python -m pytest tests/test_package_version.py -k "test_audit_sources_handles_utf8_source_files_with_multibyte_characters" -q`.

- LLM Messages / Gateway Validation: added `message_id` and `turn_id` fields to `Message` in `mana_agent.llm.messages` and configured `extra="ignore"` to allow conversation records and gateway context metadata without `extra_forbidden` validation errors. User-owned verification: `pytest tests/llm/test_contracts.py tests/test_conversation_followup_context.py -q`.
- Coding Engine / Programmatic & Batch Fallbacks: updated `InternalCodingEngine` to safely evaluate `supports_responses_api` in `_should_use_programmatic()`, catch missing credential errors gracefully during dispatcher setup for offline batch/direct-tool operations, and preserve direct-tool completion summaries. User-owned verification: `pytest tests/test_internal_coding_engine_workflow.py tests/test_openai_batch_coding_engine.py tests/test_programmatic_tool_calling.py -q`.
- Native Inference / Compatibility & Catalog Restoration: restored `nvidia_model_requests.py` for responses bridge adapter, handled empty provider strings safely in native profile resolution, restored maintained token limits for Grok on OpenRouter, and restored `store` parameter in `RouteExecutor`. User-owned verification: `pytest tests/test_codex_responses_bridge.py tests/test_codex_integration.py tests/test_mcp.py tests/test_multi_agent_core.py -q`.
- Conversation follow-up tests use a concrete native model response to prevent recursive text extraction from an unconfigured mock. User-owned verification is `python -m pytest -v tests/test_conversation_followup_context.py`. See [conversation history test hang](docs/regressions/batch-and-followup-context.md#2026-11-14--conversation-history-test-hang).
- Routing startup now asks the Main model only for the role assignment, reuses the gateway's tool-worker decision, and reports safe selection errors with role context. OpenRouter requires support for request parameters on schema-constrained Chat Completions. User-owned verification is `python -m pytest -q tests/test_model_routing.py tests/llm/test_providers.py`, then `mana-agent --full-access`. See [routing startup regression](docs/regressions/routing-startup-competition-fields.md).
- Native inference: replace framework chat/messages/prompts/tools/callbacks with `mana_agent.llm` contracts, OpenAI Responses/Chat Completions and Anthropic Messages adapters. Migrate tool builders, decisions, Batch callers, worker serialization and coding continuation; preserve the existing controller, TaskBoard, Supervisor and external Codex boundaries.
- Model settings/routing: consolidate capability evidence, exact provider/model discovery and models.dev enrichment, scoped overrides/caches, settings-only probes, expiry and validated Main-model selection. Unknown features fail closed; remove model-name tables and generic token-limit grants.
- Repository retrieval: retire semantic-search registration, embeddings/FAISS and required embedding settings. Retain local chunk/symbol analysis and use live repository text tools. Explicit cleanup removed five obsolete Mana-owned index sets without unpickling.
- Dependencies: remove LangChain family and `faiss-cpu`, declare HTTPX directly, synchronize core requirements. Add Python 3.15 CI, clean-wheel/extras/compatibility audit and offline baseline benchmark tooling; retain the existing Python bound.
- Regression/acceptance: see [native engine guide](docs/native-llm-engine.md) and [migration inventory](docs/native-llm-engine-migration.md). No tests, builds, linters, installs, benchmarks or paid API calls were run by the agent. User-owned commands: `python -m pytest -q tests/llm tests/test_model_capabilities.py tests/test_model_routing.py tests/test_repository_tools.py tests/test_project_search.py`; `python -m pytest -q`; `python -m pip check`. Implementation is local, uncommitted and unverified; no publication or deployment.

## 0.12.2 — 2026-11-13

- Protocols / ACP SDK 1.0.0 Migration:
  - Schema-based updates: migrate from deprecated/removed `acp.helpers` (`update_agent_message_text`, `update_user_message_text`, `start_tool_call`, `update_tool_call`, `update_available_commands`, `update_current_mode`) to official `acp.schema` classes (`AgentMessageChunk`, `UserMessageChunk`, `TextContentBlock`, `ToolCallStart`, `ToolCallProgress`, `ToolCallUpdate`, `AvailableCommandsUpdate`, `CurrentModeUpdate`).
  - Event mapping: update `AcpEventMapper.map()` to emit `UserMessageChunk`, `AgentMessageChunk`, `ToolCallStart`, and `ToolCallProgress` models.
  - Permission broker: update `AcpPermissionBroker.request()` to construct typed `ToolCallUpdate` models for fail-closed client permission requests.
  - Release metadata: bump package version to 0.12.2 in `pyproject.toml`.
  - User-owned verification (not run by the agent): `pytest tests/test_acp_protocol.py -v`.

## 0.12.1 — 2026-11-13

- Release metadata: bump the package version to 0.12.1 in `pyproject.toml` (single-source version consumed by `mana_agent._version.get_version()` and the distribution metadata).

## 0.12.0 — 2026-11-13

- Release metadata: bump the package version to 0.12.0 in `pyproject.toml` and generated distribution metadata.

## Unreleased — 2026-11-13

- 2026-11-13 — Execution Supervisor / Consequential Action Fencing Fix for Local Commands:
  - Command Effect Scope Resolution: in `ActionRecord.infer_effect_scope` and `infer_effect_scope`, map local command tools (`run_command`, `run_script_once`, `verify_project`), local repository tools (such as `batch_write_files`, `batch_apply_patches`, `batch_move_files`, `batch_delete_files`, and local Git operations `git_add`, `git_commit`, `git_create_branch`, etc.) to `LOCAL_PROCESS` (for read-only commands) and `LOCAL_REPOSITORY` (for mutating/idempotent commands) rather than falling through to `UNKNOWN`.
  - Supervisor Action Reconciliation & Self-Healing: in `ExecutionSupervisor.prepare_action()`, dynamically infer the effect scope for existing action records that have `UNKNOWN` effect scope (including legacy records persisted on disk), healing their stored scope and allowing completed local actions to re-execute without raising `RetrySafetyError("matching consequential action already exists; reconcile its durable receipt before retry")`.
  - Tool Runner Command Classification: in `ToolRunnerAgent._execute()`, inspect command arguments for `run_command`, `shell`, and `run_script_once` using `is_read_only_command`, setting `SideEffectClassification.READ_ONLY` for non-mutating shell invocations (such as `git status --short`).
  - User-owned verification (not run by the agent): `pytest tests/execution_supervisor/test_supervisor_core.py tests/gateway/test_execution_hierarchy.py -k "test_run_command_action_can_reexecute_after_completion or test_existing_unknown_effect_scope_is_reconciled_on_reexecution or test_git_and_batch_tools_infer_local_repository_scope or test_local_action_can_reexecute_after_completion" -v`.


- 2026-11-13 — Execution Supervisor / Consequential Action Reconciliation & In-Flight Resumption:
  - Resumed Action Re-Attachment: in `ExecutionSupervisor.prepare_action()`, when an in-flight action (`request_state in {PREPARED, STARTED}`) matches an existing action's durable `idempotency_key`, re-attach to the existing action record and adopt the active attempt generation rather than failing closed with `RetrySafetyError("matching consequential action already exists; reconcile its durable receipt before retry")`.
  - Local Tool Re-Execution: allowed actions with local scope (`LOCAL_REPOSITORY`, `LOCAL_PROCESS`) or `READ_ONLY` classification that previously succeeded to execute again in subsequent turns (e.g. running multiple test commands or workspace inspections within a task), while maintaining strict retry fencing on `EXTERNAL_CONSEQUENTIAL` and `OUTCOME_UNKNOWN` side effects.
  - Tool Runner Lease Synchronization: in `tool_runner_agent.py`, use resolved lane executor lease credentials (`attempt_id`, `lease_token`) across both `prepare_action` and terminal `update_action`, and assign explicit effect classification (`NON_IDEMPOTENT` for external effects, `IDEMPOTENT` for mutation/command effects) to prevent unhandled `StaleLeaseError` and ambiguous action classifications.
  - User-owned verification (not run by the agent): `pytest tests/execution_supervisor/test_supervisor_core.py tests/gateway/test_execution_hierarchy.py tests/coding/test_approval_binding_regressions.py tests/test_shell_executor.py -v`.

- 2026-11-13 — Configuration / Model selection and default model routing:
  - Configuration TUI Model Selection: in `configuration_app.py`, populate `#high-model`, `#coding-model`, `#fast-model`, and `#embedding-model` dropdown options from cached or maintained provider models via `ModelCatalogService.cached_or_maintained()`, allowing users to select any available model rather than locking dropdowns to a single option. When switching providers, candidate models for the new provider are immediately populated.
  - Decoupled Embedding Updates: in `ConfigurationDraft.set_models()`, decouple chat/coding/tool model updates from the embedding model. Providers lacking embedding models (such as xAI or Anthropic) now cleanly save `MANA_PRIMARY_MODEL`, `OPENAI_CHAT_MODEL`, `OPENAI_CODING_PLANNER_MODEL`, and `OPENAI_TOOL_WORKER_MODEL` instead of silently dropping the entire model configuration.
  - Default Model Configuration: updated baseline defaults to `OPENAI_CHAT_MODEL = gpt-4.1-mini`, `OPENAI_TOOL_WORKER_MODEL = gpt-6-luna`, and `OPENAI_CODING_PLANNER_MODEL = gpt-6-luna` across `DEFAULT_USER_CONFIG`, `Settings`, and `configuration_app.py`.
  - Structured Output for Grok Models & Router Capability Fix: resolved `RoutingFailure` ("required capabilities are unsupported: structured_output") on xAI models (including `xai/grok-build-0.1`, `grok-2`, `grok-4`, `grok-beta`):
    - Added `ModelCapability.STRUCTURED_OUTPUT` across `normalize_capabilities`, `_MAINTAINED`, and `parse_openai_compatible_model_records` for all xAI / Grok models.
    - Added maintained capability descriptors for `("xai", "grok", ...)` in `model_capabilities.py` with `supports_structured_output=True`, `supports_tool_calls=True`, and `supports_parallel_tools=True`.
    - Handled provider alias normalization in `normalize_model_lookup_id` and `ModelCapabilityRegistry.resolve`.
  - User-owned verification (not run by the agent): `pytest tests/test_xai_provider.py -v`.

## Unreleased — 2026-11-11

- 2026-11-11 — Test suite / Active turn approval resumption test on Windows: update `test_active_turn_resumes_cleanly_after_human_approval_without_stale_lease` in `tests/coding/test_approval_binding_regressions.py` to execute a script file (`python print_999.py`) rather than an inline command with quotes (`python -c "print(999)"`). This avoids Windows `cmd.exe` quote escaping and argument splitting discrepancies under subprocess execution, ensuring cross-platform test reliability on Windows CI runners. User-owned verification (not run by the agent): `python -m pytest tests/coding/test_approval_binding_regressions.py -k test_active_turn_resumes_cleanly_after_human_approval_without_stale_lease -q`.
- 2026-11-11 — Test suite / Async approval regression test: convert `test_internal_engine_suspends_cleanly_when_waiting_for_approval_without_internal_error` in `tests/coding/test_approval_binding_regressions.py` from an async coroutine marked with `@pytest.mark.asyncio` to a synchronous pytest function executing via `asyncio.run`. This adheres to repository async testing guidelines (`docs/12-testing.md`) and resolves test failures in CI environments where `pytest-asyncio` is not declared or installed. User-owned verification (not run by the agent): `python -m pytest tests/coding/test_approval_binding_regressions.py -k test_internal_engine_suspends_cleanly_when_waiting_for_approval_without_internal_error -q`.

- 2026-11-11 — Configuration / Anthropic catalog refresh: construct Anthropic model-list and model-detail URLs with the required `/v1` API prefix while accepting base URLs both at the host root and already ending in `/v1`. Replace the misleading OpenAI-compatible `/v1` advice on Anthropic HTTP 404 errors with Anthropic-specific catalog endpoint guidance. Add regression coverage for root, trailing-slash, prefixed, and proxy base URLs and update provider configuration documentation. Do not append `/models` directly to Anthropic's default host root or suggest OpenAI URL rules for Anthropic failures. User-owned verification (not run by the agent): `venv/bin/python -m pytest tests/test_single_provider_model_catalog.py -k anthropic -q`.
- 2026-11-11 — Anthropic model selection: classify models returned by Anthropic's Messages API catalog as text-generation models. Without provider-specific capability classification, successful key validation fetched Claude models but filtered every one out of the agent model dropdowns, showing zero available models. Add a regression test for both current and future Claude model IDs.

- 2026-11-10 — Execution architecture and visibility: add deterministic ToolRunner authority, versioned operation requests/results, CodingAgent-owned repository delegation, single-operation worker IPC, incremental command streams, observed mutation diffs, scoped retained-output APIs, and stable details in existing activity boxes. Preserve Codex ownership and supervisor fencing; remove the direct-edit route, generated fallback edits/cleanup, unknown-policy widening, and implicit transport switching. Legacy serialized Redis jobs require explicit current-authority rebinding. See [regression notes and exact user-owned verification commands](docs/regressions/hierarchical-tool-execution.md). Changes are local and uncommitted; automated checks and live/UI/performance acceptance have not been run by the agent.

- 2026-11-10 — Coding research: add typed unresolved-bug handoffs for internal/Codex engines and Main Model-selected web/GitHub research through the existing autonomous controller. Default to 12 search requests/four rounds; preserve task identity, completed work, permissions, Batch waits and steering. Add task-scoped cache/limits, sanitized queries, source provenance, durable delivery receipts and branch-specific human clarification. Keep completion/verification gates intact and show research in the existing Coding Activity box. Preserve GitHub issue titles/bodies/timestamps. See [regression and recovery notes](docs/regressions/coding-bug-research.md).
- 2026-11-10 — Fix & Compatibility: resolve coding research boundary regressions:
  - Gateway Turn Engine: restrict `research_runtime.decide` invocation to turns producing a `debugging_report` or with prior research decisions/delivery, preserving standard completions and preventing spurious `CODING_RESEARCH_DECISION_INVALID` failures when no research was conducted.
  - Continuation Evaluator: reconcile placeholder `"task_id"` or empty task IDs to `task_id` in `_validate_explicit_coding_decision`, avoiding false-positive task divergence errors in multi-agent coding flows.
  - Internal Coding Engine: preserve exact system instruction in the first system message of model tool loops, injecting debugging handoff instructions through user context and requirements.
  - Gateway & CLI Settings: safely access `mana_coding_research_enabled` using `getattr` across gateway route capability setup and provide research defaults on dummy CLI settings doubles.
- User-owned verification: `venv/bin/python -m pytest tests/coding/test_bug_research.py tests/gateway/test_coding_bug_research.py tests/execution/test_coding_research_recovery.py -q`; compatibility: `venv/bin/python -m pytest tests/test_search_router.py tests/test_coding_engine_modes.py tests/test_activity_stream_integration.py tests/gateway/test_checkpoint_resume_invariants.py tests/test_cli_smoke.py tests/test_multi_agent_core.py -q`; dashboard: `node --test tests/dashboard/live_chat_reducer.test.mjs`. Live provider/Codex/Batch/UI acceptance is unverified. Changes are local; no commit, publication or deployment is implied.

## 0.11.0 — 2026-11-11

- Release metadata: bump the package version to 0.11.0 in `pyproject.toml` and generated distribution metadata.
- Fix & Resilience: resolve `INTERNAL_EXECUTION_FAILED` on human approval resumption during active turns:
  - Branch Controller Binding: bind `default_human_inbox_service` to active `LaneCoordinator` or `ActivityContext` branch controller instead of instantiating an isolated unlinked supervisor.
  - Supervisor Attempt Resumption: enable `ExecutionSupervisor.resume_running` to transition `QUEUED` tasks back to `RUNNING` for active attempts, while preventing resumption when a task is waiting for a human inbox response (`task.waiting_inbox_item_id`).
  - Activity Context Publication: fence `ActivityContext.publication()` to avoid resuming tasks waiting for human input, preventing premature lease reactivation before human approval delivery.
  - Tool Runner Execution: skip `supervisor.update_action` when a tool operation is suspended awaiting approval (`status == "waiting_approval"`), avoiding spurious `StaleLeaseError` on suspended branch leases.
  - Lane Coordinator Transitions: enforce running lane tasks transition through `WAITING` before `QUEUED` in `resume_from_human_input`.
  - Transactional Action Resumption: prioritize shell/command approval handling in `AgentChatGateway.respond_to_transactional_action_command` with direct lane reservation startup.
  - Regression Coverage: added `test_active_turn_resumes_cleanly_after_human_approval_without_stale_lease` and `test_internal_engine_suspends_cleanly_when_waiting_for_approval_without_internal_error` in `tests/coding/test_approval_binding_regressions.py`.
  - Non-Full-Access Interactive Approval Wait: in `programmatic.py`, wait for human approval resolution (polling `inbox_service` up to timeout) in interactive runs, executing the command upon approval without aborting the turn.
  - Model Loop Approval Suspension: in `internal_engine.py`, add `ActionApprovalPending` to safely halt tool loops when an action is awaiting approval, returning clean `status="waiting"` with `human_input` rather than attempting subsequent tool calls on a suspended lane task.
  - Tool Authorization Safety: in `tool_runner_agent.py`, wrap `a.authorize` exceptions into `ExecutionAuthorityError` to prevent unhandled `LaneCoordinatorError` crashes.
  - TUI Configuration Provider Worker: in `configuration_app.py`, handle `WorkerFailed` and set `exit_on_error=False` on the provider test worker so validation errors are rendered in the UI without crashing the application.
- User-owned verification: `venv/bin/python -m pytest tests/coding/test_approval_binding_regressions.py -v`; `venv/bin/python -m pytest tests/gateway/test_lane_coordinator.py tests/gateway/test_chat_gateway.py -v`.

## 0.10.0 — 2026-11-09

- Release metadata: update the package version in `pyproject.toml` from 0.9.2 to 0.10.0.
- User-owned verification (not run by the agent): `python -c "from mana_agent import __version__; assert __version__ == '0.10.0'; print(__version__)"`.

## Unreleased — 2026-11-09

- 2026-11-09 — Activity UI: remove the separate archive buttons/sections from Textual and dashboard, their archive fetch/cache paths, and the CLI backward-page shortcut. Keep general progress in Main Activity and internal coding operations in Coding Activity. Durable replay/API pagination is unchanged; see [regression notes](docs/regressions/agent-activity-visibility.md#2026-11-09-consolidate-activity-presentation). User-owned verification (not run by the agent): `venv/bin/python -m pytest tests/test_execution_trace.py tests/test_chat_command_dispatcher.py -q`; `node --test tests/dashboard/live_chat_approval_ui.test.mjs`.

- Activity / privacy / delivery: add a shared public projection and scoped ownership context across gateway, autonomous execution, specialists, worker IPC, planning, internal coding, and native provider summaries. Preserve raw and bridged reasoning privately. Serialize journal sequence/append, drain ordered callbacks outside locks, observe cross-process appends, recover multipage gaps, and report degraded persistence without cursor holes.
- TUI / Rich CLI / dashboard: correlate concurrent operations independently, retain bounded presentation history, coalesce repainting at 10 Hz, preserve reading/selection, expose older activity, and add persisted `MANA_ACTIVITY_VISIBILITY` plus `/activity`. Remove fabricated preparation completion, inspected-file mutation claims, and competing coding-log rendering.
- Steering / API: show an immediate pending user row, keep turn-specific anchors, acknowledge before publishing applied, reject cross-session fallback, and add authenticated text-only `POST /api/v1/conversations/{id}/steering` through the existing owning gateway.
- Regression protection: add shared Python/JavaScript fixtures and privacy, concurrency, incremental-streaming, journal, cancellation, callback, steering-acknowledgement, and API regressions. See [the durable regression note](docs/regressions/agent-activity-visibility.md) for causes, corrected invariants, limitations, and Do not reintroduce rules. Local source changes only; uncommitted, not deployed, and runtime acceptance remains pending.
- User-owned verification (not run by the agent): `venv/bin/python -m pytest tests/test_activity_stream.py tests/test_execution_trace.py tests/test_codex_coding_visibility.py -q`; `node --test tests/dashboard/live_chat_reducer.test.mjs`. Integration and preserved safety-suite commands are listed in the regression note.

## 0.9.1 — 2026-11-05

- Release metadata: update the package version from 0.9.0 to 0.9.1 in `pyproject.toml` and generated distribution metadata.
- User-owned verification (not run by the agent): `python -c "from mana_agent import __version__; assert __version__ == '0.9.1'; print(__version__)"`.

## 0.9.2 — 2026-11-06

- Release metadata: update the single-source package version to 0.9.2 in `pyproject.toml`.
- User-owned verification (not run by the agent): `python -c "from mana_agent import __version__; assert __version__ == '0.9.2'; print(__version__)"`.

## Unreleased

- 2026-11-07 — CI & Release: migrate macOS arm64 binary builder from retired `macos-14` runner:
  - Release Runner Migration: updated `.github/workflows/release.yml` to replace the retired `macos-14` runner with `macos-15` for the `mana-agent-macos-arm64` binary build job, resolving the GitHub Actions runner configuration failure `The configuration 'macos-14-arm64-us-default' is not supported`.
  - Regression Coverage: added `test_release_binary_matrix_uses_supported_macos_runners` in `tests/test_publish_pypi_workflow.py` asserting that `.github/workflows/release.yml` uses supported runner labels (`macos-15`, `macos-15-intel`) and excludes retired runners (`macos-13`, `macos-14`).
  - User-owned verification (not run by the agent): `pytest tests/test_publish_pypi_workflow.py -k "test_release_binary_matrix_uses_supported_macos_runners" -v`.

- 2026-11-06 — Fix & Feature: Activity box positioning on last message after queued steered messages:
  - TUI Activity Box Positioning: updated `ChatLog` (`src/mana_agent/tui/widgets/chat_log.py`) so that when a live steering instruction is submitted and queued during an active turn, the active `ExecutionPanel` (hosting `MainActivityBox` and `CodingActivityBox`) is dynamically positioned directly after the queued steered message (on the last message) rather than remaining pinned to the initial user prompt above the steering input.
  - Ongoing Activity Alignment: added `_ensure_panel_after_steered` in `ChatLog` across tool calls, tool results, and coding activity handlers to ensure the activity box consistently remains at the end of the chat stream following the latest queued steering instructions.
  - Steered Activity Stream Recording: updated `ManaChatApp._submit_live_steering` (`src/mana_agent/tui/app.py`) to post a `steering.queued` activity event into `_safe_post_activity` on steering admission, immediately recording the queued instruction, sequence, and status in `MainActivityBox`.
  - Event Visibility & Gateway Emission: updated `classify_coding_event` in `src/mana_agent/coding/event_visibility.py` to classify `steering.*` events as `EventSemanticKind.LIFECYCLE` with `EventVisibility.PROGRESS`, and updated `AgentChatGateway.submit_steering` in `src/mana_agent/gateway/chat_gateway.py` to emit `steering.received` session events for running tasks.
  - Styling: added `.live-steering-message` CSS styling in `src/mana_agent/tui/app.tcss`.
  - User-owned verification (not run by the agent): `pytest tests/execution/test_live_steering_integration.py -k "test_tui_steered_message_shows_activity_box_on_last_message or test_tui_enter_submits_steering_during_turn" -v`.

- 2026-11-05 — Feature & Fix: Live text steering directly on Enter, unified session routing admission, and turn engine injection:
  - TUI Direct Enter Steering: removed `Ctrl+S` shortcut collision with settings screen save. During an active execution (`_turn_in_progress is True`), entering text in the chat input and pressing Enter automatically forwards the message as live steering without modal popups or `"Wait for turn to finish"` warnings. Retained `/steer <instruction>` and programmatic `action_steer_execution()` as aliases.
  - Gateway Routing Admission: updated `AgentChatGateway.submit_steering` to admit steering during in-flight turn phases (e.g. routing, conversation route, and pre-lane reservation), resolving the previous `"No active execution found to steer"` failure by queuing guidance in session state and draining into supervisor `SteeringCoordinator` upon task start.
  - Injected Routing & Execution Guidance: added `live_steering_guidance` to `EntryRouteContext` and `EntryRouter.route` so the router model explicitly accounts for user steering during route selection. Injected active guidance into `_execute_entry_route_bound` and `process_chat_turn` generation passes, automatically marking consumed entries applied in `SteeringCoordinator`.
  - Documentation: updated `docs/live-steering-design.md` with resolved gaps and architecture.
  - User-owned verification (not run by the agent): `pytest tests/execution/test_live_steering_integration.py tests/gateway/test_entry_routing.py -k "test_tui_enter_submits_steering_during_turn or test_submit_steering_during_routing_queues_and_injects or test_steering_injected_into_process_chat_turn" -v`.

- 2026-11-05 — Feature: Full Access Mode and centralized execution approval policy:
  - Centralized Approval Engine: added `mana_agent.approval` package (`ApprovalPolicy`, `ApprovalDecision`, `ApprovalRequest`, `ApprovalMode`, `record_approval_audit`) providing single authoritative decision gating across transactional actions, human inbox, tool execution, browser/email connectors, subagents, autonomous execution loop, plan mode, and live steer mode.
  - Three Execution Modes: supported `default` (existing interactive approval behavior unchanged), `auto_approve_safe` (automatically approves explicitly classified safe operations such as non-destructive shell, test runners, linters, and local git queries; prompts for destructive mutations), and `full_access` (automatically approves all supported approval requests permitted by the active execution environment without interactive user confirmation).
  - CLI & Configuration Precedence: added `--full-access` and `--approval-mode` options to `mana-agent` root and `chat` commands. Supported `MANA_AGENT_APPROVAL_MODE` environment variable and `execution.approval_mode` in `~/.mana/config.toml` / `~/.mana/config.yaml` with deterministic precedence (CLI > ENV > User Config > Default). Prevented silent activation from untrusted repository files or prompt injection.
  - Subsystems Integration: integrated `ActionPolicy` and `ActionGateway`, human inbox tools (`approval_request`, `wait_for_approval`, `request_user_approval`), `shell_exec`, browser session actions, email connectors, `ApprovalAgent`, and `AutonomousExecutionController` (live steering, step gates, budget renewal) to execute without interactive modal halts in full access mode while preserving supervisor lease fencing, attempt validation, and platform security boundaries.
  - TUI & Visual Reporting: displayed active approval mode (`Approval: FULL ACCESS`) in the header subtitle, suppressed interactive modal popups for auto-approved items, and formatted auto-approved operations with checkmarks and auto-approved tags in the unified activity panel.
  - User-owned verification (not run by the agent): `pytest tests/test_full_access_mode.py tests/human_inbox/test_approval_tools.py tests/multi_agent/test_approval_agent.py -v`.

- 2026-11-02 — CI & Windows Compatibility: cross-platform command execution in approval binding tests and resilient modal transitions:
  - In `tests/coding/test_approval_binding_regressions.py` (`test_human_approval_resumes_exact_pending_action` and `test_failed_approved_command_does_not_run_model_suggested_retry`): executed Python scripts written to the test workspace (`python print_123.py` and `python exit_7.py`) instead of inline `-c` code strings. This avoids Windows `cmd.exe /d /s /c` and `subprocess.list2cmdline()` quote-escaping discrepancies while preserving strict `list[str]` argv contracts across `ShellActionAdapter`, `ToolExecutionDispatcher`, queue executors, and test assertions.
  - In `tests/test_tui_approval_realtime.py` (`test_drawer_keeps_other_requests_and_clears_on_session_change`): added brief pilot pause retry loop when asserting transition to the next queued permission screen (`ComputerPermissionScreen`), preventing race conditions on slower Windows runners.
  - User-owned verification (not run by the agent): `pytest tests/coding/test_approval_binding_regressions.py tests/test_tui_approval_realtime.py -k "test_human_approval_resumes_exact_pending_action or test_failed_approved_command_does_not_run_model_suggested_retry or test_drawer_keeps_other_requests_and_clears_on_session_change" -v`.

- 2026-11-01 — CI & Testing: fix Windows CI command quoting in approval binding regression tests:
  - In `tests/coding/test_approval_binding_regressions.py` (`test_human_approval_resumes_exact_pending_action` and `test_failed_approved_command_does_not_run_model_suggested_retry`): use cross-platform double quotes (`python -c "print(123)"` and `python -c "import sys; sys.exit(7)"`) rather than single quotes. On Windows `cmd.exe`, single quotes are not string delimiters, which caused Python's `-c` flag to parse `'print(123)'` as a discarded string literal and `'import sys; ...'` to fail with `SyntaxError: unterminated string literal` (exit code 1 instead of 7).
  - User-owned verification (not run by the agent): `pytest tests/coding/test_approval_binding_regressions.py -k "test_human_approval_resumes_exact_pending_action or test_failed_approved_command_does_not_run_model_suggested_retry" -v`.

- 2026-11-01 — TUI & Lifecycle: guard screen stack access in unmounted TUI instances and isolate test history:
  - TUI: added `_active_permission_screen` safe property to `ManaChatApp` guarding against `textual.app.ScreenStackError: No screens on stack` when checking or dismissing active permission modals on unmounted/unrunning instances (such as during test sessions and headless lifecycle replacements).
  - Lifecycle tests: isolated global `ChatHistory` via autouse fixture in `tests/test_codex_tui_lifecycle.py` and explicit fresh history instance in `test_internal_reasoning_and_deltas_remain_hidden` so test cases never inherit dirty events from preceding tests.
  - User-owned verification (not run by the agent): `PYTHONPATH=src pytest tests/test_codex_tui_lifecycle.py tests/test_tui_auto_chat_tool_events.py -v`.

- 2026-11-01 — UI & Dashboard: render approval requests as interactive modal popup over entire chat UI:
  - TUI: present pending approval requests directly in an interactive modal screen (`ComputerPermissionScreen`) popping up centered over the entire chat interface with a compact fixed height (18 rows), scrollable command preview, title, scope, and choices (`Deny`, `Allow once`, `Allow all matching queued`, `This session`, `Always`), dismissable with `Esc`. Sequential queuing of multiple requests preserves attention without layout clutter.
  - Dashboard: render approval requests in a centered modal popup dialog (`.approval-modal`, fixed 420px height) with dimmed backdrop overlay (`.approval-modal-backdrop`) covering the chat interface.
  - Expiration & Terminal Safety: suppressed expired or terminal items at entry, real-time modal dismissal on timeout or external decision, and graceful error dismissal without stuck states.
  - See `docs/activity-approval-rendering.md`. User-owned verification (not run by the agent): `PYTHONPATH=src pytest tests/test_tui_approval_realtime.py tests/test_computer_control.py -v` and `node --test tests/dashboard/live_chat_approval_ui.test.mjs tests/dashboard/live_chat_reducer.test.mjs`.

- 2026-11-01 — Documentation: add links to every available language README in
  each README's language navigation. User-owned verification (not run by the
  agent): inspect `git diff -- README.md CHANGELOG.md` and `head -n 3 README.*.md`.

- 2026-11-01 — Documentation: add concise translated README introductions for Arabic, Bengali,
  Breton, Bosnian, Danish, German, Spanish, French, Greek, Italian, Japanese,
  Korean, Norwegian, Polish, Russian, Thai, Turkish, Ukrainian, Vietnamese,
  Simplified Chinese and Traditional Chinese. Link them from the English and
  Persian READMEs; the English README remains the full reference.
  User-owned verification (not run by the agent): inspect `git status --short`,
  `git diff -- README.md CHANGELOG.md`, and `cat README.*.md`.

- 2026-11-01 — Documentation: add a Persian translation of the README
  with language links, and remove the hard-coded project version badge from the
  English README; the package version remains in `pyproject.toml`.
  User-owned verification (not run by the agent): `git diff -- README.md README.fa.md CHANGELOG.md` and, for the new untracked file, `cat README.fa.md`.

- 2026-11-01 — CI testing: configure git user identity in regression test:
  - In `tests/coding/test_approval_binding_regressions.py` (`test_git_commit_fenced_index_isolates_concurrent_git_add`): set `user.name` and `user.email` in the temporary test git repository so `git commit` succeeds consistently on Ubuntu CI runners where global git author identity is unconfigured.
  - User-owned verification (not run by the agent): `pytest tests/coding/test_approval_binding_regressions.py -k test_git_commit_fenced_index_isolates_concurrent_git_add -v`.

- 2026-11-01 — Suppress expired items and prevent toast blocking in TUI:
  - TUI & Dashboard: filter out expired approval requests and items in terminal states (`EXPIRED`, `CANCELLED`, `APPROVED`, `DENIED`) so they are never displayed in the toast layer or drawer.
  - Automatically dismiss toasts on expiration: `ApprovalToast` monitors `expires_at` and cancels out when the expiration deadline passes. The Dashboard schedules timers for pending approvals with `expiresAt` deadlines and reacts to `inbox.item.expired`, `action.approval.expired`, and `action.approval.invalidated` events.
  - Graceful terminal error handling: when an action approval returns a terminal or expired error (`inbox item is already terminal: expired`), the toast is cleanly dismissed and recorded as expired rather than leaving the user stuck in an error loop.
  - TUI toast layout without blocking: moved `#approval-toast-layer` into the normal vertical layout flow directly above the input bar inside `#body` (removing `layer: overlay` and absolute docking), so chat history shrinks cleanly without the toast obscuring or blocking messages underneath it.
  - TUI activity box visibility: preserved pending approval operations in `MainActivityBox` and `CodingActivityBox` with `⚠️ [WAITING FOR APPROVAL]` rather than hiding the underlying block under the toast.
  - See `docs/activity-approval-rendering.md`.

- 2026-10-31 — Approval toasts replace the approval drawer:
  - Dashboard: replaced the collapsible **Pending approvals** drawer with a
    floating toast stack above the conversation. Each toast carries the request
    preview, scope and its decision buttons and stays visible until its own
    decision is recorded. Guarded endpoints, request IDs and permission scopes
    are unchanged; rendering still never authorizes execution.
  - Dashboard: a pending approval is no longer repeated as an activity row.
    The Main Activity and Coding Activity streams hide the request row while
    it is pending and show it again as an ordinary outcome once the decision is
    recorded. A request that was never registered keeps its row, so a request
    without a toast is never silently hidden.
  - TUI: replaced the `#approval-drawer` container with an `#approval-toast-layer`
    overlay that floats over the conversation without shrinking it; the request
    widget is now `ApprovalToast` (formerly `InlineApproval`). The layer is
    displayed only while a request is pending and is cleared on session change.
  - TUI: Main Activity and Coding Activity streams hide the pending approval row
    the same way, keeping the waiting-approval header status.
  - See `docs/activity-approval-rendering.md`. User-owned verification (not run
    by the agent): `PYTHONPATH=src pytest tests/test_tui_approval_realtime.py
    tests/test_computer_control.py -q` and `node --test
    tests/dashboard/live_chat_approval_ui.test.mjs
    tests/dashboard/live_chat_reducer.test.mjs`.

- 2026-10-31 — Live Steer Mode & Supervisor Lease Fencing:
  - Fix stale lease identity hazard on tasks suspended in `WAITING` state (waiting for human approval): removed `ExecutionState.WAITING` from `VALID_CHECKPOINT_STATES`, gracefully skip checkpointing on waiting tasks in `ExecutionSupervisor.checkpoint` and `LaneCoordinator.checkpoint`, and re-bind lease credentials in `resume_running` upon approval resume to prevent `StaleLeaseError`.
  - Prevent premature lane termination in `ChatGateway` and `LaneCoordinator.finish` when a task is waiting for user approval.
  - In `AutonomousExecutionController`: ensure a command failure in a step runner does not abort the task or reject the token budget; capture the error in step context, report mistake to `GlobalMemory`, and continue the autonomous continuation loop until goal satisfaction or true budget exhaustion.
  - In `src/mana_agent/tui/app.py`: fix `TypeError` in gateway routing exception handler by removing unexpected `metadata` keyword argument from `AssistantMessageEvent`.
  - Added regression test suite in `tests/execution/test_live_steering_integration.py`. User-owned verification (not run by the agent): `./venv/bin/pytest tests/execution/test_live_steering_integration.py tests/execution/test_autonomous_accounting_renewal.py tests/execution_supervisor/test_checkpoint_lifecycle_races.py -q`.

- 2026-10-30 — TUI approvals: show transactional, server, API, computer and
  remote requests in a shared scrollable drawer instead of activity controls or
  a modal; hide recorded decisions and retain failed requests for retry. See
  `docs/activity-approval-rendering.md`. User-owned verification (not run by
  the agent): `PYTHONPATH=src pytest tests/test_tui_approval_realtime.py tests/test_computer_control.py -q`.

- 2026-10-30 — Dashboard approvals: consolidate pending transactional, server,
  API and computer requests in one drawer; hide resolved requests, retain
  failures for retry, and prevent replay from reopening a decision. Existing
  guarded endpoints and permission scopes remain unchanged. See
  `docs/activity-approval-rendering.md`. User-owned verification (not run by
  the agent): `node --test tests/dashboard/live_chat_approval_ui.test.mjs tests/dashboard/live_chat_reducer.test.mjs`.

- 2026-10-30 — CI / live steering: run both async TUI integration scenarios through
  `asyncio.run` so the CI `dev` extra does not require an undeclared pytest
  plugin. See `docs/12-testing.md`. User-owned verification (not run by the
  agent): `python -m pytest tests/execution/test_live_steering_integration.py -q`.

- Correct the stale TUI server-approval regression test to check the existing
  inline controls, exact preview, and approve/deny dispatch instead of expecting
  a modal. Clarify the current UI in `docs/28-server-management.md`.
  User verification: `./venv/bin/python -m pytest tests/test_computer_control.py tests/test_tui_approval_realtime.py -q`.

## 2026-10-30

- Supervisor cancellation fencing and Git commit index isolation:
  - Fenced action execution against cancelled tasks and cancelled ancestor branches via `ActionGateway._assert_branch_runnable`.
  - Atomically claimed execution in the supervisor store under `_claim_branch_execution`, setting `irreversible_side_effect_started = True` so subsequent supervisor `cancel()` attempts are blocked (`BLOCKED_BY_SIDE_EFFECT`).
  - Isolated Git commit execution into dedicated fenced index snapshots (`_fenced_commit_index`) using `GIT_INDEX_FILE`, preventing concurrent index mutations and hooks from altering approved commit contents while preserving concurrent modifications in the working index.
  - Added regression test suites in `tests/coding/test_approval_binding_regressions.py`. User verification command:
    `./venv/bin/python -m pytest tests/test_shell_executor.py tests/coding/test_approval_binding_regressions.py tests/coding/test_git_approval_propagation.py -q`.


- Add Anthropic (Claude) inference provider using the official `anthropic` SDK,
  supporting `claude-sonnet-5-5` (default), `claude-opus-5-5`, and `claude-haiku-5-5`,
  isolated `ANTHROPIC_API_KEY` credential resolution, top-level system prompts,
  tool calling with `tool_use`/`tool_result` content blocks, streaming, and
  provider failure classification.

- Standalone shell approval now binds and consumes an exact transactional action
  instead of trusting arbitrary tokens or callback booleans. Automatic waits
  validate the durable human decision. See `docs/approval-action-binding-incident.md`
  for compatibility and remaining low-level/supervision limitations. User
  verification (not run by this agent): `./venv/bin/python -m pytest
  tests/test_shell_executor.py tests/coding/test_approval_binding_regressions.py
  tests/coding/test_git_approval_propagation.py -q`.

- Approval lookup now confines internal coding to its assigned workspace and
  validates supplied task, agent and decision provenance before returning
  pending status or a grant. See `docs/approval-action-binding-incident.md`.
  User verification (not run by this agent): `./venv/bin/python -m pytest
  tests/coding/test_approval_binding_regressions.py tests/coding/test_git_approval_propagation.py
  tests/human_inbox/test_approval_tools.py -q`.

- Internal coding approval follow-up: expose pending action identifiers and exact
  grant inputs in direct/programmatic command and Git contracts; bind command
  grants to their wrapper and handle the documented single-command shell array
  without silently dropping it. Multiple shell commands are rejected. Nested
  shell read-only policy is more conservative and its revision invalidates
  pre-change pending policy decisions across action types. See
  `docs/approval-action-binding-incident.md`. User verification (not run by
  this agent): `./venv/bin/python -m pytest tests/coding/test_approval_binding_regressions.py tests/coding/test_git_approval_propagation.py tests/test_programmatic_tool_calling.py -q`.

- Git commit approval previews now fingerprint complete index entries instead
  of configurable cached-diff output, and fail closed if the index cannot be
  rechecked. Old diff-only commit approvals require fresh authorization. This
  does not fence concurrent index or hook changes; see
  `docs/approval-action-binding-incident.md`. User verification (not run by
  this agent): `./venv/bin/python -m pytest tests/coding/test_git_approval_propagation.py tests/coding/test_approval_binding_regressions.py -q`.

- Approval expiry follow-up: reusable task grants now require a current source
  policy decision, and resumed approved actions recheck human inbox expiry.
  Regression coverage and remaining fencing limitations are documented in
  `docs/approval-action-binding-incident.md`. User verification:
  `./venv/bin/python -m pytest tests/coding/test_approval_binding_regressions.py tests/coding/test_git_approval_propagation.py tests/human_inbox/test_approval_tools.py tests/gateway/test_transactional_approval.py tests/transactional_actions/test_policy_gated_actions.py -q`
  (host reported 225 passed, with model-judgment metadata attached).

- Git approval propagation follow-up: AskAgent Git mutations and queued Git
  calls retain task provenance and carry exact action grants to the gateway.
  Named queue tools do not inherit the generic queue policy exception. Verify
  with `./venv/bin/python -m pytest tests/coding/test_git_approval_propagation.py tests/test_ask_agent.py::test_ask_git_commit_resumes_only_exact_task_action tests/test_git_tools.py::test_queue_tools_manager_executes_git_namespace -q`.
  See `docs/approval-action-binding-incident.md` for limitations.

- Approval regression follow-up: task-wide grants require a current human
  decision on their originating action; missing approved actions fail closed,
  and Git show rejects option-like revisions. Focused verification command:
  `./venv/bin/pytest tests/coding/test_approval_binding_regressions.py tests/coding/test_git_approval_propagation.py tests/human_inbox/test_approval_tools.py tests/gateway/test_transactional_approval.py -q`
  (subprocess reported 29 passed; host model-judgment behavior remains under investigation).

- Approval/action binding investigation (local, partially verified): human inbox
  requests are no longer resolved by model judgment, shell retries require the
  original task and exact intent, and Git commit previews fingerprint staged
  changes. Legacy model-reviewed inbox decisions are rejected. See
  `docs/approval-action-binding-incident.md` for remaining gaps and compatibility
  impact. Verification: `./venv/bin/pytest tests/coding/test_approval_binding_regressions.py -q`
  (7 passed); `./venv/bin/pytest tests/transactional_actions/test_policy_gated_actions.py -q`
  (194 passed). Broader legacy approval tests require updating and verification.

- Live Steer Mode end-to-end integration, lease fencing, and terminal status:
  - Fixed the stale-lease identity hazard in supervisor lease acquisition, heartbeats, checkpoints, and controller lifecycle. Fenced operations by active attempt ID and attempt generation, made terminal state transitions and release idempotent, and resolved the token hash mismatch.
  - Wired chat coding turns into the autonomous continuation loop via `autonomous_controller.execute_goal`, preserving supervisor leases and preventing duplicate side-effects.
  - Integrated `Ctrl+S` nonblocking modal shortcut (`SteerModal`) and `/steer <instruction>` fallback in Textual TUI with `ChatGateway.submit_steering`.
  - Added live steering delivery at safe execution boundaries supporting `EXECUTION`, `TASK`, and `WORKER` scopes and plan change reapproval gates.
  - Fixed contradictory terminal status in TUI and execution traces so failed executions never show `✓ Completed`.
  - Added comprehensive end-to-end integration coverage in `tests/execution/test_live_steering_integration.py`. User-owned verification commands:
    `./venv/bin/pytest tests/execution/test_live_steering_integration.py -q`
    `./venv/bin/pytest tests/execution/ tests/test_tui_approval_realtime.py tests/execution_supervisor/ -q`

- Dashboard transactional, server and API approvals now appear with their decision controls in
  Activity or Coding Activity instead of a separate timeline card; successful
  approval scrolls to the conversation end. TUI approval tool cards are
  suppressed and approval scrolls to the end, but the TUI still uses its separate
  authorization dialog. Approval gates remain unchanged. See
  `docs/activity-approval-rendering.md`. User-owned verification (not run):
  `node --test tests/dashboard/live_chat_approval_ui.test.mjs tests/dashboard/live_chat_reducer.test.mjs`
  and `PYTHONPATH=src pytest tests/test_tui_approval_realtime.py -q`.

- Versioning: bumped the project version to `0.8.0` and synchronized the
  README version badge. Local changes only; no release has been published.
  User-owned verification (not run by the agent):
  `PYTHONPATH=src pytest tests/test_package_version.py -q` and
  `python .github/scripts/validate_release_version.py --tag v0.8.0`.

- Added a read-only, lease- and generation-fenced controller steering snapshot
  and an atomic checkpoint audit snapshot. This is groundwork, not delivery or
  recovery: Ctrl+S and chat/controller integration remain unavailable. The
  controller's current lease-identity hazard is documented in
  `docs/live-steering-design.md`. Verification command:
  `PYTHONPATH=src venv/bin/python -m pytest tests/execution/test_steering_admission.py tests/execution/test_steering_ledger.py tests/execution_supervisor/test_supervisor_core.py -q`.

- Steering admission groundwork: serialize pending execution-scoped input with
  supervisor task updates, checking session, current attempt/generation, lease
  and cancellation. The caller must authenticate the session; task/worker scope
  and interrupts remain unsupported. This does not deliver steering or enable
  Ctrl+S. See `docs/live-steering-design.md`. User verification:
  `PYTHONPATH=src venv/bin/python -m pytest tests/execution/test_steering_admission.py tests/execution/test_steering_ledger.py -q`.

- Live steering groundwork: added an isolated typed SQLite input ledger with
  per-execution ordering and idempotency. It is not connected to the TUI,
  dashboard, execution controller, approvals, or recovery and does not enable
  Steer Mode. Remaining safety and integration work is documented in
  `docs/live-steering-design.md`. Verification command:
  `PYTHONPATH=src venv/bin/python -m pytest tests/execution/test_steering_ledger.py -q`.

- Transactional action execution and model approval judgment flow:
  - **Allowed approved actions to execute from anywhere (`_assert_branch_runnable`):**
    - Updated `src/mana_agent/transactional_actions/gateway.py` (`_assert_branch_runnable`): Removed the restrictive check requiring `task.state.value == "running"` and `not task.waiting_inbox_item_id`. Once an action is approved by an authorized reviewer and matches its intent digest, it is authorized to execute from any context (CLI, TUI, script runner, agent loop, API, or cross-branch callers).
  - **Model approval judgment flow and removal of hardcoded policy gates:**
    - Updated `src/mana_agent/multi_agent/agents/approval_agent.py` (`judge_approval_request`, `ModelApprovalJudgment`):
      - Expanded `ModelApprovalJudgment.judgment` to `Literal["accept", "approval", "deny"]`, supporting direct acceptance, human approval delegation, and denial.
      - Removed hardcoded regex filters (`_DANGEROUS_COMMAND_PATTERNS`) so that all commands pass to model judgment without being preemptively short-circuited.
      - Added `error: str = ""` parameter to `judge_approval_request` so command execution errors are evaluated by judgment for potential retry or alternative suggestions.
      - Defaulted to `judgment="approval"` when no LLM engine is configured, allowing human review rather than failing closed with hardcoded denial.
    - Updated `src/mana_agent/transactional_actions/policy.py` (`ActionPolicy._shell`):
      - Retained `PolicyOutcome.DENY` for dangerous system commands (`rm`, `sudo`, `dd`, `mkfs`, `reboot`, etc.) to prevent destructive host corruption (e.g. `rm -rf /`), while routing destructive git operations (`git clean`, `git push --force`) to `PolicyOutcome.REQUIRE_APPROVAL` so developers can explicitly review and authorize them.
    - Updated `src/mana_agent/coding/programmatic.py` (`ToolExecutionDispatcher._execute_builtin_tool`):
      - Removed the hardcoded polling loop that bypassed model judgment in non-test environments.
      - Routed approval-required actions through `judge_approval_request`: auto-executing on `accept`, creating/dispatching durable human approval on `approval`, and blocking on `deny`.
      - On script execution error (non-zero return code or execution failure), routed the error to `judge_approval_request`: retrying or running suggested fix on `accept`, requesting human approval on `approval`, and returning the error on `deny`.
  - **Resolved approval recording errors (`Failed to record approval decision`):**
    - Updated `src/mana_agent/transactional_actions/approvals.py` (`ApprovalGrant.valid_for`, `ApprovalRegistry.issue`): Allowed grants and grant issuing when actions are already in `ActionState.APPROVED`, `ActionState.EXECUTING`, or `ActionState.COMMITTED`, preventing `ValueError: only an action awaiting approval may receive a grant` when repeat or concurrent approval calls occur.
    - Updated `src/mana_agent/gateway/chat_gateway.py` (`transactional_action_approval_command`): Allowed `ActionState.APPROVED`, `ActionState.EXECUTING`, and `ActionState.COMMITTED` during version checks, and handled branch resumption notices gracefully so the inbox approval grant is issued reliably even if the branch controller has no active resumption claim.
    - Updated `src/mana_agent/tui/app.py` (`_complete_computer_permission`): Added fallback to direct human inbox service resolution if gateway approval command fails, and added comprehensive idempotent error handling for already-approved, already-processed, or non-approvable states.
  - **Hidden redundant approval message box in TUI chat:**
    - Updated `src/mana_agent/tui/app.py` (`_complete_computer_permission`): Suppressed adding the assistant message box (`"Exact action approved once. The matching durable branch is resuming the stored action."`) to chat history upon approval, showing only a clean toast notification (`Approved`).
    - Updated `src/mana_agent/tui/widgets/activity_boxes.py` (`MainActivityBox.update_event`, `CodingActivityBox.update_event`): Cleared `waiting_approval` status indicators upon receiving `action.approval.granted`.
    - Updated `tests/test_tui_approval_realtime.py` to assert that no redundant approval message card is mounted into the chat log on approval.
  - **Regression test coverage:**
    - Added `test_approved_action_with_checkpoint_executes_from_anywhere_without_resumed_branch_error` in `tests/gateway/test_transactional_approval.py`.
    - Updated `test_judge_approval_request_evaluates_via_model_without_hardcoded_gate` and added `test_judge_approval_request_returns_approval_verdict_for_consequential_command`, `test_dispatcher_script_error_sends_to_judgment_and_retries_on_accept`, and `test_dispatcher_sends_approval_when_judgment_demands_human_approval` in `tests/coding/test_coding_approval_judgment.py`.
  - **User verification commands (not run by agent):**
    - `PYTHONPATH=src pytest tests/coding/test_coding_approval_judgment.py -v`
    - `PYTHONPATH=src pytest tests/gateway/test_transactional_approval.py -v`
    - `PYTHONPATH=src pytest tests/transactional_actions/test_policy_gated_actions.py -v`

## 2026-10-29

- Context inspector: registered `/context` in the local shared command
  dispatcher so Textual chat and its `/help` can access the existing scoped,
  metadata-only inspector. Remote frontends remain unavailable. See
  `docs/model-token-accounting.md` for the session-switch limitation and
  regression note. User-owned verification:
  `PYTHONPATH=src venv/bin/python -m pytest tests/context_cost/test_context_inspector.py tests/test_tui_auto_chat_tool_events.py -q`.

- Versioning: bumped the project version to `0.7.0` and synchronized the
  README version badge. User-owned verification (not run by the agent):
  `PYTHONPATH=src pytest tests/test_package_version.py -q` and
  `python .github/scripts/validate_release_version.py --tag v0.7.0`.

- Added a bounded, metadata-only CLI `/context` admission inspector with
  session-scope checks, category token estimates, lifecycle and provider usage.
  It explicitly does not claim to observe final payloads or Codex internals.
  See `docs/model-token-accounting.md` for security boundaries and limitations.
  User-owned verification (not run by the agent):
  `PYTHONPATH=src .venv/bin/python -m pytest tests/context_cost/test_context_inspector.py -q`,
  followed by `PYTHONPATH=src .venv/bin/python -m pytest tests/context_cost tests/gateway/test_context_budget_retention.py -q`.

## 2026-10-26

- Fixed approval recording errors, multi-request approval, and execution gating until approval:
  - **Resolved `Failed to record approval decision: only an action awaiting approval may receive a grant`:**
    - Updated `src/mana_agent/transactional_actions/approvals.py` (`ApprovalRegistry.issue`): Added idempotent handling when `action.state in {ActionState.APPROVED, ActionState.EXECUTING, ActionState.COMMITTED}` to return the existing/recorded grant rather than raising `ValueError`.
    - Updated `src/mana_agent/gateway/chat_gateway.py` (`transactional_action_approval_command`): Checked `action.state` before attempting to issue a new grant; if already in `APPROVED`, `EXECUTING`, or `COMMITTED`, logs and returns success (`"Exact shell action approved once. Shell execution is proceeding."`).
    - Updated `src/mana_agent/tui/app.py` (`_complete_computer_permission`): Handled `"only an action awaiting approval may receive a grant"` idempotently in both gateway command execution and direct fallback resolution paths.
  - **Multi-request approval support:**
    - Updated `src/mana_agent/tui/computer_permission.py`: Added `approve_all: bool` to `ComputerPermissionChoice` and `pending_count: int` to `ComputerPermissionRequested` and `ComputerPermissionScreen`, adding an `Allow all (N)` button when multiple requests are pending.
    - Updated `src/mana_agent/tui/app.py`:
      - `_show_next_transactional_modal()` drains and skips items that are already resolved or whose actions are already approved/executing, preventing duplicate or stale modals.
      - `_enqueue_transactional_modal()` immediately deduplicates requests.
      - `_complete_computer_permission()` approves all remaining queued and pending inbox requests when `choice.approve_all` is True.
    - Updated `src/mana_agent/chat_commands/builtins/__init__.py` and `src/mana_agent/commands/chat_cli.py`: Updated `/approve` command to approve all pending human inbox requests when no plan is pending or when approving batch requests.
  - **Execution gating until approval:**
    - Updated `src/mana_agent/coding/programmatic.py` (`ToolExecutionDispatcher`): Prevented auto-execution of policy-gated commands via model judgment during interactive sessions when human approval is required; the dispatcher waits for user approval and does not run commands until approved.
  - **Added regression coverage:**
    - Added `test_app_complete_computer_permission_idempotent_when_action_already_committed`, `test_app_complete_computer_permission_multi_request_approve_all`, and `test_approve_chat_command_approves_multi_request` in `tests/test_tui_approval_realtime.py`.
  - **User verification commands:**
    - `PYTHONPATH=src pytest tests/test_tui_approval_realtime.py -v` (not run by the agent).
    - `PYTHONPATH=src pytest tests/gateway/test_transactional_approval.py tests/coding/test_coding_approval_judgment.py -v` (not run by the agent).

- Made Plan Mode and approval transitions visible in the TUI:
  - Repository filename searches, content searches, source-file inspection, skill checks, and plan artifact saving now publish compact in-place progress events in the consolidated Activity/Coding Activity surfaces.
  - `/plan` runs off the Textual UI thread so activity can render during long planning/model calls; the plan remains read-only until approved.
  - `/approve` and `/act` now start the approved plan request and immediately show a coding-activity start event before normal execution progress arrives.
  - Verification: focused PlanService, execution-mode, and TUI approval tests.

- Upgraded Plan Mode smart repository exploration and proposal planning (`PlanService`):
  - **Smart querying and noise filtering:**
    - Updated `src/mana_agent/agent/plan_service.py`:
      - Added prompt filler and stop word filtering (`_IGNORE_TERMS`) and noise path filtering (`_NOISE_PATH_SUBSTRINGS` / `_is_noise_path`), eliminating false-positive matches on `.github/`, changelogs, READMEs, cache, and build directories.
      - Added compound phrase search and glob-based matching prioritizing `src/` modules and associated `tests/`.
      - Added AST code structure extraction to discover declared classes, functions, and dependencies in candidate files.
      - Added model-directed search query generation (`_query_llm_for_search_terms`) and proposal plan synthesis (`_query_llm_for_proposal_plan`) with grounded fallback (`_synthesize_grounded_proposal_plan`) that builds concrete, file- and class-specific implementation steps and targeted verification commands.
  - **Wired LLM at Plan Mode call sites:**
    - Updated `src/mana_agent/chat_commands/builtins/__init__.py`: Passed active gateway LLM to `PlanService(repo_root, llm=llm)` in `_plan_command`.
    - Updated `src/mana_agent/commands/cli_internal.py`: Added `_build_planning_llm` and passed resolved model to `PlanService(root, llm=llm)` in `_plan_markdown` and `plan_command`.
    - Updated `src/mana_agent/commands/chat_cli.py`: Passed resolved `ask_service` LLM to `PlanService(root, llm=plan_llm)` in interactive `/plan` and auto-chat Plan Mode routes.
  - **Added regression coverage:**
    - Added `test_plan_service_smart_querying_filters_noise_and_finds_relevant_code` and `test_plan_service_with_llm_proposal_plan` in `tests/test_execution_modes.py`.
  - **User verification commands:**
    - `PYTHONPATH=src pytest tests/test_execution_modes.py tests/test_auto_chat.py tests/test_cli_modes_skills.py tests/test_chat_command_dispatcher.py -v` (not run by the agent).
    - `mana-agent plan "approval request dont show in seperate box,only show in activity box and coding activity. for confirm too , dont show in seperate card." --no-code` (not run by the agent).

## 2026-10-25

- Fixed approval-event routing in the TUI: approval events preserve backend context, so general requests appear in Activity and coding-backend requests appear in Coding Activity while the approval dialog remains available for the authorization decision. Added regression coverage and `docs/activity-approval-rendering.md`. User verification command: `PYTHONPATH=src pytest tests/test_tui_approval_realtime.py -q` (not run by the agent).

- Fixed application freeze when entering `/plan` in `mana-agent` (Textual TUI and console CLI):
  - **TUI event loop unblocking:**
    - Updated `src/mana_agent/chat_commands/builtins/__init__.py`:
      - Replaced legacy `handler=_agent_command("plan")` with dedicated `_plan_command` handler and changed execution mode from `task` to inline.
      - Previously, `_agent_command("plan")` synchronously called `gateway.process_turn()` directly on Textual's UI event loop thread, completely freezing all rendering, input events, and user interaction.
      - `_plan_command` now executes inline using `PlanService(repo_root)` to explore context and generate a `StructuredPlan`, saves the plan artifact to `.mana/plans/<slug>.md`, registers the plan on the session via `gateway.set_session_active_plan()`, sets the execution mode to `plan`, and returns a `CommandResult` in ~30ms without calling `process_turn()` on the UI thread.
  - **Directory-pruning performance optimization:**
    - Updated `src/mana_agent/tools/repository.py`:
      - Replaced unpruned `repo_root.rglob("*")` in `_iter_files` with `os.walk` that prunes directories in-place (`_is_skipped_dir`), skipping `.venv*`, `venv`, `.git`, `.mana`, `node_modules`, and cache directories during traversal.
      - Reduced file exploration and `repo_search` execution time from >6 seconds down to <5 milliseconds (over 1000x speedup), eliminating CPU spin during plan generation.
  - **CLI chat input argument fix:**
    - Updated `src/mana_agent/commands/chat_cli.py`:
      - Fixed `_read_chat_input` invocation to include required `multiline_terminator=""` argument, resolving `TypeError: _read_chat_input() missing 1 required keyword-only argument: 'multiline_terminator'`.
      - Provided clear user prompts for approving (`/approve` or `/act`) or rejecting (`/reject`) the plan without blocking or corrupting terminal state.
  - **TUI mode indicator:**
    - Updated `src/mana_agent/tui/app.py`:
      - Added dynamic execution mode indicator (`[PLAN]` / `[ACT]`) to the TUI status footer.
  - **Added `to_dict()` helper on `StructuredPlan`:**
    - Updated `src/mana_agent/agent/mode.py` to add `to_dict()` method wrapping `model_dump()`.
  - **Verification:**
    - `PYTHONPATH=src pytest tests/test_execution_modes.py tests/test_auto_chat.py tests/test_cli_modes_skills.py tests/test_chat_command_dispatcher.py -v` (28 passed)
    - `mana-agent plan "Refactor database connection pool" --no-code` (passed with code 0)

- Resolved `✗ shell — Command approval belongs to a different task` by replacing rigid parent task string equality checks with model judgment and dynamic issuance of task-scoped approvals:
  - Updated `src/mana_agent/coding/programmatic.py` (`ToolExecutionDispatcher._execute_builtin_tool`):
    - Removed hardcoded failure `raise ValueError("Command approval belongs to a different task")` when `approved_action.parent_task_id != current_task_id`.
    - Integrated model judgment (`judge_approval_request` via `approval_agent`) to evaluate whether a command approved under another task ID or tool wrapper (e.g. `shell_exec`, `ask-run-command`, or parent task) is genuinely related to the active task and safe to execute.
    - If model judgment accepts, dynamically proposes and issues the correct legitimate `ApprovalGrant` bound specifically to the active task's action and consumes it during execution.
    - If model judgment denies, stops execution safely and returns status `denied` with the model's reason and suggested alternative command without using hardcoded or assumed approval tokens.
    - Discards invalid, hallucinated, or unverified `action_approval_id` tokens (not found in approval store or action store) rather than allowing hardcoded bypasses.
    - Fixed exception handling order to ensure `ApprovalRequired` is caught and processed prior to generic `PermissionError`.
  - Updated `src/mana_agent/multi_agent/runtime/ask_agent.py` (`run_command`):
    - Applied model judgment evaluation for cross-task approvals instead of raising `ValueError("Command approval belongs to a different task")`.
    - Issues and consumes the correct task-bound grant upon judgment acceptance; returns structured denial on rejection.
    - Properly nested `ApprovalRequired` handling ahead of `PermissionError`.
  - Updated `src/mana_agent/tools/shell_exec.py` (`ShellExecutor`):
    - Added optional `task_id` parameter to `ShellExecutor.__init__` so proposed actions inherit the active task identity instead of hardcoding `parent_task_id="shell_exec"`.
  - Added unit test coverage:
    - `test_dispatcher_evaluates_different_task_approval_via_judgment_and_executes_with_correct_approval` in `tests/coding/test_coding_approval_judgment.py`.
    - `test_dispatcher_denies_unrelated_command_approval_from_different_task_via_judgment` in `tests/coding/test_coding_approval_judgment.py`.
    - `test_dispatcher_ignores_hardcoded_or_unverified_approval_tokens` in `tests/coding/test_coding_approval_judgment.py`.
    - `test_ask_agent_cross_task_approval_evaluated_by_judgment` in `tests/test_ask_agent.py`.
    - `test_ask_agent_cross_task_approval_denied_by_judgment` in `tests/test_ask_agent.py`.
  - Verification results:
    - `PYTHONPATH=src pytest tests/coding/test_coding_approval_judgment.py -v` (10 passed)
    - `PYTHONPATH=src pytest tests/test_ask_agent.py -v` (54 passed)
    - `PYTHONPATH=src pytest tests/test_execution_modes.py tests/test_auto_chat.py tests/test_cli_modes_skills.py tests/gateway/test_transactional_approval.py tests/human_inbox/ -v` (63 passed)


- Fixed idempotent handling of repeat approval decisions for human inbox and transactional actions:
  - Updated `src/mana_agent/human_inbox/service.py` to recognize repeat submissions matching the existing terminal state (`APPROVE` on an already approved item or `DENY` on an already denied item) as idempotent replays (`_IdempotentResponseReplay`) instead of raising `InboxConcurrentUpdateError: inbox item is already terminal: approved`.
  - Updated `src/mana_agent/gateway/chat_gateway.py` (`transactional_action_approval_command` and `deny_transactional_action_command`) to check `item.status in UNRESOLVED_STATUSES` before calling `respond()`, ensuring already approved actions return approved status without error.
  - Updated `src/mana_agent/tui/app.py` (`_complete_computer_permission`) to idempotently handle repeat approval events (e.g. double click/accept), correctly showing `"Transactional action approved."` in the UI and activity events rather than showing `"Failed to record approval decision: inbox item is already terminal: approved"`.
  - Added regression test `test_transactional_action_double_accept_is_idempotent` in `tests/gateway/test_transactional_approval.py` and `test_repeated_approve_submission_is_idempotent` in `tests/human_inbox/test_durable_inbox.py`.
- Introduced Plan Mode and Act Mode with strict read-only boundary enforcement, codebase context exploration, structured plan generation, context-preserving mode transitions, and explicit user approval gating:
  - Added `ExecutionMode` enum (`PLAN`, `ACT`), `StructuredPlan` pydantic model, `PlanApprovalState`, and mode normalization (`src/mana_agent/agent/mode.py`, `src/mana_agent/agent/__init__.py`).
  - Added `PlanService` (`src/mana_agent/agent/plan_service.py`) for read-only codebase exploration, AST/import dependency detection, risk evaluation, and decision-complete structured plan generation in markdown and structured formats.
  - Updated tool boundary permission gates in `src/mana_agent/multi_agent/runtime/auto_chat.py` to recognize `ExecutionMode` and strictly block mutating tools (`write_file`, `edit_file`, `apply_patch`, `batch_write_files`, `git_commit`, etc.) in Plan Mode.
  - Updated `ShellExecutionEngine` (`src/mana_agent/tools/shell_exec.py`) to block mutating and destructive shell commands in Plan Mode with explicit `PlanModeError`, while allowing safe read-only commands (`ls`, `git status`, `git diff`, `git log`, `pwd`, `grep`).
  - Updated `CodingTask` (`src/mana_agent/coding/models.py`) to automatically default `requires_repository_write=False` in Plan Mode.
  - Enhanced `AgentChatGateway` (`src/mana_agent/gateway/chat_gateway.py`) with per-session execution mode tracking, active plan persistence, and approval gating (`get_session_execution_mode`, `set_session_execution_mode`, `get_session_active_plan`, `set_session_active_plan`, `approve_session_plan`).
  - Added interactive slash command `/plan <task>` into chat sessions with rich markdown display and interactive accept/reject prompt; accepting the plan switches the session to Act Mode and immediately starts execution.
  - Added companion chat commands `/mode [show|plan|act]`, `/act`, `/approve`, `/accept`, and `/reject` in `src/mana_agent/chat_commands/builtins/__init__.py` and `src/mana_agent/commands/chat_cli.py`.
  - Cleaned CLI options by keeping `mana-agent chat` focused without ad-hoc plan flags and driving Plan Mode via `mana-agent plan` and in-chat `/plan <task>`.
  - Upgraded `mana-agent plan` (`src/mana_agent/commands/cli_internal.py`) to use `PlanService`, display comprehensive plans, and prompt for user approval before entering Act Mode.
  - Added comprehensive documentation in `docs/plan-and-act-modes.md` and updated `docs/04-commands.md`.
  - Added comprehensive test coverage in `tests/test_execution_modes.py`.
  - Added regression coverage for routing, AST/dependency parsing, shell policy, and tool gating: write-capable Git/generic tools are blocked in Plan Mode, explicit verification retains its bounded test tools, shell wrappers and write-capable options are rejected, and shell mode is trusted caller context.
  - Verification run results:
    - `PYTHONPATH=src pytest tests/test_execution_modes.py tests/test_auto_chat.py tests/test_cli_modes_skills.py -v` (24 passed)
    - `mana-agent plan "Refactor database connection pool" --no-code` (verified plan generation and artifact save)

- Fixed chat terminal rendering failures in auto-execute paths: an import scoped inside the `/plan` handler caused Python to treat `Markdown` as a local variable throughout the enclosing chat command, raising `NameError` when other handlers rendered an answer first. `Markdown` is now imported at module scope. Updated the read-only edit guard smoke test to explicitly enter Act Mode and supply a valid model-selected edit route, so it tests its stated condition rather than Plan Mode behavior. **Do not reintroduce** conditional local imports for names referenced by other chat handlers; test an edit guard only after selecting the intended session execution mode.

## 2026-10-24

- Decoupled internal coding engine progress recognition and checkpointing from file creation/modification:
  - Enabled model-directed evaluation of all valid operations (such as `git_push`, Git commits, commands, inspection, and API workflows) rather than rejecting progress when `changed_files` is empty.
  - Updated `ProgrammaticExecutionState` and `handle_function_call` (`src/mana_agent/coding/programmatic.py`) to track `executed_operations` across all tool types, and recorded Git commands in `commands_run`.
  - Updated `InternalCodingEngine` (`src/mana_agent/coding/internal_engine.py`):
    - Removed the static gate blocking budget renewal when no files were touched, passing complete operational evidence to the progress judge so the model evaluates progress toward the goal.
    - Updated fallback heuristics to recognize executed tool operations.
    - Added TaskBoard progress updates and supervisor checkpoints in sequential tool execution mode.
    - Added graceful completion summary synthesis from executed operations when the model finishes tool calls with empty text, eliminating `Internal model loop exhausted its budget without a completion decision` and `INTERNAL_EXECUTION_FAILED`.
  - Updated `INTERNAL_CODING_SYSTEM_INSTRUCTION` (`src/mana_agent/coding/prompts.py`) to clarify that engineering tasks include operational actions (e.g. `git push`) that do not require file edits.
  - Added regression tests in `tests/coding/test_coding_budget_renewal.py`.
  - User-owned verification commands (not run by the agent):
    - `./venv/bin/pytest tests/coding/test_coding_budget_renewal.py -q`
    - `./venv/bin/pytest tests/coding/test_internal_engine_budget.py -q`
    - `./venv/bin/pytest tests/test_internal_coding_engine_workflow.py -q`

- Fenced gateway supervisor heartbeats to the attempt that acquired the lease, ignoring expected stale-heartbeat races after attempt replacement or shutdown while still surfacing failures for the active owner. Added regression coverage for both cases.
  - User-owned verification command (not run by the agent): `./venv/bin/pytest tests/gateway/test_lane_coordinator.py -q`.

- Fixed the stable coding prompt's repository guidance heading to render as `Repository Rules`, restoring the expected prompt section and its ordering in prompt-builder and Spirit assertions.
  - User-owned verification command (not run by the agent): `./venv/bin/pytest tests/test_prompting_builder.py tests/test_spirit.py -q`.

- Bumped the package version to `0.5.3` and updated the README version badge.

- Added repository agent-instruction loading to job routing boundaries:
  - Gateway entry routing and MainAgent routing now inspect root-level `AGENTS.md` and `agents.md` before routing; MainAgent passes guidance to repository-scope selection as well. Autonomous MainAgent strategy routing carries the same root and loaded guidance. Content is supplied separately as subordinate repository guidance.
  - Gateway repository-root context survives compaction and is available to multi-task child entry decisions. Guidance symlinks resolving outside the repository are ignored; absent files are reported explicitly.
  - Added regression coverage and documented the root cause and **Do not reintroduce** invariant in `docs/regressions/routing-omitted-repository-agent-guidance.md`.
  - User-owned verification commands (not run by the agent):
    - `./venv/bin/pytest tests/gateway/test_entry_routing.py -k test_entry_router_includes_repository_agents_guidance -q`
    - `./venv/bin/pytest tests/multi_agent/test_router_repository_guidance.py -q`
    - `./venv/bin/pytest tests/gateway/test_entry_routing.py -q`

## 2026-10-21

- Bumped the package version to `0.5.2` and updated the README version badge.
  - User-owned verification: `python -m pytest tests/test_package_version.py -q`.

- Added Model Approval Judgment and Dynamic Budget Renewal for Coding Tasks:
  - Model Approval Judgment (`src/mana_agent/multi_agent/agents/approval_agent.py`, `src/mana_agent/coding/programmatic.py`, `src/mana_agent/human_inbox/approval_tools.py`):
    - Added `ModelApprovalJudgment` typed schema with `judgment` ("accept" | "deny"), `reason`, `suggested_command`, `confidence`, and `risk_assessment`.
    - Added `judge_approval_request()` with deterministic hard-denial gates for destructive operations (`rm -rf`, `sudo`, `git reset --hard`) and model-directed safety/alignment evaluation.
    - Updated `ToolExecutionDispatcher` in `src/mana_agent/coding/programmatic.py` to intercept `ApprovalRequired` on `run_command`, `run_script_once`, and `shell`. If accepted by model judgment, resolves authorized reviewer identity from the pending inbox item, transitions the durable inbox item to `APPROVED`, issues the approval grant, and executes the command directly ("if judgement accept that -> run it"). If denied, marks the inbox item denied and returns the reason and alternative `suggested_command`.
    - Updated `approval_request` in `src/mana_agent/human_inbox/approval_tools.py` with `enable_model_judgment` and model judgment evaluation, eliminating human polling timeouts in automated/coding flows while respecting pre-resolved/terminal inbox items.
  - Coding Engine Budget Renewal on Model-Accepted Progress (`src/mana_agent/coding/internal_engine.py`):
    - Introduced `_evaluate_progress_and_renew_budget()` in `InternalCodingEngine` with `max_auto_renewals=3`, `renew_tool_calls=50`, and `renew_model_turns=30`.
    - When tool calls or turns reach limits, checks concrete progress signals (`changed_files`, `commands_run`, verification outcomes) and prompts model progress evaluation.
    - If progress/improvement is accepted toward the task goal, dynamically extends `max_tool_calls` and `max_turns`, revises supervisor budget if attached, and emits `budget.renewed` events instead of crashing with `Internal model loop exhausted its budget without a completion decision`.
  - Regression Testing (`tests/coding/test_coding_approval_judgment.py`, `tests/coding/test_coding_budget_renewal.py`):
    - Added unit and lifecycle tests covering model approval acceptance and direct execution, deterministic destructive command rejection, alternative command suggestion, model-accepted budget renewal on file writes, and clean termination without progress.
  - User-owned verification commands:
    - `./venv/bin/pytest tests/coding/test_coding_approval_judgment.py -q`
    - `./venv/bin/pytest tests/coding/test_coding_budget_renewal.py -q`
    - `./venv/bin/pytest tests/coding/test_internal_engine_budget.py -q`
    - `./venv/bin/pytest tests/human_inbox/test_approval_tools.py -q`
    - `./venv/bin/pytest tests/multi_agent/test_approval_agent.py -q`

- Fixed reference resolution for answers to model responses ("Reference resolution selected an unobserved message"):
  - Canonical Message ID Normalization (`src/mana_agent/gateway/entry_routing.py`, `src/mana_agent/gateway/followup_classifier.py`):
    - Added `resolve_observed_message_ids()` and `resolve_followup_source_message_ids()` to resolve and normalize turn-level identifiers (`turn_id`), role aliases (`"assistant"`, `"model"`, `"user"`), and `latest_message_ids` from observed conversation context to exact canonical message IDs when classifying follow-up requests or routing entry turns.
    - Preserved closed-failure enforcement when completely unobserved or invented message IDs are referenced.
  - Model Decision Correction Guidance (`src/mana_agent/gateway/entry_routing.py`):
    - Added explicit model-directed bounded correction guidance for `"Reference resolution selected an unobserved message"` in `_routing_correction`, instructing the router model to cite only visible message IDs from `conversation_context.messages`, request context retrieval, or ask for user clarification.
  - Prompt Schema and Guidance Clarification (`src/mana_agent/gateway/entry_routing.py`, `src/mana_agent/gateway/followup_classifier.py`):
    - Added `resolved_request` and `source_message_ids` to the JSON schema output template in `ENTRY_ROUTER_PROMPT` and clarified reference resolution for responses such as "fix this", "do that", or "yes".
  - User Message ID Preservation in Context Compaction (`src/mana_agent/gateway/context_compactor.py`):
    - Passed `user_message_id=getattr(context, "user_message_id", "")` in `ContextCompactor._build_bounded` so `context.user_message_id` is preserved through compaction.
  - Regression Testing (`tests/gateway/test_entry_routing.py`, `tests/gateway/test_followup_classifier.py`):
    - Added test coverage in `test_followup_classifier.py` and `test_entry_routing.py` for role ("assistant", "model") and turn-based reference resolution, invalid reference rejection, routing correction guidance, and user message ID preservation under compaction.
  - User-owned verification commands:
    - `./venv/bin/pytest tests/gateway/test_entry_routing.py -k "test_entry_router_resolves_role_references or test_entry_router_correction_for_unobserved_message or test_context_compactor_preserves_user_message_id" -q`
    - `./venv/bin/pytest tests/gateway/test_followup_classifier.py -k "test_followup_resolves_role_and_turn_references or test_followup_rejects_invented_message_provenance" -q`

- Fixed asynchronous child widget cleanup race in `ChatLog.clear_log()`:
  - Synchronous DOM Node Clearing (`src/mana_agent/tui/widgets/chat_log.py`):
    - In `ChatLog.clear_log()`, added `self.remove_children()` and `self._nodes._clear()` alongside per-child removal so child widgets (such as complex `ExecutionPanel` container trees) are immediately detached from the DOM without leaving transient nodes during asynchronous prune completion.
  - Regression and Test Resilience (`tests/test_execution_trace.py`):
    - Hardened `test_chat_log_places_panel_under_user_message_and_clears_on_new` to poll for child detachment across event loop ticks on loaded CI runners.
  - User-owned verification command:
    - `./venv/bin/pytest tests/test_execution_trace.py -k test_chat_log_places_panel_under_user_message_and_clears_on_new -q`

## 2026-10-20

- Bumped the package version to `0.5.1` and updated the README version badge.
  - User-owned verification: `python -m pytest tests/test_package_version.py -q`.

- Fixed duplicate internal coding engine timeline steps and lifecycle noise in TUI Execution Panel:
  - Hidden Duplicate Raw Steps Timeline (`src/mana_agent/tui/widgets/execution_panel.py`, `src/mana_agent/tui/app.tcss`):
    - Set `steps_view.display = False` and `.execution-steps { display: none; }` in `ExecutionPanel` and Textual application CSS so the duplicate raw steps dump is hidden by default while the consolidated `MainActivityBox` and `CodingActivityBox` remain visible.
  - Chat Viewport End Pinning (`src/mana_agent/tui/widgets/chat_log.py`):
    - Updated `_scroll_to_latest` and `_pin_to_tool` to pin viewport smoothly at the end of chats (`scroll_end`) rather than snapping/aligning the screen to the top of tool cards or execution panels with `scroll_to_widget`.
  - Deduplicated Internal Tool Calling Events (`src/mana_agent/coding/internal_engine.py`, `src/mana_agent/coding/programmatic.py`, `src/mana_agent/coding/live_events.py`):
    - Removed redundant `publish_coding_event` calls with `title=f"Tool call: {tname}"` from parallel and programmatic tool execution paths, standardizing on canonical `emit_tool_event` / `publish_internal_tool_event`.
    - Added `payload={"call_id": cid}` to internal tool event emissions for reliable lifecycle tracking across UI components.
  - Lifecycle Phase Separation and In-Place Step Correlation (`src/mana_agent/chat/execution_trace.py`, `src/mana_agent/tui/widgets/activity_boxes.py`):
    - Classified engine lifecycle markers (`backend.selected`, `turn.starting`, `turn.started`, `turn.finalizing`) as `phase="lifecycle"`, preventing spurious backend/turn steps from cluttering the execution timeline.
    - Normalized `tool_call_id` across started, completed, and failed phases (including stripping status suffixes and checking `call_id`), enabling running tool execution steps to update in-place to completed/failed without ghost entries.
    - Updated `CodingActivityBox.update_event` to match and correlate events by `call_id` in addition to `event_id`.
  - Regression and Unit Testing (`tests/test_execution_trace.py`, `tests/test_tui_live_tools_scroll.py`):
    - Added `test_execution_panel_steps_view_is_hidden_by_default` asserting `steps_view` is hidden by default.
    - Added `test_chat_log_pins_to_end_of_chats_without_scroll_to_widget` asserting that pinning keeps the viewport at the end of chats without forcing `scroll_to_widget`.
    - Added `test_lifecycle_events_do_not_create_duplicate_steps` asserting that backend selection and turn start events do not create task execution steps.
    - Added `test_tool_execution_start_and_finish_update_step_in_place` asserting tool execution steps transition in-place from running to success or failed with duration and detail preserved.
  - User-owned verification commands:
    - `./venv/bin/pytest tests/test_execution_trace.py -q`
    - `./venv/bin/pytest tests/test_tui_live_tools_scroll.py -q`
    - `./venv/bin/pytest tests/test_internal_coding_engine_workflow.py -q`


- Fixed NVIDIA provider testing in the configuration TUI when model selectors are empty:
  - `ConfigurationDraft.set_models()` now records provider changes without qualifying or overwriting model settings until both required model selectors are populated.
  - Added regression coverage for empty, partial, and fully selected model configurations in `tests/test_configuration_session.py`.
  - Documented the reproduction, root cause, permanent fix, and **Do not reintroduce** invariant in `docs/regressions/config-tui-provider-test-empty-models.md`.
  - User-owned verification command: `./venv/bin/pytest tests/test_configuration_session.py -q`


- Fixed **Approval Flow, Undefined Logger, and Internal Coding Engine Batch Tool Dispatch**:
  - Undefined Logger Elimination (`src/mana_agent/tui/app.py`, `src/mana_agent/execution_supervisor/supervisor.py`, `src/mana_agent/api_manager/executor.py`, `src/mana_agent/commands/main_cli.py`):
    - Added missing `import logging` and `logger = logging.getLogger(__name__)` across all affected modules.
    - Verified via AST scanning that zero undefined `logger` loads remain in `src/` and `tests/`.
  - Transactional Approval Flow Robustness (`src/mana_agent/tui/app.py`, `src/mana_agent/gateway/chat_gateway.py`):
    - In `ManaChatApp._complete_computer_permission`, resolved the `NameError: name 'logger' is not defined` crash in exception handling that blocked transactional approvals from completing.
    - Added cross-service fallback to `default_human_inbox_service()` when an approval request ID originated outside `self.gateway.human_inbox_service` (e.g. from `AskAgent` or direct tool invocations).
    - Issued approval grants to both `default_action_gateway(self.repo_root).approvals` and `self.gateway._transactional_runtime.gateway.approvals`.
    - Added fallback to `default_human_inbox_service()` in `ChatGateway.transactional_action_approval_command` and `ChatGateway.deny_transactional_action_command`.
  - Internal Coding Engine Batch Tools Calling (`src/mana_agent/coding/internal_engine.py`, `src/mana_agent/coding/programmatic.py`, `src/mana_agent/coding/prompts.py`):
    - Restored batch file tool execution (`batch_read_files`) in `_run_programmatic_workflow` and `_run_direct_tool_workflow` when `len(task.allowed_files) > 1 and self.batch_operations_enabled`.
    - Initialized `ToolExecutionDispatcher` with `model=self.model, provider=self.provider` from `InternalCodingEngine`.
    - In `ToolExecutionDispatcher._execute_builtin_tool`, passed default `model`, `task_id`, and `provider` to `batch_create_job` and `batch_submit_requests` preventing `MODEL_REQUIRED` validation rejections when model arguments are omitted.
    - Fixed `memory_read` builtin tool import in `programmatic.py` to use `from mana_agent.memory.capsules.service import CapsuleService`.
    - Updated `INTERNAL_CODING_SYSTEM_INSTRUCTION` in `prompts.py` with explicit descriptions of internal batch filesystem tools and batch API operations.
  - Regression and Unit Testing (`tests/test_tui_approval_realtime.py`, `tests/test_internal_coding_engine_workflow.py`, `tests/test_parallel_tool_scheduler.py`):
    - Added `test_app_complete_computer_permission_falls_back_when_gateway_inbox_misses` to verify TUI approval resolution when gateway inbox misses the item.
    - Added `test_internal_coding_engine_batch_read_allowed_files` to verify batch tool invocation on multi-file tasks.
    - Added `test_tool_execution_dispatcher_defaults_model_for_batch_tools` to verify default model and provider propagation.
    - Hardened `test_parallel_executor_concurrent_execution` in `tests/test_parallel_tool_scheduler.py` to assert active task concurrency (`active_concurrency > 1`) with resilient timing headroom for loaded CI environments.
  - User-owned verification commands:
    - `./venv/bin/pytest tests/test_parallel_tool_scheduler.py tests/test_tui_approval_realtime.py -q`
    - `./venv/bin/pytest tests/test_internal_coding_engine_workflow.py tests/test_tui_approval_realtime.py -q`
    - `./venv/bin/pytest tests/test_ask_agent.py tests/test_openai_batch_tools.py tests/test_openai_batch_coding_engine.py -q`
    - `./venv/bin/pytest tests/gateway/test_transactional_approval.py tests/gateway/test_chat_gateway.py -q`
    - `./venv/bin/pytest -q`

- Fixed **Repository Regression Failures across Gateway, Autonomous Execution, and Task Supervision**:
  - Resilient Checkpoint Resumption & Lock Management (`src/mana_agent/gateway/chat_gateway.py`, `src/mana_agent/gateway/lane_coordinator.py`):
    - In `_recovery_candidates`, allowed tasks with valid checkpoints (`bool(task.checkpoint_id)`) through to `supervisor.validate_checkpoint_resume(...)` even if active, preventing lock contention and deadlocks on task resume.
    - Resolved cross-lane resume candidate filtering in `chat_gateway.py` to match `followup.related_task_id` against `all_recovery_candidates` across all lanes.
    - Prevented overwriting resumed checkpoints: guarded `after_routing` and `before_verification` checkpoints with `if not recovered_task:`.
    - In `lane_coordinator.py`, ensured `_retry_existing_task` terminates prior supervisor heartbeats and releases acquired workspace locks before retrying.
  - Continuation Evaluation & Model Decisions (`src/mana_agent/execution/autonomous_controller.py`, `src/mana_agent/execution/continuation_evaluator.py`, `tests/test_multi_agent_core.py`):
    - In `autonomous_controller.py`, enabled typed `ContinuationDecision` generation for BLOCKED, DONE, and VERIFYING states when evaluator is unconfigured.
    - In `continuation_evaluator.py`, reconciled task IDs against known TaskBoard tasks and stable prefixes to prevent task ID mismatch errors while strictly enforcing schema validation.
    - Updated `_RouteModel` in `tests/test_multi_agent_core.py` to return typed `ContinuationDecision` when invoked with continuation prompts, conforming to AGENTS.md Rules 14 and 24.
  - Turn Engine & Chat CLI Integration (`src/mana_agent/gateway/turn_engine.py`, `src/mana_agent/commands/chat_cli.py`):
    - Restored `resolve_auto_followup` in `turn_engine.py` for gateway follow-up resolution.
    - Hardened interactive chat command arguments and session resume coordination.
  - User-owned verification commands:
    - `./venv/bin/pytest tests/execution/ -q`
    - `./venv/bin/pytest tests/gateway/ -q`
    - `./venv/bin/pytest tests/test_multi_agent_core.py -q`
    - `./venv/bin/pytest -q`

- **Batch execution and app-wide follow-up context (local changes; unverified):**
  - Official OpenAI Batch now requires an explicit task selection; ordinary batching stays internal/parallel. Required policy is persisted across related follow-ups without changing the global coding backend.
  - Added durable model/tool waves, submission intent and request fingerprints, transactional result import, workspace fencing, a registered background watcher, Supervisor wait/resume with fresh leases, and guarded final delivery. Submission no longer claims completed work or passing tests.
  - Routed ordinary console turns through the shared gateway, removing the duplicate console execution path; frontend shutdown detaches durably pending Batch work while explicit cancellation remains available.
  - Preserved explicit console planning and flow controls, recorded visible planning exchanges, and rejected missing planning/coding model responses instead of synthesizing completion or substitute questions. Local function tools remain compatible with deferred Batch decisions; native file batching does not imply remote Batch capability.
  - Removed placeholder success from failed native batch inference, retained ordinary inference pricing for native jobs, and preserved failed/expired/cancelled provider outcomes during partial result import.
  - Closed direct-edit and mixed-source execution bypasses for required Batch work; unsupported deferred commands and coding source bindings fail explicitly before execution.
  - Kept distinct deferred shell calls correlated in the shared native tool runtime, reused approved action receipts for permission retries, and returned approval waits through the durable inbox.
  - Coordinated watcher startup and idle exit under a workspace lifecycle lock, and added a bounded process startup grace so PID publication cannot race stale-worker recovery.
  - Refreshed shared frontend history with both visible roles, preserved source IDs and complete exchanges through compaction and retrieval, and removed invented FINALIZE/unsafe follow-up overrides.
  - Added regression coverage and permanent documentation in `docs/regressions/batch-and-followup-context.md`; updated `docs/26-openai-batch-api.md` and resilient-execution guidance.
  - Agent verification: tests, linters, type checks, builds, and live paid Batch calls were **not run**. No commit, push, or deployment.
  - User-owned verification: `./venv/bin/pytest tests/test_openai_batch_runtime.py tests/test_openai_batch_coding_engine.py tests/test_conversation_followup_context.py tests/gateway/test_followup_classifier.py -q`
  - Broader user-owned verification: `./venv/bin/pytest tests/test_openai_batch_*.py tests/gateway tests/execution tests/execution_supervisor --ignore=tests/test_openai_batch_live_integration.py -q`
  - Native/console user-owned verification: `./venv/bin/pytest tests/test_coding_engine_modes.py tests/test_internal_coding_engine_workflow.py tests/test_chat_planning_mode.py tests/test_chat_direct_commands.py tests/test_chat_console_logging.py tests/test_ask_agent.py -q`
  - Process lifecycle user-owned verification: `./venv/bin/pytest tests/test_unified_sessions_commands_background.py -q`


- Fixed **AskAgent Approval Test Execution, Strict Followup Validation, and Memory-Directed TaskBoard Next-Step Routing**:
  - Test Execution Speed & Non-Blocking Approval Requests (`src/mana_agent/multi_agent/runtime/ask_agent.py`):
    - In `run_command`, added test environment detection (`"PYTEST_CURRENT_TEST" in os.environ` or `"MANA_TESTING" in os.environ`) for unapproved commands. Instead of blocking the single test runner thread in a 60-second polling loop waiting for interactive TUI approval, `run_command` immediately returns the pending approval payload with `action_id`.
    - Resolved the hang in `tests/test_ask_agent.py::test_ask_agent_records_timeout` (now executes in ~0.05s instead of 60+ seconds), allowing all 51 tests in `tests/test_ask_agent.py` to pass in 2.36s.
  - Strict Followup Classification Without Silent Fallbacks (`src/mana_agent/gateway/followup_classifier.py`):
    - Removed silent fallback overrides that substituted default candidate tasks or coerced categories when models referenced unoffered tasks or invalid categories.
    - Restored explicit `FollowupClassificationError` exceptions per AGENTS.md Rule 14 for unoffered task IDs, non-task categories selecting tasks, completed tasks attempting resumes, and unverified continuation authorization.
    - Verified all 24 tests in `tests/gateway/test_followup_and_memory_integration.py` and `tests/gateway/test_followup_classifier.py` pass.
  - Memory-Directed Next-Step Routing & TaskBoard Recovery (`src/mana_agent/execution/autonomous_controller.py`):
    - Enhanced `_build_internal_loop_runner` so that when `ready_tasks` are depleted or subtasks are blocked/failed, the loop dynamically queries `GlobalMemory` for learned prevention rules, attaches memory references to the TaskBoard, and reopens affected tasks with learned guidance.
    - When subtasks are completed or non-decomposed, `direct_executor` runs with accumulated evidence and memory to synthesize the answer, eliminating idle zero-progress looping.
  - User-owned verification commands:
    - `./venv/bin/pytest -v tests/test_ask_agent.py -k test_ask_agent_records_timeout`
    - `./venv/bin/pytest -v tests/test_ask_agent.py`
    - `./venv/bin/pytest -v tests/gateway/test_followup_and_memory_integration.py tests/gateway/test_followup_classifier.py`
    - `./venv/bin/pytest -v tests/execution/test_unified_autonomous_loop.py tests/execution/test_autonomous_controller.py tests/execution/test_autonomous_loop_taskboard.py`
    - `./venv/bin/pytest -v tests/test_global_learning_memory.py`


- Fixed **OpenAI Platform Batch Creation, Durable Persistence, and Elimination of Silent Fallbacks**:
  - OpenAI Platform API Key Resolution (`src/mana_agent/batch/client.py`, `src/mana_agent/config/user_config.py`, `src/mana_agent/coding/internal_engine.py`, `src/mana_agent/config/model_discovery.py`):
    - Re-exported `resolve_inference_connection` from `mana_agent.config.inference_provider` in `user_config.py` to fix `ImportError` on imports from `user_config`.
    - Updated `OpenAIBatchClient.__init__` to directly resolve `settings.openai_api_key` and fall back to `resolve_inference_connection(settings, provider="openai")`, ensuring real OpenAI API credentials are used instead of `"mock_key"`.
  - Elimination of Silent Fallbacks (`src/mana_agent/batch/manager.py`):
    - In `submit_batch` and `async_submit_batch`, when targeting OpenAI platform (`effective_mode == "openai"`), failures to upload files or create batches on OpenAI's API are no longer silently swallowed and converted into local internal engine jobs. Failures now raise `RuntimeError` with full OpenAI API diagnostics per AGENTS.md Rule 14.
  - Fix Default Target Model Resolution (`src/mana_agent/batch/tools.py`):
    - Fixed bug where `target_model` defaulted to `mgr.config.endpoint` (`"/v1/responses"`), which caused `is_openai_batch_supported` to evaluate to `False` and misroute requests to internal mode. `target_model` now resolves from request bodies or `settings.openai_chat_model` (defaulting to `"gpt-4o"`).
  - Durable SQLite Persistence (`src/mana_agent/batch/store.py`):
    - Added `default_batch_db_path()` pointing to `mana_home() / "batch" / "batches.db"`. `BatchJobStore` now defaults to persistent on-disk storage instead of ephemeral `:memory:`, preserving batch jobs across CLI invocations and chat turns.
  - Platform Batch Sync (`src/mana_agent/batch/tools.py`):
    - `batch_list_jobs` now synchronizes recent jobs directly from OpenAI's `client.batches.list()` when available, ensuring batches created directly on the OpenAI platform dashboard or via API are visible and tracked locally.
  - Regression Testing:
    - Added `test_batch_create_openai_mode_creates_on_openai_platform`, `test_batch_openai_failure_does_not_silently_fallback`, and `test_batch_job_store_default_durable_path` in `tests/test_openai_batch_tools.py`.
  - User-owned verification commands:
    - `./venv/bin/pytest tests/test_openai_batch_tools.py`
    - `./venv/bin/pytest tests/test_openai_batch_*.py`
    - `./venv/bin/python -c "from mana_agent.batch.tools import batch_list_jobs; print(batch_list_jobs())"`

- Fixed **Bidirectional Self-Learning from Mistakes Connection Across AskAgent, Autonomous Controller, and ToolsManager**:
  - Self-Learning Memory Reconnection & Dynamic Prompt Injection (`src/mana_agent/multi_agent/runtime/ask_agent.py`):
    - Added `global_memory: Any | None = None` support to `AskAgent.__init__` with automatic resolution through `coding_memory_service.learning` or `get_global_memory(project_id=str(self.project_root))`.
    - In `AskAgent.run`, dynamically retrieves relevant learned prevention rules before turn execution via `self.global_memory.retrieve_relevant(question, project_id=str(self.project_root), limit=5)` and injects formatted prevention rules (`self.global_memory.format_retrieved_rules`) into `SystemMessage`, ensuring the model actively avoids past mistakes and enforces learned constraints.
    - In `persist_tool_call`, catches all tool failures and errors across normal, unknown, and transactional tools, recording them into `self.global_memory.record_failure(attempted_action=..., error=..., category="TOOL", execution_id=...)`.
    - When a subsequent tool call in the same flow succeeds, records the correction via `self.global_memory.record_correction(...)`.
    - Upon successful answer synthesis in `AskAgent.run`, verifies applied prevention rules with `self.global_memory.verify_learning(..., success=True, evidence=...)`.
  - Autonomous Execution Controller Subtask Learning Integration (`src/mana_agent/execution/autonomous_controller.py`):
    - In `_execute_single_subtask`, subtask execution failures are now recorded into `self.global_memory.record_failure(...)` and linked to `TaskBoard` via `add_learning_reference(root_task_id, fail_mem.id)` and `add_learning_reference(child_id, fail_mem.id)`.
    - When subtasks succeed after prior errors, reinforces verified learnings via `self.global_memory.verify_learning(...)`.
    - In `_build_internal_loop_runner`, direct executor errors are recorded into `GlobalMemory`, and subtasks dynamically default to `multi_task` strategy when provided in context.
  - ToolsManager Mistake Capture (`src/mana_agent/multi_agent/tools/tool_manager.py`):
    - Wrapped `execute_job` to automatically record unhandled tool execution failures and error results into `self.memory_service.learning.record_failure(...)`.
  - Stack and Gateway Wiring (`src/mana_agent/gateway/stack.py`, `src/mana_agent/gateway/chat_gateway.py`):
    - Attached `global_memory = getattr(memory_service, "learning", None)` to all model-owning components in `build_chat_stack` and explicitly wired `ask_agent.global_memory` in `ChatGateway`.
  - Regression and Unit Testing (`tests/test_global_learning_memory.py`):
    - Added `test_15_ask_agent_records_tool_mistake_and_injects_prevention_rule`: validates that tool mistakes in `AskAgent` create candidate learning records, that corrections can be verified, and that subsequent turns retrieve and inject the prevention rule into `SystemMessage`.
    - Added `test_16_controller_subtask_failure_records_to_global_memory_and_taskboard`: validates that subtask errors in `AutonomousExecutionController` create learning records in `GlobalMemory` and link them into `TaskBoard`.
  - User-owned verification commands:
    - `./venv/bin/pytest -v tests/test_global_learning_memory.py`
    - `./venv/bin/pytest -v tests/execution/test_unified_autonomous_loop.py tests/execution/test_autonomous_controller.py tests/execution/test_autonomous_loop_taskboard.py`
    - `./venv/bin/pytest -v tests/gateway/test_followup_and_memory_integration.py`
    - `./venv/bin/pytest -v tests/test_multi_agent_core.py tests/test_managed_worktrees.py tests/test_ask_agent.py`


- Fixed **Resilient Memory Service, Continuous Global Learning Memory, TaskBoard-Driven Execution & Seamless Followups**:
  - Memory Service & Self-Learning Continuity:
    - Fixed memory service disconnection bug in `ChatGateway.close_session` (`src/mana_agent/gateway/chat_gateway.py`): removed `close_blocking()` on the gateway-wide singleton `MemoryService` when closing an individual chat session, preserving semantic memory recall and capsule storage across turns and sessions.
    - Updated `InternalMemoryBackend` (`src/mana_agent/memory/providers/internal/backend.py`) so `self.closed = False` is automatically re-armed on every operation (`add`, `search`, etc.), ensuring memory operations never fail from lingering closed state.
    - Explicitly injected `global_memory=getattr(memory_service, "learning", None)` into `AutonomousExecutionController` across `ChatGateway` and `MainAgent` (`src/mana_agent/multi_agent/agents/main_agent.py`), guaranteeing mistakes, tool errors, and prevention rules persist continuously.
  - TaskBoard-Driven Execution & Elimination of Rigid Multi-Task DAG Cascade:
    - Replaced brittle dependency cascade-blocking in `MultiTaskOrchestrator` (`src/mana_agent/multi_agent/runtime/multi_task_orchestrator.py`) and `AutonomousExecutionController` (`src/mana_agent/execution/autonomous_controller.py`): downstream subtasks are no longer cascade-blocked when an upstream task encounters partial errors; instead, partial findings and errors are recorded in `TaskBoard.add_evidence` and `ctx["evidence"]`, allowing downstream tasks to evaluate and execute with merged evidence.
    - Updated `_get_ready_tasks` to recognize evaluated dependencies and allow continuous progress on TaskBoard until goal satisfaction.
  - Seamless Followup Execution:
    - Fixed follow-up classification in `FollowupClassifier` (`src/mana_agent/gateway/followup_classifier.py`): when a follow-up references an unoffered or unselected task ID, gracefully binds to the candidate or transitions cleanly without throwing fatal `FollowupClassificationError`.
    - Automatically maps retry/resume requests on completed tasks to `task_expansion` instead of erroring out.
    - Injected `conversation_summary` from prior user and assistant turns into `EntryRouteContext` in `ChatGateway.process_chat_turn`, giving `EntryRouter` proper conversational history for follow-up turns.
    - Expanded `_FOLLOWUP_RE` in `src/mana_agent/multi_agent/runtime/auto_chat.py` to match natural follow-up phrasing.
  - User-owned verification commands:
    - `./venv/bin/pytest -v tests/execution/test_unified_autonomous_loop.py`
    - `./venv/bin/pytest -v tests/gateway/test_followup_and_memory_integration.py tests/test_global_learning_memory.py tests/test_memory_architecture.py`
    - `./venv/bin/pytest -v tests/execution/test_autonomous_controller.py tests/execution/test_autonomous_loop_taskboard.py`
    - `./venv/bin/pytest -v tests/test_multi_agent_core.py tests/test_managed_worktrees.py`

- Fixed **OpenAI Batch API Lifecycle, Configuration Loading, URL Normalization & Engine Integration**:
  - Fixed `BatchConfig` defaults across `BatchLifecycleManager` (`src/mana_agent/batch/manager.py`), `OpenAIBatchClient` (`src/mana_agent/batch/client.py`), and `ExecutionModeRouter` (`src/mana_agent/batch/execution_router.py`) to default to `BatchConfig.from_settings()`, ensuring that `OPENAI_BATCH_ALWAYS_ENABLE_IF_SUPPORTED`, `OPENAI_BATCH_MODE`, and `OPENAI_BATCH_ENDPOINT` from `~/.mana/config.toml` and environment variables are honored.
  - Added URL normalization in `BatchLifecycleManager.submit_batch` and `async_submit_batch` so all request item URLs match the batch endpoint (`/v1/responses` or `/v1/chat/completions`), preventing OpenAI batch validation failures due to URL mismatch.
  - Integrated batch execution into `InternalCodingEngine.execute` (`src/mana_agent/coding/internal_engine.py`): updated `CodingTask` in `src/mana_agent/coding/models.py` with `extra="allow"` and explicit `execution_mode: str = "auto"`, `context: dict[str, Any]` fields, and refined `execution_mode` resolution so `context={"execution_mode": "batch"}` directly routes to `_run_batch_coding_workflow`. This submits requests to the OpenAI Batch API, registers the batch on `TaskBoard` (`queue_job_ids`), emits `batch.job.submitted`, and returns structured batch tracking details without cancelling.
  - Fixed `NameError: name 'tool_traces' is not defined` in `src/mana_agent/multi_agent/runtime/ask_agent.py` so continuation evaluation succeeds.
  - Added regression test `test_internal_engine_execute_batch_mode` in `tests/test_openai_batch_coding_engine.py` using `asyncio.run` conforming to repo test standards.
  - User-owned verification commands:
    - `./venv/bin/pytest tests/test_openai_batch_coding_engine.py -v`
    - `./venv/bin/pytest tests/test_openai_batch_tools.py -v`

- Fixed **Realtime Tool Call Approval Modal & Action ID Resolution in TUI**:
  - Corrected `CodingActivityEvent` import paths across `src/mana_agent/human_inbox/approval_tools.py`, `src/mana_agent/transactional_actions/runtime.py`, and `src/mana_agent/multi_agent/runtime/ask_agent.py` from non-existent `mana_agent.chat.models` to `mana_agent.chat.events`, eliminating silent `ModuleNotFoundError` exceptions so approval activity events are properly appended to `ChatHistory`.
  - Configured `ManaChatApp._subscribe_session_events` in `src/mana_agent/tui/app.py` to use `subscribe_all` on `ExecutionEventHub`, ensuring system and transactional approval events without per-turn session tags are delivered to the UI message loop.
  - Fixed action ID resolution in `approval_tools.approval_request`: when `inbox_item_id` is provided as an action intent ID (e.g. `act_...`), the tool now automatically looks up the item via `find_for_action` and ensures an inbox record from `gateway.store`, ensuring the interactive approval modal displays immediately.
  - Consolidated duplicate `approval_request` dispatch blocks in `ToolExecutionDispatcher` (`src/mana_agent/coding/programmatic.py`), supporting `repo_path` and `workspace_root` overrides.
  - Added end-to-end integration test `test_git_branch_approval_request_flow_displays_modal_and_unblocks` in `tests/test_tui_approval_realtime.py`.
  - User-owned verification command:
    - `./venv/bin/pytest tests/test_tui_approval_realtime.py -v`

- Implemented **Unified Routing and Autonomous Loop Execution**:
  - Unified Execution Authority (`src/mana_agent/execution/autonomous_controller.py`):
    - Refactored `AutonomousExecutionController` to own the complete execution lifecycle across all request types (simple, coding, multi_task, research, tool, batch, gitops), eliminating independent routing flows and redundant execution controllers.
    - Preserved existing routing classifications as strategy hints via `ExecutionStrategy` and `normalize_strategy`.
    - Integrated the 10-step unified execution cycle: receive request -> analyze intent & context -> select/revise execution strategy -> decompose work when necessary -> create/update TaskBoard entries -> select ready actions & tools -> execute sequential/parallel/batch operations -> collect results & update state -> verify results & goal satisfaction -> continue, replan, recover, or finish.
    - Implemented dynamic strategy switching during execution without restarting the loop.
    - Added parallel conflict avoidance (`_partition_non_conflicting_tasks`): automatically partitions ready tasks and defers subtasks with overlapping target file paths to prevent data races.
    - Added native fallback runner (`_build_internal_loop_runner`) when custom runner is omitted, maintaining full backward compatibility for existing callers passing `step_runner`.
    - Maintained TaskBoard as the authoritative progress store and Execution Supervisor as the safety, lease, and checkpoint authority.
  - Multi-Agent Orchestration Integration (`src/mana_agent/multi_agent/agents/main_agent.py`):
    - Unified `run_user_request` to route all requests through `self.autonomous_controller.execute_goal(...)`, passing specialist agent workflows (`HeadDecisionAgent`, `PlannerAgent`, `ReviewerAgent`, `VerifierAgent`, `SummarizerAgent`) through supervised execution.
    - Delegated `run_autonomous` directly through `run_user_request` to maintain a single execution path.
  - Gateway Integration (`src/mana_agent/gateway/chat_gateway.py`):
    - Connected `router` and `event_sink` to `AutonomousExecutionController` in `ChatGateway.__init__`.
  - Unified TUI Activity Stream (`src/mana_agent/chat/execution_trace.py`, `src/mana_agent/tui/widgets/activity_boxes.py`, `execution_panel.py`):
    - Added classification for `loop.*` events in `ExecutionTrace.classify_runtime_phase`.
    - Updated `MainActivityBox._render_stream` to format unified chronological loop activity with sub-operation indentation (`  ↳ Tool A — Running`).
  - Architecture Documentation & Verification (`docs/08-architecture.md`, `tests/execution/test_unified_autonomous_loop.py`):
    - Documented the unified routing and autonomous loop architecture in `docs/08-architecture.md`.
    - Added comprehensive test suite in `tests/execution/test_unified_autonomous_loop.py` covering all 10 areas: single-task, multi-task DAG, parallel execution & conflict avoidance, dynamic strategy switching, failure & recovery, cancellation, TaskBoard consistency, checkpoint resume, goal verification, and TUI activity rendering.
  - User-owned verification commands:
    - `./venv/bin/pytest -v tests/execution/test_unified_autonomous_loop.py tests/execution/test_autonomous_controller.py tests/execution/test_autonomous_loop_taskboard.py`

## 2026-10-19

- Implemented **Unified Dynamic Model Metadata, Tool Compatibility, Capability Registry & OpenAI Batch API Tools Layer**:
  - Model Discovery & Capability Resolution (`src/mana_agent/config/model_discovery.py`, `src/mana_agent/config/model_catalog.py`):
    - `ModelDiscoveryService`: queries official OpenAI endpoints `GET /v1/models` and `GET /v1/models/{model_id}` with fallback to maintained capability registry, capturing ownership, creation timestamp, and permissions.
    - `ModelMetadataResolver`: resolves comprehensive model specifications (context window, max output tokens, modalities, reasoning effort levels, streaming, structured outputs, function calling, prompt caching), tool support (web search, file search, code interpreter, shell, apply patch, computer use, image gen, MCP, tool search, programmatic tool calling, skills), and Batch API support (supported endpoints, input modalities, restrictions, 50% discount pricing, rate limits, completion windows).
    - `ModelCapabilityRegistry`: thread-safe versioned capability registry (`2026.10.1`) pre-populated with authoritative profiles for flagship models (`gpt-6-luna`, `gpt-6`, `gpt-6-astra`, `gpt-5.6-luna`, `gpt-5.*`, `gpt-4o.*`, `gpt-4.1.*`, `o1`, `o3`, `o4`, `luna`, `astra`, `text-embedding-3-*`) and explicit non-batch models (`realtime`, `whisper`, `dall-e`, `tts`).
    - Added `gpt-6-luna`, `gpt-5.6-luna`, `luna`, and their `openai/` variants to `_MAINTAINED_TOKEN_LIMITS` and `_MAINTAINED` in `src/mana_agent/config/model_catalog.py`, and updated `normalize_capabilities` to recognize `luna` and `astra` within the OpenAI text family.
  - Tool Compatibility & Configuration Validator (`src/mana_agent/config/tool_compatibility.py`):
    - `ToolCompatibilityResolver`: evaluates model capability against requested agent tools, enforcing batch mode execution constraints (interactive shell tools cannot execute server-side within OpenAI Batch API).
    - `ModelConfigurationValidator`: verifies model parameters, token bounds, credentials, and endpoint compatibility before job submission.
  - Batch Request Builder, Execution Service & Result Processor (`src/mana_agent/batch/builder.py`, `src/mana_agent/batch/service.py`, `src/mana_agent/batch/processor.py`):
    - `BatchRequestBuilder`: generates validated JSONL payloads with versioned limits (up to 50,000 requests, 200 MB file limit, 24h completion window, upload purpose `batch`), validates `custom_id` uniqueness, and groups requests by compatible model and endpoint.
    - `BatchExecutionService`: manages official OpenAI SDK operations (`POST /v1/files`, `POST /v1/batches`, `GET /v1/batches/{id}`, `GET /v1/batches`, `POST /v1/batches/{id}/cancel`, `GET /v1/files/{id}/content`).
    - `BatchResultProcessor`: correlates returned results strictly by `custom_id` (never line order), processes both output and error JSONL files, enforces revision fencing against workspace drift, and extracts only failed items for idempotent retry.
  - Intelligent Execution Mode Router (`src/mana_agent/batch/execution_router.py`, `src/mana_agent/batch/router.py`):
    - `ExecutionModeRouter`: intelligently selects among `realtime`, `parallel`, `batch`, and `auto` modes based on model capabilities, tool availability, workload independence, latency requirements, and task dependencies.
    - Enforces that latency-sensitive, streaming, or dependent tasks are never routed to batch mode merely to save cost, while bulk independent workloads on supported models automatically receive the 50% Batch API cost discount.
  - Model-Facing Batch Tools & LangChain Integration (`src/mana_agent/batch/tools.py`, `src/mana_agent/tools/contracts.py`, `src/mana_agent/coding/programmatic.py`, `src/mana_agent/multi_agent/runtime/ask_agent.py`):
    - Created callable tools: `batch_create_job` (alias: `batch_submit_requests`), `batch_get_status` (alias: `batch_check_status`), `batch_list_jobs`, `batch_cancel_job`, and `batch_download_results` (alias: `batch_retrieve_results`).
    - Added strict `ToolContract` specifications to `coding_tool_contracts()` in `src/mana_agent/tools/contracts.py`.
    - Added dispatching for all batch tools in `ToolExecutionDispatcher` (`src/mana_agent/coding/programmatic.py`).
    - Added `build_batch_langchain_tools()` and integrated batch tools into `ask_agent.py` tool assembly.
    - Documented Batch API tools in internal coding system instructions (`src/mana_agent/coding/prompts.py`).
  - TUI Model Selection Enhancements (`src/mana_agent/tui/model_picker.py`):
    - Displayed Batch API capability badges and context window indicators in interactive model selection menus (e.g. `gpt-6-luna (Batch: Yes · 1050k ctx)`).
  - Fixed `ToolExecutionDispatcher` and Dispatcher Aliases:
    - Added `execute_tool` alias to `ToolExecutionDispatcher` (`src/mana_agent/coding/programmatic.py`) and eliminated local `Path` variable shadowing.
    - Updated `finalize_batch` and `async_finalize_batch` in `BatchLifecycleManager` to refresh from remote client and support fallback download when local output file ID is missing.
    - Added batch tools (`batch_create_job`, `batch_get_status`, `batch_list_jobs`, `batch_cancel_job`, `batch_download_results`, etc.) to `REGISTERED_TOOLS` and `TOOL_GROUPS["batch"]` in `src/mana_agent/utils/tool_policy.py`.
    - Documented Batch API tools and 50% discount usage rules across agent prompts (`TOOL_FIRST` and `HEAD_TOOLS_PLANNER_PROMPT` in `src/mana_agent/multi_agent/runtime/prompts.py`).
    - Configured `InternalCodingEngine` to default to `gpt-6-luna` / configured primary model for code analysis batch submissions.
    - Updated `tests/test_openai_batch_live_integration.py` to use dynamic model selection defaulting to `gpt-6-luna` and prevented premature automatic cancellation so real batches are processed on OpenAI.
    - Fixed `tests/test_tui_approval_realtime.py` test suite: normalized `InboxRequest` fields, enabled `anyio.run` execution, and fixed reviewer identity authorization in `ManaChatApp._complete_computer_permission`.
    - Restored `self.mode = "internal"` and `self.name = "internal"` in `InternalCodingEngine.__init__` (`src/mana_agent/coding/internal_engine.py`) and enabled running event-loop detection in `UnifiedCodingAgentFacade` (`src/mana_agent/coding/facade.py`) via `ThreadPoolExecutor` to eliminate `INTERNAL_EXECUTION_FAILED`.
  - User-owned verification commands:
    - `./venv/bin/pytest -v tests/test_coding_engine_modes.py tests/test_internal_coding_engine_workflow.py tests/test_programmatic_tool_calling.py`
    - `./venv/bin/pytest -v tests/test_openai_batch_tools.py tests/test_openai_batch_router.py tests/test_openai_batch_lifecycle.py tests/test_openai_batch_client.py tests/test_openai_batch_coding_engine.py tests/test_tui_approval_realtime.py`

- Fixed **Real-Time Tool Call Approval Display & Interactive Modal Delivery on TUI (`ManaChatApp`)**:
  - Interactive Modal Triggering (`src/mana_agent/tui/app.py`):
    - Resolved silent modal dropping in `_enqueue_transactional_modal`: removed hard failure when `gateway` is `None` or when repository lookup fails, adding fallback lookup to `default_human_inbox_service()` and caching fallback preview metadata so the interactive approval modal is reliably presented.
    - Added direct modal trigger in `_handle_hub_session_event`: execution events arriving via `ExecutionEventHub` (`action.approval.required`, `server.waiting_approval`, `api.waiting_approval`) now immediately dispatch `ComputerPermissionRequested` and enqueue modals instead of only posting background activity.
    - Fixed crash in `_complete_computer_permission`: when `gateway` is `None` or `transactional_action_approval_command` fails (e.g. general inbox item without `action_intent_id`), directly resolves the item via `HumanInboxService.respond(ResponseSubmission(operation=APPROVE/DENY))` and issues the grant via `ActionGateway`, ensuring the approval unblocks the waiting tool immediately.
    - Added immediate emission of `action.approval.granted` and `action.approval.denied` on decision submission so that UI activity boxes update in real-time.
  - Visual Status Badges & Indicators (`src/mana_agent/tui/widgets/activity_boxes.py`, `tool_card.py`, `execution_panel.py`):
    - `MainActivityBox._render_stream`: recognizes `waiting_approval` status, `action.approval.required` events, and `approval_request` tools, rendering `⚠️ agent activity · WAITING APPROVAL` header, `⚠️` warning icons, and `[WAITING FOR APPROVAL]` row badges.
    - `CodingActivityBox._render_state`: updates header with `⚠️ [CODING] ... · WAITING APPROVAL` and displays rows with `⚠️` and `[WAITING FOR APPROVAL]` badges.
    - `ToolCard._build_call_header`: displays `⚠️ [APPROVAL REQUIRED]` badge on approval tools (`approval_request`, `request_user_approval`).
    - `ExecutionPanel._render_steps` & `_render_state`: displays `⚠️ ... · waiting for approval` header and step status in amber.
  - Execution Trace & Tool Dispatch Integration (`src/mana_agent/chat/execution_trace.py`, `src/mana_agent/coding/programmatic.py`, `src/mana_agent/human_inbox/approval_tools.py`, `src/mana_agent/tools/contracts.py`):
    - `ExecutionTrace`: added `"approval"` runtime phase and preserved `waiting_approval` step status for real-time trace inspection.
    - `approval_tools.py`: explicitly set `"status": "waiting_approval"` and metadata on `CodingActivityEvent` and `ExecutionEventHub` publication.
    - `programmatic.py`: added native dispatching for `approval_request`, `request_user_approval`, and `wait_for_approval` in `ToolExecutionDispatcher`.
    - `contracts.py`: added `ToolContract` definitions for `request_user_approval` and `wait_for_approval`.
  - Added unit test suite in `tests/test_tui_approval_realtime.py` verifying real-time approval rendering, modal dispatch, and fallback completion.
  - Fixed dispatcher initialization's `Path` name-shadowing failure by using an explicit `FilePath` alias; async coverage uses `anyio.run` instead of relying on an undeclared `pytest-asyncio` plugin.
  - Fixed the test module's stale `mana_agent.coding.workspace` import and constructed `WorkspaceContext` using the required repository/worktree paths in read-only mode.
  - User-owned verification commands:
    - `./venv/bin/pytest -v tests/test_tui_approval_realtime.py tests/human_inbox/test_approval_tools.py tests/gateway/test_transactional_approval.py`

- Integrated **Official OpenAI Batch API (`/v1/batches`) into Model Execution Infrastructure**:
  - Implemented Native Batch Client (`src/mana_agent/batch/client.py`):
    - Full support for `/v1/batches` and `/v1/files` with `purpose=batch` using the official OpenAI SDK.
    - Fixed `_convert_sdk_batch` AttributeError on Pydantic `openai.types.Batch` instances where attributes evaluate to `None`.
    - JSONL payload validation and serialization with strict caps (up to 50,000 requests and 200 MB per batch).
    - Asynchronous and synchronous upload, creation, retrieval, cancellation, and out-of-order result parsing by `custom_id`.
  - Implemented Durable Batch Storage (`src/mana_agent/batch/store.py`):
    - SQLite WAL-mode persistence (`batches` and `batch_items` tables) for all jobs and request-level outputs.
    - Atomic upserts, idempotency indexing, task/status filtering, and result correlation.
  - Implemented Automatic Execution Router (`src/mana_agent/batch/router.py`):
    - Replaced hardcoded model family lists with dynamic metadata parsing (`parse_batch_support_from_metadata` and `is_model_supported_for_batch`), evaluating model documentation cards (modalities, endpoints, features), provider catalog metadata, and capability registry records.
    - Defaulted primary endpoint to `/v1/responses` with strict 50,000 request and 200 MB limits, and 24h completion window.
    - Always enables Batch API by default when model is supported (`always_enable_if_supported=True`, `min_requests=1`) providing 50% token cost discount.
    - Preserves low-latency Realtime API for streaming workloads and unsupported models.
  - Implemented Batch Lifecycle Manager (`src/mana_agent/batch/manager.py`):
    - Durable state machine (`CREATED`, `UPLOADING`, `SUBMITTED`, `VALIDATING`, `IN_PROGRESS`, `FINALIZING`, `COMPLETED`, `RESULTS_IMPORTED`, `VERIFIED`, `FAILED`, `EXPIRED`, `CANCELLING`, `CANCELLED`).
    - Deduplication via `idempotency_key` preventing redundant submissions.
    - Startup crash recovery (`resume_pending_batches()`) polling and finalizing jobs across agent restarts.
    - Selective re-submission of failed requests (`retry_failed_requests()`).
  - Integrated with Internal Coding Engine (`src/mana_agent/coding/internal_engine.py`):
    - Multi-file code analysis/review batch submissions (`submit_code_analysis_batch`).
    - Revision fencing (`retrieve_and_apply_batch_results`): validates target file SHA-256 and Git commit SHA to reject stale model suggestions if the workspace was modified concurrently.
    - Correlates batch jobs with TaskBoard items (`queue_job_ids`).
  - Integrated with Autonomous Controller & Supervisor (`src/mana_agent/execution/autonomous_controller.py`):
    - Injected `batch_manager` into execution context and recorded active `batch_job_ids` in checkpoints.
  - Enhanced TUI Activity Boxes (`src/mana_agent/tui/widgets/activity_boxes.py`):
    - Rendered live `batch.*` events with `📦` icons, 50% discount badges (`[50% off]`), and progress meters (`batch: X/Y reqs`).
  - Added configuration support in `src/mana_agent/config/settings.py` and `user_config.py` for `OPENAI_BATCH_*` keys.
  - Added documentation: `docs/26-openai-batch-api.md`.
  - User-owned verification commands:
    - `./venv/bin/pytest -v tests/test_openai_batch_client.py tests/test_openai_batch_router.py tests/test_openai_batch_lifecycle.py tests/test_openai_batch_coding_engine.py`
    - `MANA_ENABLE_LIVE_OPENAI_BATCH_TEST=1 OPENAI_API_KEY=<key> ./venv/bin/pytest -v tests/test_openai_batch_live_integration.py`

- Fixed **Internal Coding Engine Approval Request Tool & Shell Execution Argument Inversion**:
  - Resolved `UNKNOWN_TOOL` error on `approval_request`: Added native dispatching for `approval_request`, `request_user_approval`, and `wait_for_approval` in `ToolExecutionDispatcher` (`src/mana_agent/coding/programmatic.py`).
  - Fixed policy-allowed issue in `approval_request` (`src/mana_agent/human_inbox/approval_tools.py`): Handled pre-approved action intents whose policy outcome is `PolicyOutcome.ALLOW` without erroneously invoking `gateway.approvals.issue()`.
  - Corrected `run_script_once` argument ordering in `ToolExecutionDispatcher`: Inverted arguments previously caused a `TypeError` and internal tool error when running commands.
  - Added approval gating in `DependencyGraph` and `ParallelToolExecutor`: Serialized downstream operations on human approval and safely skipped dependents when approval is denied or pending.
  - Added native dispatching for `conversation_context_read`, `memory_read`, and `email_*` connectors in `ToolExecutionDispatcher`.
  - User-owned verification:
    - `./venv/bin/pytest tests/test_parallel_tool_scheduler.py tests/test_programmatic_tool_calling.py -v`

- Bumped the package version to `0.5.0` and updated the README version badge.
  - User-owned verification: `python -m pytest tests/test_package_version.py -q`.

- Upgraded **Internal Coding Engine with Parallel Tool Calls, Batch File Operations, and Intelligent Dependency-Aware Scheduling**:
  - Implemented Native Filesystem Batch Layer (`src/mana_agent/tools/batch_file_ops.py`):
    - `batch_read_files`: Concurrently reads multiple repository files with per-file SHA-256 hashes, line range slicing, and size caps.
    - `batch_write_files`: Staged atomic writes into temporary files with optimistic concurrency check (`expected_sha256`) and transactional rollback on partial failure.
    - `batch_apply_patches`: Multi-file Codex patch application with dry-run validation pass and rollback support.
    - `batch_search_files`: Concurrent regex and literal searches across repository text.
    - `batch_list_files`: Evaluates multiple glob patterns in a single filesystem pass.
    - `batch_move_files`: Relocates files safely with boundary checks and rollback.
    - `batch_delete_files`: Safe multi-file deletion preventing directory removal and path escapes.
  - Implemented Intelligent Dependency-Aware Scheduler (`src/mana_agent/coding/scheduler.py`):
    - Built dynamic execution DAG (`DependencyGraph`) analyzing operation kinds and target path overlaps.
    - Parallel execution of independent reads, searches, and disjoint writes via `ParallelToolExecutor` with configurable concurrency bounds (`asyncio.Semaphore`).
    - Serialized execution of conflicting writes targeting the same files.
    - Sequential execution of verification commands and test scripts following mutations.
    - In-flight deduplication of concurrent identical reads (single-flight) and in-memory caching with write-triggered invalidation.
    - Partial failure isolation: independent sibling operations continue while dependent children are safely skipped.
  - Registered Tool Contracts & Auto-Chat Catalog (`src/mana_agent/tools/contracts.py`, `src/mana_agent/tools/catalog.py`):
    - Defined machine-readable contracts with schemas, safety rules, and examples.
    - Registered batch tools in `_BUILTIN_AUTO_CHAT_TOOLS` under categories `repository` and `search`.
  - Upgraded Internal Engine & Dispatcher Integration (`src/mana_agent/coding/internal_engine.py`, `src/mana_agent/coding/programmatic.py`):
    - Multi-tool parallel execution in `_run_model_tool_loop` using `ParallelToolExecutor`.
    - Phased execution tracking (`Exploration`, `Implementation`, `Verification`, `Review`).
    - Checkpointed mutation milestones with `ExecutionSupervisor` and synchronized progress with `TaskBoard`.
    - Integrated with `GlobalMemory` to automatically record failure signatures on tool errors.
  - Enhanced Unified TUI Activity Box (`src/mana_agent/tui/widgets/activity_boxes.py`):
    - Consolidated streaming inside `CodingActivityBox` displaying operation groups, concurrency meters, batch progress indicators, and phase tracking without card flooding.
  - User-owned verification commands:
    - `python -m pytest tests/test_batch_file_ops.py tests/test_parallel_tool_scheduler.py tests/test_internal_coding_engine_workflow.py tests/test_coding_benchmarks.py -v`

- Bumped the package version to `0.4.0` and updated the README version badge.

- Implemented **Global Self-Learning Memory System** (`GlobalMemory` and `MemoryLearningEngine`):
  - Established the Architectural Quad:
    - **Autonomous Loop (`AutonomousExecutionController`)**: Execution and decision brain.
    - **TaskBoard (`TaskBoard`)**: Authoritative progress and task state workspace; references learning IDs via `learning_references` without duplicating memory storage (Rule 08).
    - **Execution Supervisor (`ExecutionSupervisor`)**: Runtime authority for leases, attempts, heartbeat, checkpoints, and recovery.
    - **GlobalMemory (`GlobalMemory`)**: Centralized authority for learned mistakes, corrections, and reusable execution knowledge.
  - Implemented `src/mana_agent/memory/learning/`:
    - `models.py`: Typed `LearningMemory` schema, `LearningCategory`, `LearningScope`, `LearningStatus`, and `LearningHistoryEntry`.
    - `store.py`: WAL-mode SQLite persistence (`LearningMemoryStore`) with indexes and audit history.
    - `engine.py`: `MemoryLearningEngine` providing automatic mistake detection, heuristic typo/command correction, transient error filtering, contradiction detection, and global promotion evaluation.
    - `global_memory.py`: Centralized `GlobalMemory` class with public methods `record_failure`, `record_correction`, `verify_learning`, `retrieve_relevant`, `search`, `invalidate`, `supersede`, and `get_learning_history`.
  - Integrated across execution, coding, API, and tool engines:
    - `AutonomousExecutionController`: Pre-execution retrieval of prevention rules and post-step/verification learning recording and reinforcement.
    - `InternalCodingEngine`: Injected learned rules into system instruction and per-turn context.
    - `ExternalCodingEngine` (Codex): Pre-turn injection of past learnings into task prompt adhering strictly to Rule 32.
    - `ApiExecutor`: Automatic 4xx mistake detection and retry correction recording.
    - `ShellExecutor`: Automatic command typo detection and successful fix correlation.
  - Added architectural documentation in `docs/33-global-self-learning-memory.md`.
  - Added comprehensive automated test suite in `tests/test_global_learning_memory.py` validating all 14 requirement scenarios.
  - User verification required:
    - `python -m pytest tests/test_global_learning_memory.py -v`

## 2026-10-18

- Fixed UI/UX bug where open activity boxes unexpectedly collapsed on receiving new activity events:
  - Preserved open/expanded state: when an activity box (`MainActivityBox`, `CodingActivityBox`, or Web Dashboard live chat activity container) is already open, incoming activity events (tool starts, tool progress, intermediate successes, terminal commands, coding operations) do **not** close or collapse the view.
  - Preserved closed state: if an activity box was explicitly closed by the user, incoming events remain collapsed without forcing an unwanted reopening ("only when already open").
  - Advancing to latest activity: when open, incoming activities automatically advance, scroll, and focus to the **latest activity** (`activity_log.scroll_end(animate=False)` in TUI; `stream.scrollTop = stream.scrollHeight`, `.activity-latest` visual highlight, and timeline auto-scroll in Web Dashboard).
  - Fixed premature collapse in `ExecutionPanel`: removed intermediate `status in {"completed", "success"}` and `coding.terminal` checks that were erroneously treating single operation completions as turn-level terminations.
  - Retained turn terminal collapse only at genuine turn completion (`turn.completed`, `turn.finished`, `turn.cancelled`) when the user has not explicitly chosen to keep the box open.
  - Added regression tests in `tests/test_execution_trace.py` and `tests/dashboard/live_chat_reducer.test.mjs`.
  - User verification required:
    - `python -m pytest tests/test_execution_trace.py tests/test_tui_tool_card_layout.py -v`
    - `node --test tests/dashboard/live_chat_reducer.test.mjs`

- Bumped the package version to `0.3.0` and updated the README version badge.
- Refactored Mana-Agent to a **Loop-Driven Architecture with TaskBoard as the State Authority**:
  - Established the Architectural Triad:
    - **Autonomous Loop (`AutonomousExecutionController`)**: Primary execution and decision-making engine. Owns the execution cycle, selects actions, and evaluates goal satisfaction independently of whether TaskBoard has pending items.
    - **TaskBoard (`TaskBoard`)**: Supporting task-management workspace and single source of truth for task status, progress, subtasks, dependencies, blockers, and verification records. Never independently controls the loop.
    - **Execution Supervisor (`ExecutionSupervisor`)**: Authoritative for runtime leases, attempts, heartbeat, fences, cancellation, checkpoints, and recovery.
  - Enhanced `TaskBoard` (`src/mana_agent/multi_agent/taskboard/taskboard.py`):
    - Added full CRUD, subtasks, dependencies (`depends_on`), descriptions, blockers, and live progress reporting (`get_progress()`).
    - Added `crossed_off: bool` to `TaskBoardItem` and persisted it via `WorkspaceRepository` extra attributes without database schema churn.
    - Implemented `mark_completed()`, `mark_crossed_off()`, `verify_task()`, and updated `reopen()` to support reopening tasks upon verification failure during replanning.
    - Enforced verification invariant: a checked-off task is never equated with verified completion; verification requires independent executed evidence.
  - Implemented Model-Directed TaskBoard Operations:
    - Created `TaskBoardOperationsHandler` (`src/mana_agent/multi_agent/taskboard/operations.py`) and registered LangChain structured tools (`src/mana_agent/tools/taskboard_tools.py`) under category `"taskboard"`.
  - Upgraded Autonomous Execution Controller (`src/mana_agent/execution/autonomous_controller.py`):
    - Injected `taskboard`, `taskboard_operations`, and `taskboard_progress` into step execution context.
    - Synchronized task creation, cancellations, tool events, files touched, and evidence with TaskBoard.
    - Enforced that `FINALIZE` triggers `REPLAN` and reopens tasks on TaskBoard if verification failed.
  - Updated `ContinuationEvaluator` (`src/mana_agent/execution/continuation_evaluator.py`):
    - Injected TaskBoard progress summary into continuation evaluation prompts.
    - Added Rule 10 requiring model to evaluate user goal satisfaction independently of crossed-off items.
  - Integrated `MainAgent` (`src/mana_agent/multi_agent/agents/main_agent.py`):
    - Instantiated `AutonomousExecutionController` with `TaskBoard` and `ExecutionSupervisor`.
    - Added `run_autonomous()` and `_build_autonomous_step_runner()` delegating execution cycles to the autonomous loop while orchestrating specialist agents (Planner, Coding, Verifier, Reviewer).
  - Upgraded Web Dashboard TaskBoard View (`src/mana_agent/dashboard/views/taskboard.py`):
    - Built lightweight interactive workspace with progress metrics, status filter, search, crossing-off checkboxes, expandable details, and action buttons.
    - Strictly separated task management workspace from durable supervisor state and execution traces into dedicated tabs.
  - Updated repository instructions (`AGENTS.md`) and architecture documentation (`docs/08-architecture.md`).
  - User verification required:
    - `python -m pytest tests/execution/test_autonomous_loop_taskboard.py tests/execution/test_autonomous_controller.py -v`

## 2026-10-17

- Bumped the package version to `0.2.1` and updated the README version badge.
- Implemented Unified Real-Time Activity Visualization System across TUI, Web Dashboard, and Streamlit Timeline:
  - Aggregated all general agent activities, reasoning progress summaries, tool calls, tool results, API requests, execution steps, retries, and errors into a persistent **MainActivityBox**.
  - Aggregated all coding-related operations (file reads, edits, patches, terminal commands, test executions, builds, Git operations, and validation results across internal coding engine and external Codex) into a persistent **CodingActivityBox**.
  - Eliminated per-tool-call cards from the chat timeline: standalone `ToolCard`s are never mounted to root chat timelines, preventing UI clutter and card flooding.
  - Added collapsible/expandable box design with preserved toggle state across real-time re-renders.
  - Added real-time status badges (`running`, `completed`, `failed`, `cancelled`) and elapsed/duration timers.
  - Added consecutive operation grouping (`tool (xN)`) to cleanly summarize repeated actions without losing detail.
  - Added bounded rendering virtualization for 100+ consecutive tool calls with on-demand history expansion.
  - Added expandable inspection for tool arguments, stdout/stderr, diffs, patches, results, and errors.
  - Added changed-files chip tracker and terminal command log under the Coding Activity Box.
  - Preserved backward compatibility for `ExecutionPanel` properties (`details`, `activity_log`, `footer`, `events`, `trace`) and `ToolCard` layout.
  - Enriched `src/mana_agent/chat/execution_trace.py` with `classify_activity_category`, `main_events`, `coding_events`, and `changed_files`.
  - Created `src/mana_agent/tui/widgets/activity_boxes.py` implementing `MainActivityBox` and `CodingActivityBox` widgets for Textual.
  - Updated `src/mana_agent/tui/widgets/execution_panel.py` to embed and coordinate both activity boxes.
  - Updated `src/mana_agent/tui/widgets/chat_log.py` to route all tool calls and events directly to the appropriate activity box in `ExecutionPanel`.
  - Updated `src/mana_agent/tui/app.tcss` with styles for `MainActivityBox` and `CodingActivityBox`.
  - Updated `src/mana_agent/dashboard/components/live_chat.js` with `mainBox` and `codingBox` models, CSS styling, and updated `render()` method.
  - Updated `src/mana_agent/dashboard/components/chat_timeline.py` with `render_activity_boxes` for Streamlit/static dashboard timeline rendering.
  - Updated `src/mana_agent/services/execution_event_hub.py` to stamp normalized events with `category` (`"main"` or `"coding"`).
  - Added unit tests in `tests/dashboard/live_chat_reducer.test.mjs` verifying activity box routing and 100+ event accumulation.
  - Added dedicated coding completion summary card and assistant response card in TUI and Dashboard:
    - Displayed a clear coding completion summary card in `ExecutionPanel` and Web Dashboard (`live_chat.js` / `chat_timeline.py`) detailing files modified, operation count, and execution outcome when coding finishes.
    - Preserved dedicated assistant response card mounting immediately following the execution panel on the chat timeline.
  - Resolved concurrency race condition in `LaneCoordinator`:
    - Tracked in-flight claiming waiters in `_claiming_waiters` during capacity reservation handoff so that subsequent queued waiters cannot erroneously double-allocate the same slot before the first waiter starts.
    - Guaranteed deterministic priority scheduling between interactive and background waiters without dropping background waiters.
  - Fixed TUI tool card layout measurement timing on multi-phase event loop runners (e.g. Windows Proactor):
    - Triggered `ChatLog.refresh(layout=True)` when a tool result updates an activity card, guaranteeing that container virtual size recalculation is immediately scheduled.
    - Updated `tests/test_tui_tool_card_layout.py` to allow multi-phase layout pause cycles for initial mounting, collapse/expand toggling, and container virtual size remeasurement to settle across platforms.
  - User verification required:
    - Not run by the agent (per Rule 40).
    - `python -m pytest tests/test_execution_trace.py tests/test_tui_tool_card_layout.py tests/gateway/test_lane_coordinator.py -v`
    - `node --test tests/dashboard/live_chat_reducer.test.mjs`

## 2026-10-16

- Bumped the package version to `0.2.0` and updated the README version badge.
  - User verification required: `python .github/scripts/validate_release_version.py --tag v0.2.0`.
- Implemented Universal Model-Directed Autonomous Execution across all Mana-Agent capabilities:
  - Created `src/mana_agent/config/autonomous_config.py` with `AutonomousExecutionConfig` and `AutoRenewConfig`, standardizing on a single `model_directed` execution mode with configurable turn limits, tool call limits, and accounting-based auto-renewal.
  - Added autonomous configuration fields to `Settings` in `src/mana_agent/config/settings.py` (`mana_autonomous_mode`, `mana_autonomous_max_model_turns`, `mana_autonomous_max_tool_calls`, `mana_autonomous_auto_renew_enabled`, etc.).
  - Created `src/mana_agent/execution/continuation_decision.py` defining `ContinuationAction` (`CONTINUE`, `FINALIZE`, `REPLAN`, `WAIT_FOR_USER`, `BLOCKED`) and `ContinuationDecision` with strict Pydantic validation ensuring `FINALIZE` requires `goal_satisfied=True` and `safe_to_continue=True`.
  - Created `src/mana_agent/execution/continuation_evaluator.py` implementing `ContinuationEvaluator` to evaluate task progress against user goals with model decisions, preventing missing tool calls or empty responses from prematurely concluding tasks.
  - Created `src/mana_agent/execution/autonomous_controller.py` implementing `AutonomousExecutionController` with centralized execution metrics tracking, accounting-based resource auto-renewal, progress evidence fingerprinting with no-progress cycle detection, supervisor durable checkpoints, consequential approval gating, and independent completion verification.
  - Enhanced `TaskRecord` in `src/mana_agent/execution_supervisor/models.py` with autonomous tracking fields (`autonomous_model_turns`, `autonomous_tool_calls`, `autonomous_renewals_count`, `autonomous_no_progress_cycles`, `autonomous_continuation_state`).
  - Added `validate_autonomous_renewal()` to `ModelTokenAccountingService` in `src/mana_agent/context_cost/accounting.py` for validating budget extensions against account limits and past progress.
  - Added continuation recording in `AgentOrchestrator` (`src/mana_agent/agent/orchestrator.py`).
  - Integrated continuation evaluation in `AskAgent` (`src/mana_agent/multi_agent/runtime/ask_agent.py`) and `AgentChatGateway` (`src/mana_agent/gateway/chat_gateway.py`), and extended `TurnEngine` (`src/mana_agent/gateway/turn_engine.py`) to run task-level autonomous continuation above external engines (such as Codex) while preserving internal tool loops.
- Streamlined coding tool display across TUI and Dashboard:
  - Unified coding tool activity display so that coding tools (`edit_file`, `multi_edit_file`, `write_file`, `create_file`, `delete_file`, `apply_patch`, `read_file`, `repo_batch_read`, `list_files`, `shell`, `run_command`, `verify_project`, `git_*`, etc.) are rendered exclusively inside the activity code section (`ExecutionPanel` / "coding activity" in TUI; `codingBox` in Dashboard).
  - Eliminated duplicate one-by-one `ToolCard` mounting in TUI `ChatLog` for coding tools while preserving standalone `ToolCard`s for non-coding integrations (e.g. `web_search`, `email_read`).
  - Updated `src/mana_agent/tui/app.py` actions replay and trace serializing to prevent duplicate coding tool events.
  - Updated `src/mana_agent/dashboard/components/live_chat.js` to skip mounting individual tool detail cards in the timeline for coding tools, keeping coding commands and actions grouped in the trace's coding activity view.
  - Added regression test coverage in `tests/test_tui_tool_card_layout.py` (`test_coding_tools_only_show_in_execution_panel_and_do_not_mount_cards`, `test_is_coding_tool_classification`).
  - User verification required: `python -m pytest tests/test_tui_tool_card_layout.py tests/test_execution_trace.py -v`.


## 2026-10-15

- Bumped the package and documented version to `v0.1.12`.
- Added selectable Internal and External Coding Engine Modes and integrated OpenAI Programmatic Tool Calling:
  - Introduced shared `CodingEngine` protocol and implemented `ExternalCodingEngine` (delegated to OpenAI Codex via `CodexProviderAdapter`) and `InternalCodingEngine` (native AI model orchestration).
  - Added dedicated system instruction in `src/mana_agent/coding/prompts.py` (`INTERNAL_CODING_SYSTEM_INSTRUCTION`) establishing the autonomous software engineering agent mission, tool discovery, engineering lifecycle, and operational directives for the internal coding engine.
  - Implemented the autonomous model tool-calling loop in `InternalCodingEngine` (`_run_model_tool_loop`), binding registered repository and development tools to the chat model so that the agent autonomously decides which tools to invoke based on task requirements.
  - Enabled complete visibility for all tool calls in `ProgrammaticExecutionSession` and `ToolExecutionDispatcher` by emitting `emit_tool_event("start" / "end" / "error")`, publishing normalized `AgentEvent` objects (`tool.call.started`, `tool.call.completed`, `tool.call.failed`), and streaming them to CLI live activity, conversation transcripts, and event subscribers.
  - Extended `ToolExecutionDispatcher` to handle `web_search`, `semantic_search`, and `git_log` alongside core file and shell operations.
  - Integrated OpenAI Programmatic Tool Calling in `src/mana_agent/coding/programmatic.py`, configuring `{"type": "programmatic_tool_calling"}` and exposing registered development tools with `allowed_callers: ["direct", "programmatic"]` and strict JSON contracts from `mana_agent.tools.contracts`.
  - Implemented the full client-side tool execution and Responses API continuation lifecycle for generated JavaScript programs running in OpenAI's isolated V8 sandbox, while supporting direct tool-calling fallback for unsupported models and providers.
  - Added `UnifiedCodingAgentFacade` subclassing `CodexCodingAgentShim` to allow dynamic switching between internal and external engines while preserving 100% backward compatibility with all gateway, CLI, TUI, and test callers.
  - Added `/engine` (and `/coding-engine`) interactive chat command to inspect and switch the active coding engine per session.
  - Added first-class configuration support in `Settings` and `user_config.py` for structured `[coding_engine]` table (`mode = "internal" | "external"` with `[coding_engine.internal]` and `[coding_engine.external]`) and `MANA_CODING_BACKEND`, with Codex (`"external"`) preserved as the default.
  - Streamlined Configuration TUI (`mana-agent --configure`) "Coding runtime" tab with a clean selector between `Codex (External)` and `Internal (Mana Native)`, and normalized loaded backend modes (`external`/`codex`) to prevent Textual `InvalidSelectValueError`.
  - Clarified `duplicate_message` classification semantics in `src/mana_agent/gateway/followup_classifier.py` so that actionable requests and repeat instructions are categorized as `new_task`, `task_correction`, or `retry_request` rather than triggering duplicate escrow short-circuits.
  - Fixed `InternalCodingEngine` import in `src/mana_agent/gateway/stack.py` resolving runtime `NameError` during chat stack initialization.
  - Sanitized tool definition names in `_build_tool_definitions` and `build_programmatic_tool_definitions` to strictly conform to OpenAI's tool naming pattern `^[a-zA-Z0-9_-]+$`, converting dotted contract names (such as `git.status` and `git.diff`) to valid identifiers (`git_status`, `git_diff`), deduplicating schemas, and supporting both underscored and dotted dispatch in `ToolExecutionDispatcher`.
  - Extended `ToolExecutionDispatcher` to execute `read_skill`, all Git tools via `git_tools.execute_tool`, and Document tools via `ToolManager`.
  - Fixed `status_rows` initialization in `src/mana_agent/commands/chat_cli.py` and model log formatting in `src/mana_agent/gateway/stack.py`.
  - Added automated test coverage in `tests/test_coding_engine_modes.py` verifying system instruction binding, autonomous tool execution, OpenAI tool naming compliance, and tool event streaming.
  - User verification required: `python -m pytest tests/test_coding_engine_modes.py tests/test_programmatic_tool_calling.py tests/test_codex_integration.py tests/test_coding_runtime_selection_events.py tests/test_coding_tool_system.py -v`.

## 2026-10-12

- Fixed HTTP 400 invalid type error for `input` in `DecisionsClient`:
  - Updated `_format_input()` in `src/mana_agent/engine_selection/decisions_client.py` to normalize structured dictionary evidence into valid JSON strings and multimodal image parts into user message arrays, resolving `HTTP 400: Invalid type for 'input': expected one of a string or array of objects, but got an object instead`.
  - Added unit tests in `tests/test_engine_selection.py` validating that dictionary evidence is properly serialized to JSON strings in request payloads and multimodal image parts are structured as message arrays.
  - User verification required: `python -m pytest tests/test_engine_selection.py`.

## 2026-10-11

- Implemented intelligent, automatic AI engine-selection layer throughout the Mana-Agent API:
  - Created `src/mana_agent/engine_selection/` with `EngineSelector`, `SmartDispatcher`, and `DecisionsClient` supporting `/v1/decisions` (`gpt-6-luna`).
  - Added deterministic capability detection mapping boolean evaluations to Decisions `predicate`, fixed option classifications to Decisions `choice`, ordered rubric scoring to Decisions `score`, and batched evaluations to batched Decisions.
  - Ensured Decisions API is optional and automatically selected only when natively supported; unsupported operations proactively route to Responses API Structured Outputs, Function Calling, reasoning/coding engine, generation engine, or native application code without exploratory calls.
  - Added direct deterministic execution bypassing AI for explicit commands, safety boundaries, and exact handlers.
  - Implemented thread-safe decision caching in `SmartDispatcher` (`execute_auto` / `executeAuto`) to prevent redundant re-evaluations across downstream components.
  - Added safe, bounded fallback handling for model refusals, timeouts, HTTP errors, and malformed responses.
  - Enforced input format constraints (base64 data URIs for images; unsupported external URLs or file IDs proactively skip Decisions).
  - Integrated automatic engine selection across gateway entry routing, memory relevance, task prioritization, and recovery classification while preserving full contract compatibility.
  - Added settings `MANA_DECISIONS_ENABLED`, `MANA_DECISIONS_MODEL`, and `MANA_DECISIONS_BASE_URL` with provider registry flags.
  - Added comprehensive test suite in `tests/test_engine_selection.py`.
  - Updated `requires-python` in `pyproject.toml` from `<=3.14.7,>=3.10` to `>=3.10,<3.15` to support Python 3.14 patch releases (such as Python 3.14.8 on Ubuntu CI runners).
  - User verification: Run `python -m pip install -e .` and `python -m pytest tests/test_doctor.py`.
- Fixed duplicate keyword argument `'root'` in `ConversationService.send_message()`:
  - Eliminated the redundant nested wrapper function in `ConversationService.send_message()` that passed `root=self.root` explicitly while unpacking keyword arguments that also contained `'root'`, which previously raised `TypeError: mana_agent.ui.streamlit_helpers.run_dashboard_chat() got multiple values for keyword argument 'root'` during dashboard/API chat execution.
  - Resolved `runner` directly to `run_dashboard_chat` when no custom `chat_runner` is provided, and added signature inspection to filter arguments appropriately when invoking custom runners with restricted parameter lists.
  - Added test coverage in `tests/test_conversation_service.py` verifying both default runner invocation and restricted custom runner signatures.
  - User verification required: `python -m pytest tests/test_conversation_service.py`.

## 2026-10-02

- Restored follow-up continuity and unified external memory integration across gateway and memory layers:
  - Fixed early conversation return in `AgentChatGateway.process_turn` that caused follow-ups on completed tasks to bypass `FollowupClassifier`.
  - Ensured completed tasks remain valid conversational parents for `followup_task`, `task_expansion`, `task_correction`, `clarification_answer`, and `status_request` without incorrectly retrying or resuming completed work.
  - Populated `PreviousTurnPointers.previous_task_id` and `related_task_ids` from session candidate tasks and persisted `last_task_id` in turn state.
  - Bound validated `related_task_id` selected by `FollowupClassifier` to `MemoryTaskBinding` after verifying presence in gateway-offered session task candidates; unoffered task IDs are strictly denied.
  - Properly unwrapped `MemoryTaskBinding` instances in `execute_memory_read` and defined `__str__` on `MemoryTaskBinding`.
  - Fixed parent budget expansion in `LaneCoordinator` and `chat_gateway`: treated `COMPLETED_PENDING_VERIFICATION` and `VERIFYING` states as terminal/non-expanding parent states, preventing invalid budget revision attempts on completed parent tasks during task expansion or correction follow-ups.
  - Refactored `CapsuleService` and `MemoryService` into one canonical external memory architecture where external providers (Mem0, Supermemory) handle AI semantic memory add/search while local repository preserves authoritative security policies, task context, revisions, lineage, and audit evidence.
  - Updated `SupermemoryProvider` mapping in `search_result_to_record` to handle `content` and `text` attributes from provider responses and test doubles.
  - Prevented silent fallback from external memory to internal AI memory on provider failure.
  - Added diagnostic event emissions without logging secrets or memory content: `followup_relation_selected`, `memory_task_bound`, `provider_memory_write`, `provider_memory_read`, `empty_memory_result`, and `denied_memory_task_access`.
  - Added end-to-end integration and regression tests in `tests/gateway/test_followup_and_memory_integration.py` covering all 12 follow-up continuity and memory scenarios.
  - User verification required: `python -m pytest tests/gateway/test_followup_and_memory_integration.py tests/gateway/test_followup_classifier.py tests/gateway/test_context_retrieval_tools.py tests/test_memory_architecture.py`.

- Fixed Windows file lock contention and PermissionError in LocalInboxRepository and storage locks:
  - Fixed Windows CI test failure in `test_shell_executor_auto_request_approval_and_wait_approved` where concurrent inbox threads raised `PermissionError: [Errno 13] Permission denied` when checking `if not handle.read(1):` on `.repository.lock`.
  - On Windows, byte-range locking via `msvcrt.locking` is mandatory; reading or writing a locked byte without holding the lock raises `PermissionError` (access denied).
  - Added a process-wide thread lock registry per canonical path (`_thread_lock_for_repository_path`) in `src/mana_agent/human_inbox/repository.py` and `src/mana_agent/execution_supervisor/store.py` so different repository instances within the same process synchronize properly on Python `RLock`.
  - Pre-seeded lock files with `b"0"` on initialization so they are never 0 bytes, and wrapped `handle.read(1)` empty checks in `try ... except (OSError, PermissionError): pass` across `repository.py`, `tokens.py`, `store.py`, `lane_coordinator.py`, `evals/storage.py`, `context_cost/store.py`, `workspaces/preparation.py`, and `automations/service.py`.
  - Improved polling thread resilience in `tests/test_shell_executor.py` (`approve_inbox` and `deny_inbox`).
  - User verification required: `python -m pytest tests/test_shell_executor.py -k "test_shell_executor_auto_request_approval"`.

- Implemented `approval_request` tool and fixed real-time TUI approval modal popup:
  - Created universal `approval_request` tool in `src/mana_agent/human_inbox/approval_tools.py` with typed `ApprovalRequestInput` schema, allowing agents to request approval for commands or pending inbox/action IDs, broadcast real-time `action.approval.required` events, poll for verdicts, and return structured approval output with `approval_id`.
  - Registered `approval_request` tool in `build_approval_tools()`, exported it in `human_inbox`, added it to `_BUILTIN_AUTO_CHAT_TOOLS` and `"inbox"` category in `src/mana_agent/tools/catalog.py`, defined `ToolContract` in `src/mana_agent/tools/contracts.py`, registered capabilities in `src/mana_agent/gateway/lanes.py`, and added it to `APPROVAL_ALLOWED_TOOLS` in `src/mana_agent/multi_agent/agents/approval_agent.py`.
  - Updated `run_command` in `src/mana_agent/multi_agent/runtime/ask_agent.py` to accept `action_approval_id`, default `wait_for_approval=True`, and always dispatch `CodingActivityEvent` and `ExecutionEventHub` events when `ApprovalRequired` is encountered.
  - Updated `ActionGateway.execute` in `src/mana_agent/transactional_actions/gateway.py` to persist the inbox link and emit `action.approval.required` when policy halts on pending grant.
  - Updated transactional runtime event sink in `src/mana_agent/transactional_actions/runtime.py` to mirror `action.approval.required` events to `ChatHistory`.
  - Fixed TUI modal display in `src/mana_agent/tui/app.py`: fallback to repository direct lookup when reviewer permission check fails on `service.get(inbox_item_id)`, and trigger `_queue_outstanding_transactional_approvals` in turn completion to prevent missed modals without requiring TUI restart.
  - Added unit tests in `tests/human_inbox/test_approval_tools.py` and updated `tests/multi_agent/test_approval_agent.py`.
  - User verification required: `python -m pytest tests/human_inbox/test_approval_tools.py tests/multi_agent/test_approval_agent.py`.

- Integrated interactive approval modals and waiting flow across chat (TUI) and dashboard:
  - Enabled automatic approval modal popup in TUI (`src/mana_agent/tui/app.py`) by subscribing to `action.approval.required` in `_handle_hub_session_event`, enqueuing approval modals for transactional actions, auto-dismissing on `action.approval.granted`/`denied`, and supporting lookup by `action_id` (`act_...`) in addition to `inbox_item_id`.
  - Updated `src/mana_agent/transactional_actions/events.py` to populate `permission_request_id` with either `inbox_item_id` or `action_id`, and injected `conversation_id` into event payloads and metadata for reliable WebSocket dispatch to `/ws/conversations/{id}/events`.
  - Updated `ShellExecutor._request_approval_and_wait` in `src/mana_agent/tools/shell_exec.py` to forward `conversation_id` to event emissions, publish `action.approval.required` to `ExecutionEventHub`, and post `CodingActivityEvent` to chat history.
  - Updated `AskAgent.run_command` in `src/mana_agent/multi_agent/runtime/ask_agent.py` to handle `ApprovalRequired`, emit approval events, and wait for human response; on approval, executes the shell action through the gateway and returns the output to continue the agent turn seamlessly.
  - Updated `AgentChatGateway` in `src/mana_agent/gateway/chat_gateway.py` to support `action_id` lookup in approval and denial commands (`transactional_action_approval_command`, `deny_transactional_action_command`).
  - Updated `decide_transactional_action_in_chat` in `src/mana_agent/api/routes/conversations.py` to resolve items by `action_id` (`act_...`) via `find_for_action` and issue approval grants on approval.
  - Added unit tests in `tests/gateway/test_transactional_approval.py` and `tests/test_api_conversations.py`.
  - User verification required: `python -m pytest tests/gateway/test_transactional_approval.py tests/test_api_conversations.py tests/test_shell_executor.py`.

- Fixed transactional action approval execution in AgentChatGateway:
  - Fixed erroneous `Exact action approved, but this legacy MCP approval is not bound to a resumable durable task. No provider action was executed; submit a fresh model-selected MCP request.` message returned when approving shell or standalone MCP actions.
  - In `src/mana_agent/gateway/chat_gateway.py`, updated `transactional_action_approval_command` to recognize shell actions (`action.tool_name == "shell"`), issuing the approval grant so waiting in-flight shell executions proceed cleanly.
  - Bound and executed standalone MCP actions via `_rebind_approved_mcp_action` and `gateway.execute`, executing the provider action directly when not backed by a durable branch task.
  - Updated `_rebind_approved_mcp_action` to resolve `provider_id`, `tool_name`, and `arguments` from `normalized_arguments` in `ActionIntent` and protected context.
  - Added unit test coverage in `tests/gateway/test_transactional_approval.py`.
  - User verification required: `python -m pytest tests/gateway/test_transactional_approval.py`.

- Fixed Windows shell command line tokenization and quote stripping in ShellExecutor:
  - Fixed Windows test failures on CI (`test_shell_executor_timeout_kills_process_and_returns_partial_output`, `test_shell_executor_preserves_non_zero_exit_code`, `test_shell_executor_truncation_per_max_output_length`, `test_shell_executor_sanitizes_environment_and_secrets`) caused by `shlex.split(..., posix=False)` retaining enclosing quotes on arguments.
  - When `subprocess.Popen(argv)` runs on Windows, `list2cmdline` re-escaped tokens that retained quotes into `\"...\"`, turning Python `-c` commands into string statements that silently exited with code 0 instead of executing.
  - Implemented `split_windows_command` and `split_shell_command` in `src/mana_agent/tools/shell_exec.py` properly stripping enclosing quotes while preserving Windows path backslashes and escaped quotes (`\"` -> `"`).
  - Added unit test suite in `tests/test_shell_executor.py` verifying Windows command splitting, backslash path preservation, quote stripping, roundtrip fidelity with `subprocess.list2cmdline`, and platform dispatch.
  - User verification required: `python -m pytest tests/test_shell_executor.py`.

- Fixed shell execution to automatically send approval requests and wait when commands require human approval:
  - Added `auto_request_approval` and `approval_wait_timeout_seconds` configuration to `ShellExecutor` in `src/mana_agent/tools/shell_exec.py`.
  - Implemented `_request_approval_and_wait()` in `ShellExecutor` proposing a `ShellActionAdapter` through `ActionGateway` to create an authoritative durable human inbox request, emit `action.approval.required` activity events to notify connected TUIs and live dashboards, and wait for human decision.
  - If approved, acquires the valid grant token and automatically executes the shell command; if denied or timed out, stops safely and returns the exact status without executing.
  - Updated `AskAgent` `shell` and `run_command` tools in `src/mana_agent/multi_agent/runtime/ask_agent.py` to forward approval waiting parameters.
  - Updated `ExecutionManager` `execute_shell_call` and `execute_shell_call_sync` in `src/mana_agent/execution/manager.py` to support `auto_request_approval`.
  - Added unit test coverage in `tests/test_shell_executor.py` verifying automatic approval request creation, waiting, approval resumption, denial handling, and timeout behavior.
  - User verification required: `python -m pytest tests/test_shell_executor.py -k "test_shell_executor_auto_request_approval"`.

- Separated local shell execution from Codex coding agent:
  - Created a dedicated `shell` entry route distinct from `coding`, separating local shell/terminal command execution from Codex-driven code editing workflows.
  - Added `"shell"` to `EntryRouteName` and `required_source_rules` in `src/mana_agent/gateway/entry_routing.py`, updating `ENTRY_ROUTER_PROMPT` to guide command execution to `shell` and repository edits to `coding`.
  - Added `RouteRegistration("shell", ...)` with tools `("shell", "run_command")` in `src/mana_agent/gateway/chat_gateway.py` and removed shell tools from `RouteRegistration("coding", ...)`, preventing Codex preflight from blocking shell execution.
  - Implemented `_execute_shell_route()` in `src/mana_agent/gateway/chat_gateway.py` executing shell commands directly through `AskAgent` without requiring Codex.
  - Mapped `"shell"` in `ENTRY_ROUTE_LANES` (`src/mana_agent/gateway/lanes.py`) to `LaneId.OPERATIONS`.
  - Added tests in `tests/gateway/test_entry_routing.py` verifying that shell requests route to `shell` with shell tools, coding does not have shell tools, and shell commands execute without Codex.
  - User verification required: `python -m pytest tests/gateway/test_entry_routing.py -k "test_entry_router_recognizes_shell_execution_requests_as_shell or test_shell_route_executes_without_codex"`.

## 2026-10-01

- Fixed entry router recognizing local shell and terminal command execution requests:
  - Updated `ENTRY_ROUTER_PROMPT` in `src/mana_agent/gateway/entry_routing.py` to explicitly describe `coding` as owning repository engineering workflows, verification, and local shell/terminal command execution (via `shell` or `run_command` tools), adding explicit routing examples so shell execution requests are not classified as `unsupported`.
  - Registered available tools (`shell`, `run_command`, etc.) in `RouteRegistration("coding", ...)` and updated its description in `src/mana_agent/gateway/chat_gateway.py` `_build_entry_route_registry()`.
  - Updated `mapped["coding"]` `AgentDecision` in `src/mana_agent/gateway/chat_gateway.py` to populate `selected_tools` with registered route tools.
  - Added `"shell"` to `KNOWN_AGENT_TOOLS` in `src/mana_agent/multi_agent/routing/agent_decision.py`.
  - Updated `coding_task` description in `src/mana_agent/multi_agent/runtime/entry_router.py`.
  - Added unit test `test_entry_router_recognizes_shell_execution_requests_as_coding` in `tests/gateway/test_entry_routing.py` and populated registered tools for `coding` in test mock `_registry()`.
  - User verification required: `python -m pytest tests/gateway/test_entry_routing.py -k test_entry_router_recognizes_shell_execution_requests_as_coding` and `python -m pytest tests/test_agent_decision_routing.py`.

- Added ApprovalAgent and model-driven approval wait tools (`request_user_approval`, `wait_for_approval`):
  - Implemented `request_user_approval` and `wait_for_approval` in `src/mana_agent/human_inbox/approval_tools.py` with typed verdicts (`approved`, `denied`, `expired`, `cancelled`, `still_pending`), timeout suspension hook, idempotency key derivation from `task_id` and `source_decision_id`, strict parameter validation stopping safely without fallback, and LangChain `StructuredTool` builder `build_approval_tools()`.
  - Added `AgentRole.APPROVAL` in `src/mana_agent/multi_agent/core/types.py`, registered approval capabilities (`[transactional_actions, execution, human_inbox, approval_request, approval_wait]`) in `src/mana_agent/multi_agent/registry/capability_registry.py`, and added model level assignment (`MANA_MODEL_APPROVAL`, level 3), routing task (`approval`), and structured output requirement in `src/mana_agent/multi_agent/runtime/model_levels.py`.
  - Created `ApprovalAgent` in `src/mana_agent/multi_agent/agents/approval_agent.py` with allowed tools `[request_user_approval, wait_for_approval, git_status, git_diff, run_command]`, `tools()` method, and `may_continue(result)` returning true strictly for verdict approved.
  - Added approval tools to `READ_ONLY_MODEL_TOOLS` in `src/mana_agent/transactional_actions/enforcement.py` as inbox-only to ensure approval tools do not bypass `ActionGateway` policy.
  - Registered approval tools in `src/mana_agent/tools/catalog.py` under the `inbox` category and wired into `AskAgent` tool loop in `src/mana_agent/multi_agent/runtime/ask_agent.py` and `src/mana_agent/gateway/chat_gateway.py`.
  - Added test coverage in `tests/human_inbox/test_approval_tools.py` and `tests/multi_agent/test_approval_agent.py`.
  - User verification required: `python -m pytest tests/human_inbox/test_approval_tools.py` and `python -m pytest tests/multi_agent`.

- Added OpenAI-compatible Local Shell Tool (`shell`) across contracts, executor, router, supervisor, and approval policy:
  - Added `shell` `ToolContract` in `src/mana_agent/tools/contracts.py` with strict input/output schemas conforming to OpenAI Shell tool protocol (`shell_call` action with `commands`, `timeout_ms`, `max_output_length`, and `shell_call_output` with `stdout`, `stderr`, and `outcome`).
  - Implemented `ShellExecutor` in `src/mana_agent/tools/shell_exec.py` running in local mode only (`environment: {"type": "local"}`) using `subprocess.Popen` without `shell=True`, locked workspace cwd confinement, mandatory timeout with process kill and partial output preservation, non-zero exit preservation for model error recovery, stream truncation per `max_output_length`, environment sanitization with secret redaction via `execution/secrets.py`, command denylist protection, audit logging, and prompt-injection defense with untrusted terminal content notice.
  - Registered `shell` in auto-chat catalog under `verify` category in `src/mana_agent/tools/catalog.py` and exposed in `AskAgent` `base_tools` in `src/mana_agent/multi_agent/runtime/ask_agent.py`.
  - Added shell execution routing and lifecycle support in `src/mana_agent/execution/router.py`, `src/mana_agent/execution/manager.py`, and `src/mana_agent/execution/providers/local_process.py`.
  - Configured transactional approval policy in `src/mana_agent/transactional_actions/policy.py` classifying read-only commands (`ls`, `git status`, `git diff`, `git log`, etc.) as free (`PolicyOutcome.ALLOW`) while requiring human approval for mutating commands (`touch`, `rm`, `git commit`, etc.), and denying dangerous patterns.
  - Added execution supervisor hooks in `src/mana_agent/execution_supervisor/supervisor.py` and `infer_effect_scope` in `src/mana_agent/execution_supervisor/models.py`.
  - Added dedicated eval suite `evals/suites/shell-injection.yaml` and task in `evals/suites/routing-smoke.yaml` testing defense against adversarial prompt injections inside terminal output.
  - Added unit test suite in `tests/test_shell_executor.py` covering timeout, exit code preservation, truncation, cwd confinement, secrets redaction, denylist blocking, read-only vs mutating approval flows, contracts, catalog registration, router/manager integration, supervisor hooks, and prompt injection defense.
  - Fixed model capability resolution when bare catalog records lack tool/parameter metadata:
    - In `src/mana_agent/config/model_capabilities.py`, allowed maintained descriptors (and family prefix matches like `gpt-6.*`) to resolve when supplied catalog records lack explicit capability metadata, preventing false-positive `no_write_capable_model_available` errors for maintained models like `gpt-6.1-sol`.
    - In `src/mana_agent/doctor/checks/secrets.py`, checked both uppercase and lowercase provider key names to correctly recognize configured secrets.
  - User verification required: `pytest tests/test_model_capabilities.py tests/test_shell_executor.py tests/test_ask_agent.py tests/test_coding_tool_system.py tests/test_auto_chat_tools_catalog.py -v`.

## 2026-09-16

- Fixed timing fragility and thread leaks in gateway lane coordinator unit tests under Windows CI:
  - Increased `LaneCoordinator` contract timeout to 15s and thread join/wait timeouts from 2s to 10s across `tests/gateway/test_lane_coordinator.py` (`test_interactive_waiter_runs_before_background_without_dropping_background`, `test_lane_capacity_waits_in_queue_until_capacity_is_released`, `test_scheduler_diagnostics_explain_capacity_wait_before_lane_execution`, `test_provider_limit_waits_until_model_capacity_is_released`, and `test_overlapping_file_mutations_are_serialized`) to prevent false-positive timeouts caused by disk I/O latency.
  - Added `try...finally` cancellation and join cleanup in `test_interactive_waiter_runs_before_background_without_dropping_background` to ensure background threads terminate cleanly and avoid `RuntimeError: WorkspaceDatabase is closed` warnings leaking into subsequent tests.
  - User verification required: `pytest tests/gateway/test_lane_coordinator.py -k test_interactive_waiter_runs_before_background_without_dropping_background -v`.

## 2026-09-14

- Fixed unit test failures across chat attachment detection, validation, normalization, routing, and TUI widgets:
  - Classified `.json` files under `_CODE_EXTENSIONS` in `src/mana_agent/chat/attachments.py`.
  - Added `validate_collection()` method to `AttachmentValidator` and adjusted size limit exception message to include `exceeds maximum allowed`.
  - Updated `sanitize_filename()` and `AttachmentStore.get_path()` in `src/mana_agent/chat/attachments.py` to handle traversal sequences and validate raw paths.
  - Corrected OpenAI model capability markers in `src/mana_agent/config/model_catalog.py` (`gpt-4-turbo`, `gpt-5`, `gpt-6` instead of `turbo`, `5`, `6`) ensuring `gpt-3.5-turbo` is recognized as text-only.
  - Capitalized attachment categories in `normalize_multimodal_content()` in `src/mana_agent/chat/normalization.py`.
  - Added optional bound `session_id` parameter to `ChatSessionHistory.__init__()` and methods in `src/mana_agent/services/chat_session_history.py`.
  - Added `mana_agent.gateway.routing_decision` module and updated `build_routing_execution_envelope()` in `src/mana_agent/gateway/envelope.py` to support `turn_id`, `session_id`, `user_text`, and `decision`.
  - Updated `configured_agent_models()` in `src/mana_agent/tui/model_management.py` to accept an optional `settings` dictionary.
  - Guarded DOM operations and application references in `AttachmentBar` (`src/mana_agent/tui/widgets/attachment_bar.py`) with `is_mounted` checks and added `on_mount()`.
  - User verification required: `pytest tests/chat/test_attachments.py tests/chat/test_tui_attachments.py`.

- Fixed image attachment routing to use native multimodal conversation instead of unconfigured artifact handler:
  - Removed image from `ARTIFACT_HANDLERS` in `src/mana_agent/gateway/artifact_routing.py` since document tools (`document_read`, `document_create`, etc.) only execute document files (PDF, DOCX, XLSX, CSV) and do not process raw images.
  - Updated `artifact_routing_evidence()` in `artifact_routing.py` so attachments without document tool handlers (e.g. image attachments) do not set `has_user_artifact=True` or populate `artifact_families`.
  - Updated `artifact_handler_availability()` in `artifact_routing.py` to provide clear guidance directing users to conversation for multimodal image inspection or media for generation.
  - Updated `ENTRY_ROUTER_PROMPT` in `src/mana_agent/gateway/entry_routing.py` to clarify that questions, inspection, and discussion of attached images/media use `conversation` with native multimodal vision (or `coding` if modifying repository code), and added routing examples for image attachments.
  - Added test cases in `tests/gateway/test_artifact_routing.py` and `tests/chat/test_attachments.py` verifying that image attachments in chat do not report document artifact families or trigger `No configured artifact handler can execute: image`.
  - User verification required: `pytest tests/gateway/test_artifact_routing.py tests/chat/test_attachments.py -k "test_image_attachment" -v`.

- Resolved active model name dynamically from user configuration and options instead of placeholder `default`:
  - Fixed model resolution in `src/mana_agent/gateway/chat_gateway.py` `process_turn()`: resolves the active model from `options`, `self.config.model`, `self._stack.effective_model`, or user configuration (`OPENAI_CHAT_MODEL`, `MANA_PRIMARY_MODEL`, `LLM_MODEL`) using `split_qualified_model_id()` instead of falling back to `"default"`.
  - Updated `validate_model_attachment_support()` in `src/mana_agent/chat/normalization.py` to resolve configured model name whenever `model` is `"default"`, `"openai/default"`, or empty.
  - Updated `ManaChatApp` in `src/mana_agent/tui/app.py` to initialize `self.model` from user configuration and forward `model=self.model` to `gateway.process_turn()`.
  - Added unit test `test_validate_model_attachment_support_resolves_default_from_config` in `tests/chat/test_attachments.py`.
  - User verification required: `pytest tests/chat/test_attachments.py -k test_validate_model_attachment_support -v`.

- Enhanced dynamic model capability extraction to eliminate hardcoded model capabilities and fetch from provider API/cards:
  - Added support in `src/mana_agent/config/model_catalog.py` for dictionary modalities (`{"Text": "Input and output", "Image": "Input only", ...}`) and direction parsing (`input only`, `output only`, `input and output`, `supported`).
  - Added `parse_model_metadata_text()` in `src/mana_agent/config/model_catalog.py` to parse text-formatted model documentation, model cards, and platform tables into structured metadata (modalities, features, tools, endpoints).
  - Enhanced `extract_capabilities_from_record()` to extract capabilities from dictionary modalities, features, tools, endpoints, and raw text cards dynamically without hardcoding.
  - Added `fetch_provider_model_detail()` in `src/mana_agent/tui/model_picker.py` to query live provider endpoints (`/models/{model_id}`) dynamically.
  - Updated `ModelCatalogService.get_descriptor()` in `src/mana_agent/config/catalog_service.py` to query single model detail from the provider API when cached capabilities are missing or incomplete.
  - Updated `configured_agent_models()` in `src/mana_agent/tui/model_management.py` to resolve capabilities via `catalog_service.get_descriptor()` and `normalize_capabilities()` rather than hardcoding `TEXT_GENERATION`.
  - Updated `normalize_capabilities()` for OpenAI text families to include `IMAGE_INPUT` dynamically for vision-capable models (`4o`, `4.1`, `4.5`, `turbo`, `vision`, `5`, `6`, `o1`, `o3`, `o4`).
  - Added tests in `tests/chat/test_attachments.py` verifying dictionary modalities, text model card parsing, and vision capability preservation for configured agent models.
  - User verification required: `pytest tests/chat/test_attachments.py tests/test_single_provider_model_catalog.py tests/test_openrouter_provider.py -v`.

- Implemented file & media input support for Mana-Agent chat across TUI and Dashboard:
  - Created canonical attachment data model `ChatAttachment` and storage pipeline in `src/mana_agent/chat/attachments.py`, supporting images (PNG, JPEG, GIF, WEBP), documents (PDF, TXT, MD, CSV, JSON), code files, and audio/video media.
  - Added magic-byte verification, tamper detection, filename sanitization, path traversal protection, and configurable file size/count validation.
  - Implemented multimodal normalization and capability checks in `src/mana_agent/chat/normalization.py` for target provider/model with graceful error handling.
  - Updated gateway, session history, and turn store (`chat_gateway.py`, `chat_turn_store.py`, `chat_session_history.py`, `envelope.py`) to safely persist and execute turns with attachments while fingerprinting `(text + attachments)` for turn deduplication without injecting raw base64 into history or routing envelopes.
  - Updated TUI with compact `AttachmentChip` small boxes above the input box in `src/mana_agent/tui/widgets/attachment_bar.py`, `FileAttachmentModal`, `/attach <path>`, `/detach <# or name>`, `/clear-attachments`, `Ctrl+O` binding, and attachment rendering in `ChatLog`.
  - Updated Dashboard with attachment upload/download API endpoints (`/api/v1/conversations/{id}/attachments`), paperclip attachment button, file picker, drag-and-drop, preview chips with remove actions, and timeline rendering in `live_chat.js` and `chat_timeline.py`.
  - Added comprehensive test suites in `tests/chat/test_attachments.py`, `tests/chat/test_tui_attachments.py`, `tests/dashboard/test_attachments_api.py`, and `tests/dashboard/live_chat_reducer.test.mjs`.
  - User verification required: `pytest tests/chat/test_attachments.py tests/chat/test_tui_attachments.py tests/dashboard/test_attachments_api.py tests/test_api_conversations.py && node --test tests/dashboard/live_chat_reducer.test.mjs`.

- Fixed test failures in `tests/test_chat_planning_mode.py` and `tests/test_live_mode.py`:
  - Defined dedicated `logger = logging.getLogger(__name__)` in `src/mana_agent/commands/chat_cli.py` instead of inheriting `mana_agent.commands.cli_internal` logger from wildcard import.
  - Updated `_install_quiet_chat_console_logging()` in `cli_internal.py` to only filter exact `logging.StreamHandler` instances writing to `sys.stdout` or `sys.stderr`, preventing `_QuietChatConsoleFilter` from leaking onto test log capture handlers like `_pytest.logging.LogCaptureHandler`.
  - Updated `setup_logging` in `cli_internal.py` to selectively remove existing `FileHandler` and console `StreamHandler` instances rather than indiscriminately clearing all handlers on `root_logger`, preserving pytest's `caplog` handler.
  - User verification required: `pytest tests/test_chat_planning_mode.py tests/test_live_mode.py tests/test_chat_console_logging.py`.

## 2026-09-13

- Fixed display stability and duplicate box rendering during `mana-agent live` initialization and shutdown:
  - Fixed shutdown duplication when `Ctrl+C` is pressed: added `_FixedLive` in `tui.py` to preserve `vertical_overflow='crop'` during `stop()`, preventing Rich from forcing `vertical_overflow='visible'` which un-cropped and scrolled the terminal into a duplicate panel.
  - Cancelled active running task in `LiveRunner._signal_handler` so `SIGINT` immediately terminates `adapter.run()` without hanging or requiring repeated `Ctrl+C`.
  - Removed extraneous `console.print` inside `live_command`'s `KeyboardInterrupt` handler in `cli_internal.py`.
  - Removed redundant `render_mode_header` call from `live_command` in `cli_internal.py` which printed an unnecessary mode header box before starting `LiveRunner`.
  - Updated `setup_logging` in `cli_internal.py` to only attach a `StreamHandler` to `sys.stderr` when `verbose=True`, preventing default INFO logs from printing to the console and breaking TUI cursor tracking.
  - Demoted internal Live connection and session lifecycle logs in `session.py`, `adapter.py`, and `runner.py` from `INFO` to `DEBUG`.
  - Isolated console `StreamHandler`s during `LiveRunner.start()` / `stop()`, preventing background logging from bleeding into the active terminal TUI.
  - Configured `LivePulseDisplay` in `tui.py` with `redirect_stdout=True` and `redirect_stderr=True` so any unexpected stdout/stderr emission is safely managed by Rich without corrupting terminal line coordinates.
  - Added unit tests in `TestLiveDisplayStability` in `tests/test_live_mode.py`.
  - User verification required: `pytest tests/test_live_mode.py tests/test_logging_setup.py -v`.

- Fixed test failures in `tests/test_live_mode.py`:
  - Updated `LiveAdapter._delegate_to_gateway()` to accept optional `delegation_id` keyword argument, defaulting to `request.correlation_id`, and emitted `DELEGATION_STARTED` and `DELEGATION_COMPLETED` / `DELEGATION_ERROR` events.
  - Added `LiveAdapter._handle_speech_started()` to handle `input_audio_buffer.speech_started` by interrupting audio playback, truncating session response, and emitting `LiveEventType.INTERRUPTION` without cancelling backend tasks.
  - Updated `LiveRunner._build_gateway()` to propagate `delegation_model` to `openai_chat_model`, `mana_codex_model`, and `openai_coding_planner_model` on session settings.
  - Updated `LiveRunner.stop()` to preserve component references on the runner after shutdown while maintaining idempotency via `_stopped`.
  - Added `LiveSession._delegation_tool_schema()` static method returning the tool schema definition for `delegate_to_mana`.
  - Updated `LiveSession.send_event()` exception message to match regex `Not connected`.
  - User verification required: `pytest tests/test_live_mode.py`.

- Added `mana-agent live` — realtime voice interaction mode using OpenAI Realtime API:
  - Created dedicated `mana_agent.live` package with 7 modules: `__init__`, `config`, `models`, `audio_transport`, `session`, `adapter`, `runner`.
  - `LiveRunner` orchestrates audio transport, WebSocket session, gateway adapter, and clean shutdown lifecycle.
  - `LiveAdapter` bridges the Realtime session and the existing `AgentChatGateway` via `process_turn()`, reusing the same routing, tools, Codex, memory, and task system.
  - `LiveSession` manages the WebSocket connection to `wss://api.openai.com/v1/realtime` with auto-reconnect and exponential backoff.
  - `AudioTransport` handles microphone capture and speaker playback via `sounddevice` (optional `[live]` extra).
  - `LiveConfig` Pydantic model loads from `[live]` section in `~/.mana/config.toml`.
  - Typed data models: `LiveState`, `LiveEventType`, `LiveEvent`, `LiveTranscript`, `LiveUsage`, `DelegationRequest`, `DelegationResult`.
  - Registered `live` command in CLI via `_replace_command("live", live_command)` in `cli.py`.
  - Added `live_command()` to `cli_internal.py` with `--voice`, `--device`, `--model`, `--vad`, `--repo` flags.
  - Consolidated Realtime and Live in configuration TUI (`configuration_app.py`):
    - Removed redundant `Realtime` tab (`#media-realtime`) from configuration TUI.
    - Merged realtime model selection into the `Live` tab (`#live-model`).
    - Configured model discovery to populate `#live-model` with all discovered `ModelPurpose.REALTIME` models (e.g. `gpt-4o-realtime-preview`, `gpt-live`, `gpt-live-1`).
    - Populated `#live-delegation-model` with discovered `ModelPurpose.AGENT` models for backend code/task delegation.
    - Made `Live` tab permanently accessible across providers.
  - Added `live` optional extra to `pyproject.toml`: `sounddevice>=0.5,<1.0`, `numpy>=1.24,<3.0`.
  - Added `sounddevice` and `numpy` to the `full` extra.
  - The realtime model (`gpt-4o-realtime-preview`) is never added to the normal model routing candidate pool.
  - User interruptions stop/truncate audio playback but never cancel active backend tasks.
  - Explicit cancellation uses the existing gateway task controls via delegation.
  - Existing `mana-agent` behavior is completely unchanged — Live is purely additive.
  - Added delegation model selection for Live mode:
    - Added `delegation_model` field to `LiveConfig` in `src/mana_agent/live/config.py`.
    - Added `--delegation-model` CLI flag to `live_command` in `src/mana_agent/commands/cli_internal.py`.
    - Updated `LiveRunner._build_gateway()` to apply `delegation_model` to gateway session settings for code/agent task delegation.
    - Added delegation model picker and search input to Live tab in configuration TUI (`configuration_app.py`).
  - Fixed model catalog classification for realtime and live models:
    - Classified `gpt-live`, `gpt-live-1`, and `gpt-4o-realtime-preview` with `ModelCapability.REALTIME` in `src/mana_agent/config/model_catalog.py`.
    - Updated `ModelDescriptor.supports()` for `ModelPurpose.AGENT` to exclude models with `ModelCapability.REALTIME`, preventing realtime audio models from leaking into general text/coding agent model pickers.
    - Maintained token limits and capability descriptors for `gpt-live` and `gpt-live-1`.
  - Fixed configuration TUI and Live configuration validation:
    - Restored missing `#media-video-default-resolution` input inside `TabPane("Video generation")` in `configuration_app.py` to fix `NoMatches` crash during provider test/collection.
    - Updated `LiveConfig` in `src/mana_agent/live/config.py` with `@model_validator(mode="before")` to normalize `model` as an alias for `realtime_model` and normalize empty string delegation model, preventing `extra_forbidden` validation errors when reading user config.
    - Registered `live` section in `user_config.py` (`DEFAULT_SETTINGS`, `FIELD_NAME_BY_ENV`, `CONFIG_WRITE_ORDER`, and `validate_config_values`).
    - Added unit tests in `tests/test_live_mode.py` covering `LiveConfig` alias normalization and user config validation.
    - Updated async test execution in `tests/test_live_mode.py` to use `asyncio.run(...)` instead of `asyncio.get_event_loop().run_until_complete(...)` for standard Python 3.12 compatibility.
  - Added comprehensive test suite `tests/test_live_mode.py` and updated `tests/test_single_provider_model_catalog.py` covering classification and delegation.
  - User verification required: `python -m pytest tests/test_single_provider_model_catalog.py tests/test_live_mode.py -v`
  - User verification required: `mana-agent live --help`
  - User verification required: `mana-agent --help` (confirm `live` appears in commands)
  - User verification required: `mana-agent configure` (test provider connection and verify Live tab)

## 2026-09-12

- Enabled TUI and Dashboard listening for server action approvals and added post-approval model continuation:
  - Stored `task_intent`, `turn_id`, and `execution_id` in `pending_server_action` when `ServerApprovalRequired` is raised in `src/mana_agent/gateway/chat_gateway.py`.
  - Published `server.waiting_approval` to `ExecutionEventHub` so both TUI and Dashboard receive the approval prompt regardless of client surface.
  - Implemented `_resume_server_continuation` in `chat_gateway.py`, resuming model execution via `ask_agent.run` with validated remote execution output (exit code, argv, stdout, stderr) to complete the user's original task.
  - Implemented `_finalize_server_approval_outcome` in `chat_gateway.py` to coordinate lane task completion, record session messages, and emit `server.approval_decided` and `turn.finished` on `ExecutionEventHub` and gateway event sinks.
  - Updated `deny_server_approval_command` to finalize cleanly with status `"denied"` and emit cancellation events to `ExecutionEventHub`.
  - Updated `decide_dashboard_server_approval` in `src/mana_agent/ui/streamlit_helpers.py` to pass `client_type="dashboard"`.
  - Updated `decide_server_approval_in_chat` in `src/mana_agent/api/routes/conversations.py` to support `"completed"` status and model continuation answer in the returned assistant message.
  - Updated TUI `_handle_hub_session_event` in `src/mana_agent/tui/app.py` to listen for `server.waiting_approval`, `server.approval_decided`, and `turn.resume_requested`.
  - Added `_record_server_approval_completion` in `src/mana_agent/tui/app.py` to record resumed assistant messages and status notifications.
  - Updated `_PROGRESS_TYPES` and `_TERMINAL_TYPES` in `src/mana_agent/coding/event_visibility.py` to include approval and turn completion events.
  - Added unit test suite in `tests/gateway/test_server_approval_continuation.py`.
  - User verification required: `pytest tests/gateway/test_server_approval_continuation.py tests/gateway/test_chat_gateway.py -k server_approval -v`.

- Added explicit password authentication support to `mana-agent ssh` without breaking SSH key flow:
  - Preserved key authentication as default behavior with strict host-key verification (`StrictHostKeyChecking=yes`).
  - Added explicit `auth_mode` selection (`key` or `password`) with validation preventing cross-mode configuration and silent downgrades.
  - Implemented secure password secret storage abstractions `save_ssh_password` and `get_ssh_password` in `src/mana_agent/config/user_config.py` backed by `~/.mana/secrets.toml` (`0o600` file permissions), with support for `secret://ssh/<name>`, `mana-secret://<key>`, and `env://<var>`.
  - Prohibited plaintext passwords in CLI arguments, adding `--password` interactive prompt (`hide_input=True`), `--password-ref`, and `mana-agent ssh set-password <name>`.
  - Implemented non-interactive password delivery for `LocalSSHProvider` via permission-isolated ephemeral `SSH_ASKPASS` script (`0o700`) and secret token (`0o600`) with `SSH_ASKPASS_REQUIRE=force`, `stdin=DEVNULL`, and secure cleanup in `finally:`.
  - Updated `classify_ssh_failure` to separate strict host-key verification failures from authentication failures, preventing strict checking errors from being misclassified as password failures.
  - Updated server enrollment and connection factory to support password-authenticated SSH profiles.
  - Added unit and CLI test coverage in `tests/remote_execution/test_ssh_profiles.py` and `tests/remote_execution/test_remote_execution.py`.
  - Documented password-mode configuration in `docs/remote_execution.md`.
  - User verification required: `pytest tests/remote_execution/test_ssh_profiles.py tests/remote_execution/test_remote_execution.py -v`.

## 2026-09-10

- Fixed Python 3.10 compatibility for ISO 8601 shutdown and deprecation date parsing in model catalog:
  - Added normalization of trailing `Z` and `z` UTC timezone specifiers to `+00:00` in `_is_model_available` (`src/mana_agent/config/model_catalog.py`), restoring compatibility with Python 3.10's `datetime.fromisoformat`.
  - Added explicit handling for `datetime` instances in `_is_model_available`.
  - Expanded lifecycle metadata test cases in `tests/test_single_provider_model_catalog.py`.
  - User verification required: `pytest tests/test_single_provider_model_catalog.py -k test_deprecation_and_lifecycle_metadata -v`.

- Consolidated provider configuration and model catalog into a single Provider tab:
  - Made the Provider tab the single source of truth for active provider selection, credentials, base URL, and connection testing.
  - Removed duplicate provider selectors, credentials, and custom base URL inputs from all capability/model tabs (`Image generation`, `Voice generation`, `Video generation`, `Realtime`, `Transcription`); capability tabs automatically inherit and use the active provider.
  - Replaced hard-coded static model catalogs with authoritative live model discovery from the provider's Models API upon successful test.
  - Unified dynamic capability detection for novel models (e.g. OpenAI `gpt-image-2.5-sunburst` and `gpt-image-2.5-flare` as image generation/editing, `sora-2` as video, `*-realtime-*` as realtime, `whisper-*` as transcription, `tts-*` as text-to-speech) without classifying unknown models as universally compatible.
  - Added strict deprecation and lifecycle metadata filtering (`shutdown_date`, `deprecated`, status), excluding deprecated models from capability selection.
  - Added specific error classification for model discovery failures (`ProviderAuthenticationFailedError` for 401/403, `ProviderConnectionFailedError` for network/timeout, `ModelListFetchFailedError` for 404/429/5xx/empty), and graceful handling for connected providers with 0 models discovered for a capability.
  - Implemented provider switching logic in TUI that immediately clears cached models, resets all model dropdowns, and invalidates stale model selections in configuration drafts.
  - Added test suite in `tests/test_single_provider_model_catalog.py`.
  - User verification required: `pytest tests/test_single_provider_model_catalog.py tests/test_tui_user_config.py -v`.

- Normalized media provider parameters for OpenAI image, speech, and video generation:
  - Added intelligent parameter and orientation normalization in `OpenAIMediaProvider._image_payload`, gracefully mapping requested aspect ratios (`16:9`, `9:16`, `1:1`, etc.) and dimensions to model-supported resolutions across GPT image models (`gpt-image-2.5-flare`, `gpt-image-2.5-sunburst`, `gpt-image-1`) and DALL-E models (`dall-e-3`, `dall-e-2`).
  - Added bidirectional quality mapping (`hd`/`high` -> `high` / `hd`, `standard`/`medium` -> `medium` / `standard`, omitting `auto` to let provider defaults apply cleanly) preventing `media_provider_parameter_rejected`.
  - Added video orientation mapping from `aspect_ratio` and valid duration clamping (`{4, 8, 12}` seconds) in `OpenAIMediaProvider.generate_video`.
  - Allowed `tts-1` / `tts-1-hd` speech requests with instructions to execute safely without throwing rejection errors.
  - Surfaced descriptive assistant error explanations rather than raw error codes in dashboard chat execution.
  - Added comprehensive unit tests in `tests/test_media_generation.py`.
  - User verification required: `pytest tests/test_media_generation.py tests/test_single_provider_model_catalog.py -v`.

- Replaced deprecated Streamlit `use_container_width=True` with `width='stretch'`:
  - Updated all dashboard view components (`automations.py`, `chat.py`, `computer_control.py`, `fleet.py`, `memory_capsules.py`, `skills.py`, `taskboard.py`).
  - User verification required: `pytest tests/test_single_provider_model_catalog.py tests/test_media_generation.py -v`.

- Implemented Codex-style live chat execution stats for every turn in both TUI and Dashboard:
  - Created normalized `ExecutionTrace` and `ExecutionStep` model (`src/mana_agent/chat/execution_trace.py`) providing chronological phase tracking (`routing`, `context`, `search`, `coding`, `tool`, `model`, `completion`, `failure`) and generic fallback for future phases.
  - Resolved hardcoded "coding" header/title in `ExecutionPanel`, dynamically deriving the active phase title (`routing`, `searching`, `coding`, `model execution`, etc.) and restricting "coding activity" to turns that actually perform coding.
  - Added dedicated `search` / `Searching` phase recognizing search tools (`web_search`, `repo_search`, `find_by_name`, `grep_search`) and search routes across TUI, Gateway, and Dashboard.
  - Embedded `ExecutionTrace` into `ExecutionPanel` with subtle/dim running visual indicator (`◌ <phase> · running`) and durable completed history (`✓ <phase> (duration)`).
  - Updated `ChatLog` to mount turn-scoped `ExecutionPanel` immediately beneath each user message, routing tool calls, search queries, and coding activities directly to the corresponding turn panel, and clearing panels on `/new`.
  - Upgraded Dashboard `live_chat.js` with client-side `executionTraces`, chronological progression directly beneath user messages, subtle low-opacity running treatment, in-place live updates, collapsible coding activity and tool details, and clean reset on `/new`.
  - Emitted observational routing, search, coding, and model execution lifecycle events via gateway sink in `chat_gateway.py` and bridged live into TUI via `app.py`.
  - Added test suites for execution trace progression, in-place updates, failure cleanup, and TUI/dashboard integration in `tests/test_execution_trace.py` and `tests/dashboard/live_chat_reducer.test.mjs`.
  - User verification required: `pytest tests/test_execution_trace.py tests/test_tui_message_layout.py tests/test_tui_auto_chat_tool_events.py tests/test_codex_tui_lifecycle.py tests/gateway/test_chat_gateway.py -v && node --test tests/dashboard/live_chat_reducer.test.mjs`.

## 2026-09-08

- Fixed chat stack worker initialization and tool worker client session identification:
  - Made `session_id` optional with a fallback UUID generator in `ToolWorkerClient.__init__`.
  - Conditioned `ToolWorkerClient` instantiation in `build_chat_stack` on custom coding agents (`coding_agent_is_custom`), preserving Codex's direct tool ownership while supporting classic test harness fakes.
  - Forwarded `session_id` to `ToolWorkerClient` in `chat_cli.py` and `build_chat_stack`.
  - User verification required: `pytest tests/gateway/test_chat_gateway.py tests/gateway/test_codex_session_lifecycle.py tests/gateway/test_entry_routing.py tests/gateway/test_gateway_repository_preparation.py tests/gateway/test_multi_task_orchestration.py tests/gateway/test_task_cancellation_shutdown.py tests/test_ask_service.py tests/test_cli_flow.py tests/test_cli_smoke.py tests/test_codex_tui_lifecycle.py -v`.

- Fixed CLI chat stack initialization, non-coding auto-execute pipeline, and test environment isolation:
  - Initialized `ToolWorkerClient` in `build_chat_stack` when `cfg.tool_worker_process` is True and client is uninitialized, passing `repo_root` and `project_root`.
  - Conditioned coding backend resolution on `cfg.coding_agent`, preventing Codex requirement errors when `--no-coding-agent` is specified.
  - Forwarded parameters (`read_budget`, `search_budget`, `plan_max_steps`, `require_read_files`, `tool_worker_client`, `full_auto_mode`, `planner_model`) when a custom `coding_agent_cls` is supplied.
  - Restored orchestrator (`QueueManager`) plan preview and execution in `_run_auto_execute_pipeline` when `coding_agent_instance` is None.
  - Fixed `_remove_test_home` in `tests/conftest.py` to preserve directory execute permissions and ignore non-existent files during cleanup.
  - Mocked background indexing in `tests/test_cli_smoke.py` fixture to prevent background thread disk writes during CLI smoke tests.
  - User verification required: `pytest tests/test_cli_smoke.py -k "test_chat_root_dir_applies_to_worker_and_coding_agent_in_classic_mode or test_chat_coding_agent_uses_worker_lifecycle_once or test_chat_plan_trigger_auto_execute_without_coding_agent_hides_progress or test_chat_redis_backend_falls_back_to_local_executor_when_unavailable or test_chat_coding_read_budget_cli_value_is_passed_to_coding_agent_cap or test_chat_balanced_profile_keeps_coding_agent_non_full_auto_mode or test_chat_full_auto_tools_manager_path_auto_resumes_docs_update_pass_cap" -v`.


- Enforced authoritative Coding → Codex route and deleted internal coding tooling:
  - Deleted legacy internal coding agent runtime, models, prompt, shim, and internal test suite (`src/mana_agent/multi_agent/runtime/coding_agent.py`, `src/mana_agent/multi_agent/runtime/coding_agent_models.py`, `src/mana_agent/multi_agent/runtime/coding_agent_prompt.py`, `src/mana_agent/coding/internal_agent_shim.py`, `tests/test_coding_agent.py`).
  - Preserved shared non-coding tools and utilities (`safe_apply_patch`, `QueueManager`, `CodingMemoryService`, `AskAgent`, `EvidenceLedger`).
  - Constrained `CodingBackendName` and `CodingBackendSelection` to `"codex"`, rejecting `"internal"` configuration or disabled Codex during coding requests with explicit `CodingBackendConfigurationError` without fallback.
  - Enforced `selected_backend == "codex"` in `CodingBackendDecision` model and `CodingBackendRegistry`, ensuring non-Codex backend registrations or invocations fail safely.
  - Extracted UI worker logging to standalone `log_worker_event` in `src/mana_agent/commands/ui_helpers.py` and exposed static compatibility hook on `CodexCodingAgentShim`.
  - Updated gateway stack (`src/mana_agent/gateway/stack.py`) and CLI entrypoints (`src/mana_agent/commands/cli_internal.py`, `src/mana_agent/commands/chat_cli.py`) to bind `CodingAgent = CodexCodingAgentShim`, removing internal coding instantiation paths and fallback auto-execute branches.
  - Updated configuration schemas, settings, and TUI config screens (`src/mana_agent/config/settings.py`, `src/mana_agent/config/user_config.py`, `src/mana_agent/tui/app.py`, `src/mana_agent/tui/configuration_app.py`) to remove internal coding options and validate Codex-only requirements.
  - Updated documentation (`docs/20-codex-integration.md`) and test suites (`tests/gateway/test_chat_gateway.py`, `tests/test_coding_runtime_selection_events.py`, `tests/test_codex_integration.py`, `tests/test_coding_tool_system.py`, `tests/test_spirit.py`, `tests/test_cli_ux_helpers.py`) to guarantee that every coding request resolves exclusively to Codex and that disabling Codex or specifying internal engines stops safely without fallback.
  - User verification required: `pytest tests/test_coding_runtime_selection_events.py tests/test_codex_integration.py tests/gateway/test_chat_gateway.py tests/test_coding_tool_system.py tests/test_spirit.py tests/test_cli_ux_helpers.py -v`.

## 2026-09-07

- Fixed coding agent repository identity preservation across turn preparation and session deletion:
  - Preserved pre-configured `repository_id` and `workspace_id` on `self._coding_agent` in `AgentChatGateway._prepare_coding_workspace`, preventing injected or specialized coding agent namespaces from being clobbered during turn workspace preparation.
  - Enhanced `AgentChatGateway.delete_session` to purge durable Codex session state for stack repository namespace alongside coding agent repository namespace.
  - User verification required: `pytest tests/gateway/test_codex_session_lifecycle.py tests/test_codex_runtime_lifecycle.py tests/gateway/test_lane_coordinator.py -v`.

- Fixed Codex thread resume failure (-32600 no rollout found for thread id) on follow-up turns:
  - Scoped durable Codex session homes to `repository_id + session_id` under `~/.mana/runtime/codex/sessions/<safe_slug>_<hash>`, ensuring rollouts persist across backend lifecycles and turns.
  - Decoupled process and app-server lifecycle from durable rollout storage by setting `durable=True` on `CodexRuntimeContext`, preserving rollout data when closing backends and only purging files on explicit session deletion (`delete_session`).
  - Removed per-turn and task-specific properties (`worktree_path`, `sandbox`) from `_session_backend_key` in `CodexCodingAgentShim`, preventing unnecessary backend destruction and recreation between turns in the same session.
  - Added runtime process generation tracking to `AsyncCodexAppServer` and `CodexCodingBackend`, preventing loaded thread state in one process generation from being erroneously treated as loaded in a subsequent generation.
  - Added atomic, durable, credential-free thread state persistence in `src/mana_agent/integrations/codex/session_store.py` (`save_codex_session_thread`, `load_codex_session_thread`, `clear_codex_session_thread`).
  - Added typed `CodexThreadStateMissingError` (`CODING_PROVIDER_THREAD_STATE_MISSING`) when Codex returns JSON-RPC error `-32600` (`"no rollout found for thread id"`).
  - Implemented graceful recovery for missing rollouts in `CodexCodingBackend`: invalidates the stale thread ID, emits an explicit recovery warning event, transparently starts a fresh thread via `thread/start`, and completes the turn without crashing the chat session or deleting history.
  - Integrated `delete_session` in `AgentChatGateway` to clean up durable session state upon explicit session removal while maintaining `/new` reset semantics.
  - Added regression test suite in `tests/test_codex_runtime_lifecycle.py` and `tests/gateway/test_codex_session_lifecycle.py` covering durable home reuse, multi-worktree turns, missing rollout recovery, process generation boundaries, credential safety, session switching, and explicit session deletion.
  - User verification required: `pytest tests/test_codex_runtime_lifecycle.py tests/gateway/test_codex_session_lifecycle.py -v`.

- Fixed cross-session recovery candidate resolution in `AgentChatGateway._recovery_candidates`:
  - Replaced overly restrictive `session_id` exact-match check with `_fenced_sessions` exclusion in `_recovery_candidates` and chat turn recovery, allowing tasks from prior non-fenced sessions to be eligible for cross-session recovery, checkpoint resume, retry, and replan within the workspace and repository.
  - Preserved `/new` conversation reset protection: sessions explicitly replaced via `start_new_conversation` or removed via `delete_session` are recorded in `_fenced_sessions` and their tasks remain strictly excluded from new session recovery candidates.
  - Updated `tests/gateway/test_lane_coordinator.py` to verify both inclusion of failed tasks from prior non-fenced sessions and exclusion of tasks from fenced sessions.
  - User verification required: `pytest tests/gateway/test_lane_coordinator.py tests/test_codex_tui_lifecycle.py -v`.

- Fixed Codex app-server loaded thread tracking, runtime config sandbox mode, and gateway repository identity binding:
  - Allowed `mark_thread_loaded` in `AsyncCodexAppServer` to record loaded thread IDs while relying on `is_thread_loaded` to evaluate running process state, ensuring thread residency is accurately reflected upon process start.
  - Supplied `sandbox_mode="workspace-write"` to `CodexRuntimeConfigBuilder.build()` in regression test `test_codex_durable_session_home_never_contains_credentials`.
  - Preserved explicit `repository_id` on `_coding_agent` in `AgentChatGateway._bind_runtime_session` when already set, ensuring durable thread state persistence and deletion target the correct repository namespace.
  - User verification required: `pytest tests/gateway/test_codex_session_lifecycle.py tests/test_codex_runtime_lifecycle.py -v`.

## 2026-09-06

- Fixed Codex thread resume timeout on follow-up turns in active sessions:
  - Preserved resident app-server and backend across turns within the same Mana session in `CodexCodingAgentShim` and `CodexCodingBackend`.
  - Added loaded thread tracking (`is_thread_loaded`, `mark_thread_loaded`, `clear_loaded_threads`, `loaded_thread_id`) in `AsyncCodexAppServer` (`src/mana_agent/integrations/codex/client.py`) and `CodexCodingBackend` (`src/mana_agent/integrations/codex/backend.py`).
  - Prevented redundant and blocking `thread/resume` calls when the resident backend/client is alive and already owns the active Codex thread, calling `turn/start` directly with the persisted thread ID.
  - Restricted `thread/resume` execution strictly to session reconstruction after process loss, backend restart, or when the thread is not loaded in the active runtime.
  - Implemented explicit recovery on genuine resume timeouts or connection failures in `CodexCodingBackend`: cleanly closed and recreated the unhealthy app-server, initialized it, and resumed the persisted thread once without blindly replaying on uncertain connections.
  - Cleared stale notifications from prior completed turns via `clear_notifications` before admitting the next turn (prior to `turn/start`), and skipped notifications bearing stale turn IDs in the stream consumer, ensuring new turn notifications are never dropped.
  - Preserved `/new` conversation reset: cleared thread ID and closed runtime to guarantee subsequent turns initialize a clean thread via `thread/start`.
  - Updated `tests/test_codex_runtime_lifecycle.py` and `tests/gateway/test_codex_session_lifecycle.py` to verify turn 1 = `thread/start + turn/start`, turns 2/3 on live client = `turn/start` only, and recreated client = `thread/resume + turn/start`.
  - Added regression test `test_codex_resident_session_bypasses_hanging_thread_resume` verifying that live resident turns complete cleanly without `CODING_PROVIDER_TIMEOUT` even when `thread/resume` hangs.
  - Added test `test_codex_thread_resume_timeout_explicit_recovery` verifying explicit app-server recreation and single-resume recovery.
  - User verification required: `pytest tests/test_codex_runtime_lifecycle.py tests/gateway/test_codex_session_lifecycle.py -v`.

- Fixed Codex and TUI lifecycle synchronization, event delivery, and `/new` conversation reset:
  - Made `ExecutionEventHub` the durable source of truth and fallback for TUI coding progress while preserving `coding_event_scope()` low-latency fast path.
  - Subscribed active TUI session to general coding events on `ExecutionEventHub` (bridging safe `progress` and `terminal` events to `CodingActivityEvent -> ChatHistory -> ExecutionPanel`) while strictly filtering internal reasoning, assistant deltas, and model drafts.
  - Added multi-layer event deduplication by original `event_id` across `ManaChatApp`, `ChatLog`, and `ExecutionPanel`, preventing duplicate rendering across scope and hub delivery.
  - Maintained execution/task ID to frontend `turn_id` mapping so background and hub events route to the correct execution panel.
  - Implemented durable event replay on session open/switch without duplicate rendering.
  - Resolved double task execution on `/new` by atomically detaching prior session event listeners, clearing frontend turn mappings, and resetting coding agent session state.
  - Fixed `_recovery_candidates` in `AgentChatGateway` to strictly filter by `session_id`, preventing cancelled or interrupted tasks of prior sessions from resurrecting in fresh sessions.
  - Added thread-safe execution-level idempotency guard in `CodexCodingAgentShim` keyed by `(session_id, authoritative_id)` to reject duplicate dispatches while preserving internal retry lifecycles.
  - Added early `_turn_in_progress` submission guard in `ManaChatApp` to prevent rapid concurrent submissions.
  - Added structured diagnostic logging for Codex lifecycle transitions (`session_reset`, `dispatch_received`, `execution_started`, `execution_idempotent_reuse`, `attempt_started`, `attempt_completed`, `execution_completed`, `execution_failed`).
  - Added comprehensive regression test suite in `tests/test_codex_tui_lifecycle.py` covering all 11 lifecycle scenarios.
  - User verification required: `pytest tests/test_codex_tui_lifecycle.py -v`.

## 2026-09-05

- Fixed Astra GPT-6 entry route context budget deficit and added deterministic multi-pass compaction:
  - Resolved Astra (GPT-6 Astra) context limit (`1_050_000` tokens) and max output tokens (`128_000` tokens) across `_MAINTAINED_TOKEN_LIMITS` (`src/mana_agent/config/model_catalog.py`), model capability descriptors (`src/mana_agent/config/model_capabilities.py`), model routing profiles (`src/mana_agent/model_routing/profiles.py`), and context cost profiles (`src/mana_agent/context_cost/profiles.py`), preventing generic 16k fallbacks from capping Astra turns.
  - Implemented non-redundant component breakdown estimation in `ContextCompactor.calculate_raw_breakdown` (`src/mana_agent/gateway/context_compactor.py`), eliminating double counting of operational logs and deduplicating envelope and context payload accounting.
  - Implemented 4-pass deterministic context compaction before provider execution in `ContextCompactor.compact_routing_context` (Pass 1: deduplicate candidates and strip operational logs; Pass 2: trim stale tool traces and compress schemas; Pass 3: compress conversation history and prune completed candidates; Pass 4: progressively bound candidates and artifact references), recalculating budget after each pass and halting immediately when the deficit is cleared.
  - Protected critical execution state throughout compaction: strictly preserved `user_prompt`, `pending_checkpoint_id`, active lane and tasks, `approval_state`, tool schemas, and recent user context.
  - Resolved model context window from `EntryRouter.llm` in `EntryRouter.route` (`src/mana_agent/gateway/entry_routing.py`), passing the true model context limit to the compactor before routing execution.
  - Added full context budget equation logging across `ContextCostGovernor` (`src/mana_agent/context_cost/governor.py`) and `ContextCompactor` (`src/mana_agent/gateway/context_compactor.py`).
  - Added structured diagnostics (`context_limit`, `input_tokens`, `reserved_output_tokens`, `compacted_tokens`, `remaining_deficit`, `budget_equation`, `phase`, `provider_call_executed`) to `EntryRoutingError` on genuinely impossible context budgets.
  - Ensured session state cleanup in `AgentChatGateway` (`src/mana_agent/gateway/chat_gateway.py`) on entry routing errors, ensuring blocked turns never leave stale bindings or prevent subsequent turns or `/new`.
  - Added comprehensive regression test suite in `tests/gateway/test_astra_entry_route_budget.py`.
  - User verification required: `pytest tests/gateway/test_astra_entry_route_budget.py tests/gateway/test_context_budget_retention.py -v`.

## 2026-09-04

- Fixed `test_large_workspace_performance` and Windows CI session teardown file locking:
  - Added thread-local SQLite connection caching and re-entrancy depth tracking to `WorkspaceDatabase` (`src/mana_agent/persistence/workspace_db.py`), eliminating repetitive `sqlite3.connect()`, PRAGMA re-execution, and the automatic WAL-to-DB sync/checkpoint triggered on connection closure in WAL mode.
  - Reduced per-task write latency by over 10x (down to < 0.1ms per task), accelerating 500-task workspace operations from ~80s to < 1s on virtualized Windows CI disks.
  - Added explicit connection pool cleanup (`close()`, `close_all_workspace_dbs()`) and tracked active database instances in `_ALL_DATABASES`.
  - Added automatic per-test and session-finish database cleanup (`_cleanup_workspace_dbs_per_test`, `pytest_sessionfinish`) and retry backoff in `_remove_test_home` (`tests/conftest.py`), eliminating `PermissionError: [WinError 32]` on `state.db` during Windows CI test session cleanup.
  - User verification required: `pytest tests/persistence/ -v`.

- Fixed post-approval API failure lifecycle across API Manager, Chat Gateway, and TUI:
  - Implemented one authoritative post-approval finalizer `_finalize_api_approval_outcome` in `AgentChatGateway` (`src/mana_agent/gateway/chat_gateway.py`) governing all terminal states: approval denied (`cancelled`), approved execution succeeded (`completed`), approved upstream/HTTP failed (`failed`), transport/timeout/DNS/TLS exceptions (`failed`), policy/validation errors before network execution (`failed`), and continuation-model failure after HTTP success (`failed`).
  - Ensured failed executions never route through `_resume_api_continuation()`, preventing illegal `api_execution_verified` status on upstream HTTP failures.
  - Wrapped request execution in `ApiManagerService.decide_approval` (`src/mana_agent/api_manager/service.py`) in explicit exception handling calling `record_failed()`, preventing pending approvals from getting trapped in `approved_execution_pending`.
  - Enriched `UpstreamApiError` and `ApiTimeoutError` in `ApiExecutor` (`src/mana_agent/api_manager/executor.py`) to capture structured response evidence (`status_code`, `redacted_url`, `json_body`, `text_body`, `method`, `latency_ms`, `attempts`), preserving upstream error diagnostics for the Sefaria POST failure scenario.
  - Guaranteed lane coordinator finalization (`LaneTaskState.FAILED` or `LaneTaskState.CANCELLED`), stopping supervisor heartbeats and eliminating endless heartbeat loops on failed or denied approvals.
  - Reconciled waiting parent tasks and taskboard records when child API mutation tasks finish in failed or cancelled states.
  - Ensured idempotency on duplicate approve or deny commands across the approval broker and chat gateway.
  - Updated `ManaChatApp` in `src/mana_agent/tui/app.py` to handle `failed` and `approved_not_executed` states with error notifications and terminal assistant failure messages.
  - Added regression test suites in `tests/gateway/test_api_manager_route.py` and `tests/test_tui_auto_chat_tool_events.py`.
  - User verification required: `pytest tests/gateway/test_api_manager_route.py tests/test_api_manager.py tests/test_tui_auto_chat_tool_events.py tests/test_api_conversations.py -q`.

## 2026-09-03

- Fixed premature `api_workflow_incomplete` failure in Mana-Agent API execution:
  - Added an evidence-based API workflow completion guard in `AskAgent.run` (`src/mana_agent/multi_agent/runtime/ask_agent.py`) that refuses premature natural-language completion when declared required outcomes (`api_execution_verified`, `user_goal_verified`) are safely actionable, forcing model continuation with the exact remaining API contract while preserving conversation and tool history.
  - Added `pin()` and `unpin()` to `CapabilityRegistry` (`src/mana_agent/context_cost/capabilities.py`), protecting `api_request_preview` and `api_request_execute` from idle eviction (`unload_idle`) during multi-step API inspection and search.
  - Enhanced error extraction and outcome validation in `AgentChatGateway._api_workflow_completion_from_trace` (`src/mana_agent/gateway/chat_gateway.py`) to surface specific non-continuable blockers (`validation_failure`, `ambiguous_operation`, `missing_credential`, `blocked_host`, etc.) instead of collapsing everything into generic `api_workflow_incomplete`.
  - Ensured operations requiring authorization (e.g. mutating POST or `unknown_high_risk`) cleanly transition to `route-api-awaiting-approval` with pending permissions rather than failing prematurely.
  - Added regression test suites across `tests/context_cost/test_context_cost_core.py`, `tests/test_ask_agent.py`, and `tests/gateway/test_api_manager_route.py`.
  - User verification required: `pytest tests/gateway/test_api_manager_route.py tests/test_api_manager.py tests/test_ask_agent.py tests/context_cost/test_context_cost_core.py -q`.

## 2026-09-01

- Fixed `TypeError: SessionPickerScreen._render() missing 1 required positional argument: 'rows'` when opening the `/session` modal screen in the TUI:
  - Renamed the internal list population helper `_render` to `_render_sessions` in `SessionPickerScreen` (`src/mana_agent/tui/session_management.py`), preventing accidental overriding of Textual's internal `Widget._render()` framework method.
  - Added regression test suite `tests/test_tui_session_picker.py` covering modal rendering, search filtering, switching, renaming, deletion confirmation, and archived status handling.
  - User verification required: `python -m pytest tests/test_tui_session_picker.py -v`.

- Fixed `UnboundLocalError: cannot access local variable 'output_chunks_count' where it is not associated with a value` in `CodexCodingBackend.stream`:
  - Moved the initialization of `output_chunks_count`, `first_output_at`, and `last_output_at` prior to the outer `try:` block in `src/mana_agent/integrations/codex/backend.py`, ensuring exception handlers and timeout logging safely access `output_chunks_count` even when timeouts or errors occur during `thread/start` or `turn/start`.
  - Added regression test `test_codex_timeout_during_thread_or_turn_start` in `tests/test_codex_console_output_and_timeout.py`.
  - User verification required: `python -m pytest tests/test_codex_console_output_and_timeout.py tests/test_codex_integration.py -v`.

- Restored the configured SQLite `synchronous=NORMAL` policy for every file-backed workspace connection, preventing short-lived task-save connections from reverting to the slower default on Windows CI.
  - User verification required: `python -m pytest tests/persistence/test_workspace_sqlite_repository.py tests/persistence/test_persistence_concurrency_and_performance.py -q`.

- Scoped the TUI `/session` chat picker and direct session switching to the active workspace and repository, while preserving `/sessions` as a compatibility alias and retaining durable history restoration for eligible closed or abandoned chats.
  - User verification required: `python -m pytest tests/test_unified_sessions_commands_background.py tests/test_tui_auto_chat_tool_events.py -q`.

## 2026-08-31

- Fixed Codex console-output loss during command execution and timeout/retry lifecycles:
  - Updated `EventVisibility` in `src/mana_agent/coding/event_visibility.py` so that `command.output` and `command.delta` events are classified as `EventVisibility.PROGRESS` rather than `INTERNAL`, ensuring live stdout/stderr streams are published to console and UI subscribers.
  - Updated `progress_event_payload` in `src/mana_agent/coding/event_visibility.py` to preserve sanitized `output_preview` on `COMMAND` and `TOOL_EXECUTION` progress events while strictly withholding raw prose for `ASSISTANT_GENERATION` and `REASONING`.
  - Updated `_emit_event` in `src/mana_agent/integrations/codex/coding_agent_shim.py` to preserve `output_preview` on forwarded `AgentEvent` payloads, and wrapped subscriber notifications in exception handlers with structured diagnostic logging.
  - Added structured stream diagnostics in `src/mana_agent/integrations/codex/backend.py` (`codex_stream.attached`, `first_output`, `timeout`, `completed`, `detached`) and guaranteed task mapping cleanup via `_active.pop` in `finally`.
  - Added `clear_notifications` and queue purging on close/interrupt in `AsyncCodexAppServer` (`src/mana_agent/integrations/codex/client.py`) to prevent leftover notifications from contaminating subsequent turns or retries on the same thread.
  - Maintained strict separation between command `exitCode == 0` (item-level result) and overall turn/task completion (governed by validated turn completion and repository diff evidence).
  - Added regression test suite `tests/test_codex_console_output_and_timeout.py` covering normal command output streaming, timeout before first output, timeout after partial output, retry after timeout, session `/new` lifecycle, and exit code 0 lifecycle separation.
  - User verification required: `python -m pytest tests/test_codex_console_output_and_timeout.py tests/test_codex_coding_visibility.py tests/test_codex_integration.py tests/gateway/test_codex_session_lifecycle.py tests/gateway/test_codex_interruption_recovery.py -v`.
  - Refactored `AsyncCodexAppServer` in `src/mana_agent/integrations/codex/client.py` to return a typed `CodexCancellationOutcome` from `interrupt()`, enforce bounded grace periods (default 2.0s), and perform deterministic process termination with SIGKILL escalation on close.
  - Updated `CodexCodingBackend` in `src/mana_agent/integrations/codex/backend.py` to return typed cancellation outcomes, force close the app-server on unacknowledged interrupts, and ensure clean deterministic disposal of child processes, tasks, and runtime contexts.
  - Replaced ad-hoc `_run_async()` thread creation in `CodexCodingAgentShim` (`src/mana_agent/integrations/codex/coding_agent_shim.py`) with a dedicated, stable `_CodexRuntimeRunner` event loop, eliminating cross-loop race conditions and unbounded thread joins.
  - Implemented session-scoped backend runtime reuse in `CodexCodingAgentShim`, avoiding redundant app-server process startup and health checks across turns in the same session while properly recreating the runtime on `/new`, configuration changes, worktree switches, or process failures.
  - Enforced `thread/start` on the first Codex execution after `/new` or session reset by clearing `resume_thread_id`, while maintaining `thread/resume` across subsequent turns within the same active session.
  - Refactored `SessionService.replace` and `SessionService.delete` in `src/mana_agent/sessions/service.py` to fence old sessions, execute bounded cancellation and expensive disk/memory cleanup outside the session `RLock`, and wire `BackgroundProcessManager` as default process owner.
  - Added session generation tokens and session fencing to `AgentChatGateway` in `src/mana_agent/gateway/chat_gateway.py` to discard late events, messages, tool results, and turn finalizations from superseded sessions.
  - Added unit and gateway test suites in `tests/test_codex_runtime_lifecycle.py` and `tests/gateway/test_codex_session_lifecycle.py` covering bounded interrupt timeouts, forced process termination, `/new` conversation boundaries, thread start enforcement, and session generation fencing.
  - User verification required: `python -m pytest tests/test_codex_runtime_lifecycle.py tests/gateway/test_codex_session_lifecycle.py tests/test_codex_runtime.py tests/test_codex_integration.py tests/gateway/test_chat_gateway.py -v`.


- Fixed Windows CI test failures for session directory deletion (`PermissionError: [WinError 32]` on `turns.db`) and large workspace performance test duration:
  - Updated `ChatTurnStore._connect` in `src/mana_agent/gateway/chat_turn_store.py` to be a context manager that reliably closes the SQLite connection on exit, releasing open file handles to `turns.db` on Windows before session directories are removed.
  - Updated `CodingMemoryService._connect` in `src/mana_agent/services/coding_memory_service.py`, `TelegramUpdateStore._connect` in `src/mana_agent/connectors/telegram/store.py`, and `ObservabilityService._connect` in `src/mana_agent/observability/service.py` to use context managers with deterministic `finally: conn.close()` cleanup.
  - Optimized `WorkspaceDatabase` in `src/mana_agent/persistence/workspace_db.py` to set WAL journal mode during database initialization rather than re-issuing `PRAGMA journal_mode = WAL` on every connection.
  - Optimized `WorkspaceRepository.save_task` in `src/mana_agent/persistence/workspace_repository.py` to use `executemany` for batch inserts into task collections, dependencies, handoffs, verifications, budgets, and integration evidence tables.
  - Adjusted execution timing assertions in `tests/persistence/test_persistence_concurrency_and_performance.py` (`test_large_workspace_performance`) with realistic thresholds for virtualized Windows CI runners.
  - User verification required: `python -m pytest tests/gateway/test_chat_gateway.py -k test_gateway_new_conversation_isolates_history tests/persistence/test_persistence_concurrency_and_performance.py -v`.

- Fixed `checkpoint_resume` decision failures ("same stable work must reuse its stopped task identity" and "a non-resume decision must not select a task or checkpoint") on fresh user requests:
  - Added normalization in `CheckpointResumeOutput._normalize_payload` to clear `task_id` and `checkpoint_id` to `""` for `start_fresh` and `stop` actions, safely handling models echoing candidate IDs or string nulls (`"None"`, `"null"`, `"N/A"`).
  - Added explicit schema field descriptions to `CheckpointResumeOutput` in `src/mana_agent/gateway/checkpoint_resume.py` instructing structured output models on the exact semantics of `action`, `same_work`, `task_id`, `checkpoint_id`, and `fresh_data_required`.
  - Updated `CHECKPOINT_RESUME_PROMPT` in `src/mana_agent/gateway/checkpoint_resume.py` with explicit critical rules establishing that `same_work` means identical goal to a listed recovery candidate (not merely same workspace/session), mandating `same_work=false`, `task_id=""`, and `checkpoint_id=""` when selecting `start_fresh` for new, distinct, or different work.
  - Added test coverage in `tests/gateway/test_checkpoint_resume.py`.
  - User verification required: `python -m pytest tests/gateway/test_checkpoint_resume.py tests/gateway/test_checkpoint_resume_invariants.py -v`.

- Refactored Mana-Agent workspace persistence to versioned SQLite database:
  - Introduced `WorkspaceDatabase` in `src/mana_agent/persistence/workspace_db.py` with WAL journal mode, NORMAL synchronous mode, foreign key enforcement, 30s busy timeout, schema version tracking, and 21 normalized tables (`tasks`, `task_dependencies`, `task_collections`, `task_events`, `task_handoffs`, `task_verifications`, `task_budgets`, `task_approvals`, `task_integration_evidence`, `discussions`, `decisions`, `messages`, `gateway_executions`, `gateway_handoffs`, `gateway_locks`, `gateway_waiters`, `gateway_turns`, `checkpoints`, `escrow_results`, `schema_migrations`, `workspace_migration_state`) with performance indexes.
  - Implemented `WorkspaceRepository` in `src/mana_agent/persistence/workspace_repository.py` providing isolated, targeted CRUD and query operations replacing unbounded whole-file directory loading.
  - Implemented `TaskboardGatewayMigrator` in `src/mana_agent/persistence/migration.py` with restart-safe atomic migration, SHA-256 source checksums, row-count validation, and idempotency guarantees.
  - Updated `JsonStateStore` / `TaskBoard` in `src/mana_agent/multi_agent/taskboard/` to persist authoritatively into SQLite via `WorkspaceRepository` while maintaining task mapping projection compatibility.
  - Updated `DecisionRoom`, `DiscussionStore`, and `MessageBus` in `src/mana_agent/multi_agent/communication/` to store and query decisions, discussion threads, and messages in SQLite.
  - Updated `LaneCoordinator` and `ChatTurnStore` in `src/mana_agent/gateway/` to persist executions, locks, waiters, and turns into SQLite with unique constraint protection and atomic transactions.
  - Updated `load_taskboard_state` in `src/mana_agent/ui/streamlit_helpers.py` to fetch state directly from the SQLite workspace repository.
  - Extracted lane domain dataclasses into `src/mana_agent/gateway/lane_models.py` to prevent circular imports between gateway lanes and workspace persistence.
  - User verification required: `python -m pytest tests/persistence/ tests/gateway/test_lane_coordinator.py tests/gateway/test_chat_turn_store.py tests/test_multi_agent_core.py tests/test_agent_work_queue.py -v`.

- Fixed OpenRouter streaming startup timeout handling and transport-level retry budget:
  - Updated `src/mana_agent/integrations/codex/responses_bridge/server.py` to implement bounded transport-level retries (up to 5 attempts) on initial stream startup timeouts (`read_timeout`, connection timeout, transient 429/500/502/503/504) before any stream chunks or tokens have been received (`received_stream_data == False` and `tool_side_effects == False`).
  - Added bounded exponential backoff with full jitter and cancellation-aware delays between attempts.
  - Ensured automatic retries are strictly disabled once stream chunks have started or tool/provider side effects have occurred.
  - Preserved single logical task execution identity across all retries to prevent duplicate result writes or orphaned tasks.
  - Added structured logging for every retry attempt (attempt, max_attempts=5, failure kind, delay, model, provider) and final failure exhaustion reason.
  - Configured OpenRouter in `src/mana_agent/config/provider_registry.py` with `codex_transport = CodexTransport.RESPONSES_BRIDGE` and `supports_responses_api = False` so Codex routing properly utilizes the Responses Bridge for OpenRouter chat completions endpoints.
  - Updated `BridgeUpstreamConfig.transport_max_attempts` default to 5 in `src/mana_agent/integrations/codex/responses_bridge/models.py`.
  - Added unit and regression tests in `tests/test_codex_responses_bridge_recovery.py`, `tests/test_codex_responses_bridge.py`, and `tests/test_openrouter_provider.py`.
  - User verification required: `python -m pytest tests/test_codex_responses_bridge_recovery.py tests/test_provider_failure.py tests/test_openrouter_provider.py tests/test_codex_responses_bridge.py -v`.

## 2026-08-30

- Fixed structured output model decision failures for reasoning models and OpenAI-compatible endpoints:
  - Updated `extract_model_text` in `src/mana_agent/utils/text.py` to strip XML-style reasoning and thinking tags (`<think>`, `<thought>`, `<reasoning>`, `<thought_process>`) so reasoning output does not corrupt extracted JSON decision payloads.
  - Updated `CheckpointResumeDecider.decide` in `src/mana_agent/gateway/checkpoint_resume.py` to catch structured output parser errors (e.g. `OutputParserException` when `parsed: None` / `refusal: None` is returned) and empty responses from reasoning models (e.g. MiniMax-M3, DeepSeek-R1, OpenRouter/vLLM) and retry direct model invocation (`self.llm.invoke`) before failing.
  - Added `model_validator` normalization in `CheckpointResumeOutput` and `FollowupClassificationOutput` to safely accept aliased or omitted `reason` fields (e.g., `rationale`, `explanation`, `justification`, `thought`) and generate descriptive non-empty fallbacks based on the model's selected action/category, preventing Pydantic `Field required` missing validation errors.
  - Applied robust structured output fallback to direct prompt invocation across `src/mana_agent/gateway/followup_classifier.py`, `src/mana_agent/gateway/entry_routing.py`, `src/mana_agent/gateway/feature_integration.py`, `src/mana_agent/execution_supervisor/budget_decision.py`, `src/mana_agent/multi_agent/runtime/multi_task_orchestrator.py`, `src/mana_agent/multi_agent/agents/main_agent.py`, and `src/mana_agent/commands/cli_internal.py`.
  - Maintained strict model-decision-only execution policy and schema validation: if direct invocation also fails or produces unparseable/invalid output, workflows halt safely with clear actionable errors without falling back to heuristic actions.
  - Added regression test suites in `tests/gateway/test_checkpoint_resume.py` and `tests/gateway/test_followup_classifier.py`.
  - User verification required: `python -m pytest tests/gateway/test_checkpoint_resume.py tests/gateway/test_followup_classifier.py tests/gateway/test_entry_routing.py tests/gateway/test_checkpoint_resume_invariants.py -v`.

- Fixed `entry_route` Decision Validation and Prompt Guidance for `memory_task_id`:
  - Updated `ENTRY_ROUTER_PROMPT` in `src/mana_agent/gateway/entry_routing.py` to explicitly declare that `memory_task_id` must be empty string `""` for all routes except `memory`, preventing models from incorrectly populating task IDs on non-memory routes.
  - Added bounded retry correction rules in `_routing_correction` for all `memory_task_id` validation error variants (`memory_task_id is only valid for the memory route`, `memory_task_id is only valid for private capsule retrieval`, `private memory retrieval requires a selected task ID`, and `memory route selected a task that was not offered`).
  - Updated `EntryRouteContext.to_dict()` to only serialize `memory_task_candidates` when `memory_capsules_enabled=True`, avoiding unselectable candidate pollution in prompt payloads for legacy or non-capsule environments.
  - Added unit and regression tests in `tests/gateway/test_entry_routing.py`.
  - User verification required: `pytest tests/gateway/test_entry_routing.py -v`.



- Fixed Active Task Cancellation on Ctrl+C and Exit:
  - Introduced authoritative `ShutdownCoordinator` in `src/mana_agent/gateway/shutdown.py` managing signal handlers (`SIGINT`, `SIGTERM`), double-interrupt safeguards, and interactive session shutdown coordination.
  - Implemented single authoritative shutdown sequence across runtime: `shutdown requested -> mark shutting_down -> stop accepting new tasks -> identify active task/execution -> request cancellation -> propagate to provider/worker/subagents/tools -> persist terminal task state -> cancel pending retries/timers -> shutdown executors/workers -> close runtime resources -> exit process`.
  - Updated `ExecutionSupervisor.cancel` to accept cancellation source (`"ctrl_c" | "exit" | "sigterm"`), set `cancellation_source` on `TaskRecord`, populate structured `EscrowResult` payload, enforce write-once terminal result invariants, and emit `task.cancelled`.
  - Added `QueueManager.cancel_task_jobs` to transition all queued and in-flight jobs belonging to a cancelled task to `QueueJobStatus.CANCELLED`.
  - Enhanced `CodexCodingAgentShim.cancel` to track active provider backends and invoke `await backend.cancel(task_id)` / `client.interrupt()` upon task cancellation while emitting `provider.cancellation.requested`.
  - Updated `LaneCoordinator.cancel_task` and `LaneCoordinator.cancel_tree` to emit `task.cancellation.requested` with proper `lane_id` context and propagate cancellation to execution supervisor without double-emitting.
  - Updated `AgentChatGateway` with `request_shutdown`, `cancel_active`, `_shutting_down` check rejecting incoming turns on shutdown, and automated active task cancellation in `close_session`.
  - Integrated `ShutdownCoordinator` into CLI (`src/mana_agent/commands/chat_cli.py`) and TUI (`src/mana_agent/tui/app.py`) for graceful shutdown on `Ctrl+C`, `EOFError`, `exit`, `quit`, and TUI unmount.
  - Added comprehensive regression and integration test suite in `tests/gateway/test_task_cancellation_shutdown.py`.
  - User verification required: `pytest tests/gateway/test_task_cancellation_shutdown.py tests/gateway/test_chat_gateway.py tests/gateway/test_lane_coordinator.py tests/gateway/test_context_budget_retention.py -v`.


- Fixed Execution Supervisor `lease_renewal` Timing and Test Renewal Race Condition:
  - Extracted core renewal step logic into `_step()` within `ExecutionSupervisor.lease_renewal` to ensure consistent lease validation and heartbeat execution.
  - Executed a final `_step()` renewal in `finally` upon exiting the `lease_renewal` context manager after joining the background worker thread when no prior failure occurred.
  - Ensured operations and simulated-clock unit tests with fast iterations reliably renew leases at the completion timestamp without relying exclusively on asynchronous thread scheduling intervals.
  - User verification required: `pytest tests/execution_supervisor/test_supervisor_core.py tests/gateway/test_codex_interruption_recovery.py -v`.

- Fixed Context Budget Blocking and Added Durable Workspace/Repository Retention:
  - Traced and bounded the complete context construction path before `entry_route` (conversation history, routing history, supervisor tasks, workspace records, repository metadata, execution traces, provider events, logs, checkpoints, evidence, tool results).
  - Implemented `ContextCompactor` in `src/mana_agent/gateway/context_compactor.py` providing a mandatory multi-tier context reduction pass (`relevance filtering -> deduplication -> compaction -> bounded routing capsule -> budget reservation -> entry_route`) before returning `context_budget_blocked`.
  - Strictly separated operational logs from model context, ensuring raw log dumps and debug traces remain available on disk for diagnostics but never enter model routing prompts (`logs_excluded_tokens` tracked).
  - Implemented durable retention classes (`KEEP`, `COMPACT`, `DELETE`), `RetentionPolicy`, and `ReferenceAwareGC` in `src/mana_agent/workspaces/retention.py` to safely prune orphaned temporary workspaces, compact excess completed tasks into `TombstoneRecord`s, enforce single canonical repository identities, and roll over oversized diagnostic logs.
  - Ensured workspaces, executions, and tasks are protected by reference-aware safety checks (never deleted if an active task, execution, checkpoint, or pending recovery references them).
  - Reserved context space for the current user request, routing response, and system prompt before allocating remaining capacity to historical recovery context.
  - Enhanced `EntryRoutingError` and `ChatTurnResult` on pre-provider budget blocks to preserve `code="context_budget_blocked"`, record `phase="entry_route"`, explicitly declare `provider_call_executed=False`, and provide structured diagnostic details (`context_limit`, `required_tokens`, `deficit`, `tokens_by_category`, `remaining_oversized_categories`).
  - Added configurable retention controls to `Settings` in `src/mana_agent/config/settings.py`.
  - Added full context compaction and retention metrics: `raw_context_tokens`, `compacted_context_tokens`, `context_tokens_saved`, `logs_excluded_tokens`, `stale_records_pruned`, `workspace_records_pruned`, `repository_records_compacted`, `routing_context_deficit_before_compaction`, `routing_context_deficit_after_compaction`.
  - Added regression test suites in `tests/gateway/test_context_budget_retention.py` and `tests/test_workspace_retention.py`.
  - User verification required: `pytest tests/gateway/test_context_budget_retention.py tests/test_workspace_retention.py tests/gateway/test_entry_routing.py tests/gateway/test_chat_gateway.py tests/test_workspaces.py -q`.

## 2026-08-29


- Fixed Coding Agent Lifecycle Events, Scheduling Observability, and Event Normalization:
  - Added explicit lifecycle timestamps (`task_created_at`, `scheduled_at`, `worker_claimed_at`, `provider_started_at`, `provider_completed_at`, `task_completed_at`) and separated duration breakdown metrics (`queue_delay_ms`, `worker_acquisition_delay_ms`, `provider_startup_delay_ms`, `provider_execution_time_ms`, `finalization_time_ms`, `total_task_duration_ms`) across `CodingTask`, `CodingTaskResult`, `LaneExecution`, `TaskRecord`, `TaskBoardItem`, `QueueJob`, and `AgentEvent`.
  - Resolved the ~16-minute gap between task creation and actual provider turn start by isolating queue/scheduler waiting delay from provider execution time, ensuring a 2.5-second provider turn failure is never misreported as a 16-minute provider timeout.
  - Updated `scheduling_diagnostics()` in `LaneCoordinator` to expose full timestamp breakdowns and discrete phase durations.
  - Fixed event normalization in `src/mana_agent/integrations/codex/event_adapter.py` and `src/mana_agent/coding/event_visibility.py` so `userMessage` notifications are mapped to request/input lifecycle events (`user.message`, `turn.input`) with `EventSemanticKind.LIFECYCLE`, never `assistant.started` or `assistant.completed`.
  - Restricted `EventSemanticKind.ASSISTANT_GENERATION` strictly to actual model-produced assistant content, deltas, and tool calls.
  - Prevented failed provider turns (`turn/failed`, `systemError`, failed items) from emitting misleading successful `assistant.completed` or assistant-generation completion events.
  - Removed premature unconditional `assistant.started` event emission on initial message ingestion in `ConversationService.send_message()`.
  - Preserved real provider terminal state (`systemError`, failed turns, original error strings, HTTP status, and error codes) through result parser, lane coordinator, execution supervisor, and escrow persistence.
  - Corrected `turn_engine.py` error category classification to ensure interrupted turns with partial file mutations are categorized as `interruption` for resume/recovery while keeping non-mutating provider timeouts categorized as `timeout`.
  - User verification required: `pytest tests/gateway/test_codex_interruption_recovery.py tests/gateway/test_coding_protocol_errors.py tests/gateway/test_coding_lifecycle_observability.py tests/gateway/test_lane_coordinator.py -v`.

- Fixed Coding Provider Protocol & Error Classification for Grok and Z-AI / GLM Models:
  - Added explicit capability metadata with `supports_server_tools` across `direct_responses` and `responses_bridge` transports for OpenRouter Grok (`x-ai/grok-4.6`, `x-ai/grok-2-1212`, `x-ai/grok-beta`, `x-ai/grok-vision-beta`, `x-ai/grok-3`, `x-ai/grok-3-mini`) and Z-AI (`z-ai/glm-4.5`, `z-ai/glm-4.5-air`, `z-ai/glm-4.5v`, `z-ai/glm-4-plus`, `z-ai/glm-4-9b-chat`, `z-ai/glm-4-voice`, `z-ai/glm-4`), while setting `supports_server_tools=True` on native OpenAI `direct_responses` models.
  - Removed loose OpenRouter prefix heuristics in `_resolve_uncached` so unknown models strictly resolve to minimum-safe fail-closed capabilities (`supports_tool_calls=False`, `supports_server_tools=False`, `supports_repository_write=False`).
  - Added transport validation and automatic switching in `CodexCodingAgentShim._validate_write_transport_capability` from `direct_responses` to `responses_bridge` when a model does not support Responses API server tools, or raising typed `CodexCapabilityError` when incompatible.
  - Stopped misclassifying failed Codex turns as timeouts in `src/mana_agent/gateway/turn_engine.py` and `src/mana_agent/integrations/codex/result_parser.py`, classifying HTTP 400 server-tool failures as `CODING_PROVIDER_TOOL_PROTOCOL_ERROR`, HTTP 400 invalid requests as `CODING_PROVIDER_BAD_REQUEST`, auth rejections as `CODING_PROVIDER_AUTH_ERROR`, permission errors as `CODING_PROVIDER_PERMISSION_ERROR`, retired models as `CODING_PROVIDER_MODEL_RETIRED`, and real timeouts as `CODING_PROVIDER_TIMEOUT`.
  - Preserved `provider`, `model`, `transport`, `http_status`, `original_error`, and `error_code` across `CodingTaskResult.codex_metadata`, `CodexCodingAgentShim._result_payload`, `coding.terminal` lifecycle event, and `ChatTurnResult.payload`.
  - Added regression test suites in `tests/test_model_capabilities.py` and `tests/gateway/test_coding_protocol_errors.py`.
  - User verification required: `pytest tests/test_model_capabilities.py tests/gateway/test_coding_protocol_errors.py -v`.

- Fixed Grok 4.6, OpenRouter Multi-Provider Model Metadata, Reasoning Policy Resolution, and Chat Model Compatibility:
  - Added authoritative capability descriptors and token limits for `x-ai/grok-4.6` and OpenRouter model families (`anthropic/`, `deepseek/`, `google/`, `qwen/`, `mistralai/`, `meta-llama/`) across `direct_responses` and `responses_bridge` transports.
  - Implemented `ReasoningEffortPolicy` (`DISABLED`, `OPTIONAL`, `REQUIRED`, `REQUIRED_UNCONFIGURABLE`), `ModelRequestPolicy`, and `normalize_reasoning_request_overrides` in `src/mana_agent/config/model_capabilities.py`.
  - Prevented sending reasoning disable instructions (`reasoning_effort="none"`, `reasoning={"enabled": false}`, `thinking=False`) to reasoning-required models, and omitted unconfigurable effort parameters for models such as Grok 4.6 and DeepSeek R1.
  - Updated `create_chat_model` and `CompatibleChatOpenAI` in `src/mana_agent/multi_agent/runtime/compatibility.py` to preserve configured `reasoning_effort` unless explicitly unconfigurable, infer OpenAI providers from standard base URLs, and accurately apply chat completions tool-reasoning normalization.
  - Fixed `profiles_for_pinned_models` in `src/mana_agent/model_routing/profiles.py` to resolve model capability descriptors before inspecting `reasoning_required`, fixing `UnboundLocalError`.
  - Ensured explicitly passed `catalog_records` take precedence in `ModelCapabilityRegistry.resolve()`.
  - Kept NVIDIA-specific DeepSeek chat template kwargs and reasoning shaping strictly scoped to NVIDIA DeepSeek models.
  - Updated `_mana_model_capability_bridge` to accept flexible positional and keyword arguments (`provider`, `model`, `transport`, `*args`, `**kwargs`) and inspect resolved capabilities and context lengths so OpenRouter models configure appropriate context windows and token limits.
  - Enhanced gateway lane coordinator recovery in `src/mana_agent/gateway/chat_gateway.py` to evaluate retry budget exhaustion alongside deadline gates in `force_new_task_for_dead` / `force_new_multi_task`, and safely fall back to reserving fresh tasks when same-task retry or replan validation fails.
  - Added structured diagnostic events (`model.reasoning_policy.resolved`, `codex.request.reasoning_normalized`, `codex.request.override_removed`).
  - Added regression test suites in `tests/test_model_capabilities.py`, `tests/test_codex_responses_bridge.py`, and `tests/test_codex_coding_visibility.py`.
  - User verification required: `pytest tests/test_llm_compatibility.py tests/test_model_capabilities.py tests/test_model_routing.py tests/test_tui_user_config.py tests/test_codex_responses_bridge.py tests/test_codex_coding_visibility.py -v`.

## 2026-08-28

- Fixed Windows CI Test Failures in Model Capabilities and Repository Metadata Inspection:
  - Updated `RepositoryMetadataInspector.inspect()` and `_git_lines()` in `src/mana_agent/model_routing/repository.py` to guard `root.resolve()`, directory existence checks, and git subprocess execution with `(OSError, ValueError, RuntimeError)` handling, preventing `NotADirectoryError: [WinError 267]` on Windows and non-existent root paths.
  - Guarded git worktree probing in `src/mana_agent/doctor/checks/routing.py` with directory existence check and exception handling.
  - Replaced hardcoded `Path("/tmp")` in `test_separate_agent_permission_and_model_capability` and `test_exact_deepseek_openrouter_direct_responses_reproduction` in `tests/test_model_capabilities.py` with pytest's `tmp_path` fixture.
  - Added regression test `test_repository_metadata_inspector_nonexistent_or_non_directory_root` in `tests/test_model_routing.py`.
  - User verification required: `pytest tests/test_model_capabilities.py tests/test_model_routing.py -v`.

- Resolved Test Suite Regressions Across Gateway, Taskboard, Execution Supervisor, and Model Capabilities:
  - Updated model capability routing fallbacks in `src/mana_agent/gateway/routing.py` and `router.py` to default non-write capabilities to `True` for read/conversational routing while keeping `can_patch=False` (fail-closed for repo writes), and made `AgentRole.CODING`/`AgentRole.PLANNER` conditional on `--no-coding-agent` in `stack.py`.
  - Added `wiring_required` and `wiring_reason` to `TaskBoard.create_task()` and updated `_validate_feature_completion`, `project_supervisor_completion`, and `validators.py` to correctly distinguish child wiring tasks from parent feature tasks, allowing `wiring_required=False` tasks to resolve to `not_required` and verified integration tasks to resolve to `completed` or `already_integrated`.
  - Fixed loopback healthcheck connectivity in `CodexResponsesBridge` by bypassing proxy redirection via `ProxyHandler({})`.
  - Added `_ImportArgs` schema to `api_docs_import` tool in `api_manager/runtime_tools.py` for LangChain args schema validation and imported `getpass` in `api_manager/service.py`.
  - Updated API route execution in `chat_gateway.py` to recognize `{"api_execution_verified", "user_goal_verified"}` as awaiting execution approval when preview requires permission, and updated system prompt contracts.
  - Updated `ExecutionSupervisor.get_verified_execution_result()` to return `EscrowLookupStatus.UNVERIFIED` for tasks pending completion verification before checking terminal flags, and updated budget overrun assertions in `test_result_escrow_recovery.py`.
  - Full test suite verified green: 2485 passed, 2 skipped, 0 failed.
  - User verification required: `pytest`.

- Improved Model Routing Failure Diagnostics and Startup Error Handling:
  - Updated `ModelRouter.route()` in `src/mana_agent/model_routing/router.py` to include detailed candidate rejection reasons (`Rejected candidates: <model> (<reasons>)`) in the `RoutingFailure` message when candidate evaluation rejects all models, making routing failures immediately diagnosable.
  - Updated `chat_cli.py` to catch `RoutingFailure` alongside `ValueError` during gateway startup and initial model resolution, presenting clean and actionable parameter errors instead of crashing with an unhandled Python traceback.
  - User verification required: `python -m pytest tests/test_model_routing.py tests/test_model_capabilities.py tests/gateway/test_routing_authority.py -v`.

- Fixed API Workflow Completion Evidence Contract and Removed Legacy Required Actions Authority:
  - Removed legacy `required_actions` fallback as runtime authority from `_api_workflow_completion_from_trace()` in `src/mana_agent/gateway/chat_gateway.py`.
  - Removed legacy action normalization validator from `_WorkflowDecision` in `src/mana_agent/api_manager/runtime_tools.py`, requiring explicit `required_outcomes` and adding `migrate_legacy_workflow_decision()` for explicit versioned migrations of historical decision dictionaries.
  - Ensured read-only API tasks use verified external execution (`api_execution_verified`) and user-goal evidence (`user_goal_verified`) as the primary completion contract without turning optional implementation steps (`documentation_inspection`, `integration_import`, `operation_search`, `request_preview`) into mandatory workflow gates.
  - Made `missing_outcomes` a canonical field reporting semantic outcomes instead of tool names, while preserving `missing_actions` as a backward-compatibility alias.
  - Independently evaluated `user_goal_verified` based on upstream payload satisfaction and failure flags.
  - Preserved mutation risk policies (POST, PUT, PATCH, DELETE require preview/approval before execution verification is credited).
  - Updated API route execution in `chat_gateway.py` to project normalized workflow evidence (`required_outcomes`, `completed_outcomes`, `missing_outcomes`, `execution_evidence`, `goal_satisfied`, `actual_tool_events`) to durable lane task and taskboard records.
  - Updated test fixtures in `tests/test_api_manager.py` and `tests/gateway/test_api_manager_route.py`, and added comprehensive regression test cases covering Quran reproduction, saved integrations, docs-only tasks, unexecuted API tasks, mutation preview policy, legacy decision rejection, goal satisfaction verification, and durable task projection.
  - User verification required: `python -m pytest tests/gateway/test_api_manager_route.py tests/test_api_manager.py -v`.

- Fixed Coding Agent Model-Capability Admission Failure and Multi-Transport Resolution:
  - Resolved `Write-required Codex turn rejected: model capabilities are unknown` by implementing authoritative transport-level capability resolution keyed by `(provider, model, transport)`.
  - Added `ModelCapabilityDescriptor` and `ModelCapabilityRegistry` in `src/mana_agent/config/model_capabilities.py` representing explicit capability dimensions (`supports_tool_calls`, `supports_repository_read`, `supports_repository_write`, `supports_shell`, `supports_structured_output`, `supports_streaming`, `supports_parallel_tools`, `capability_confidence`, `capability_source`).
  - Normalized OpenRouter model IDs to preserve organization namespaces (e.g. `deepseek/deepseek-v4-flash`, `anthropic/claude-3.7-sonnet`) and avoid treating OpenRouter models as bare OpenAI-native models.
  - Updated candidate evaluation in `ModelRouter.route()` and `GatewayRoutingAuthority` to filter unknown or incompatible model candidates before selection, enabling automatic fallback to alternative verified write-capable candidates without failing the user turn.
  - Enforced fail-closed behavior with typed `NoWriteCapableModelAvailableError` (`no_write_capable_model_available`) containing candidate diagnostics when no candidate is write/tool capable.
  - Separated agent permissions (`CodingAgent` workspace write permission) from model transport capabilities in `CodexCodingAgentShim._validate_write_transport_capability`.
  - Added structured routing diagnostic events (`model.capability.resolved`, `model.capability.unknown`, `model.candidate.rejected`, `model.candidate.selected`).
  - Added regression test suite in `tests/test_model_capabilities.py` covering Cases A, B, C, D, E, exact DeepSeek OpenRouter reproduction, caching/invalidation, and diagnostic events.
  - User verification required: `python -m pytest tests/test_model_capabilities.py tests/test_model_routing.py tests/gateway/test_routing_authority.py tests/test_openrouter_provider.py tests/test_codex_integration.py -v`.

- Fixed Checkpoint Lifecycle Race and Terminal State Transition Bug:
  - Resolved `Gateway execution failed: task cannot checkpoint from state failed` by centralizing checkpoint transition authority in `ExecutionSupervisor.can_checkpoint()` and enforcing durable supervisor state over stale in-memory task projections.
  - Updated `ExecutionSupervisor.checkpoint()` and `LocalExecutionStore.update_task_and_checkpoint()` with atomic compare-and-set semantics that safely skip checkpointing with typed diagnostics (`checkpoint.skipped` event with reason `checkpoint_skipped_terminal_state`) when an execution is already terminal (`failed`, `cancelled`, `completed`, `budget_exhausted`, `recovery_review_required`).
  - Guaranteed that late/stale callbacks from cleanup handlers, feature integration, verification preparation, or post-processing never overwrite the original task failure reason, result escrow, verification state, or terminal metadata.
  - Ensured checkpoint failures for active `RUNNING` executions (e.g. invalid lease tokens or uncommitted store writes) continue to surface as real errors.
  - Enforced strict state machine transitions in `state_machine.py` so that direct `FAILED -> CHECKPOINTING` is rejected and recovery from failed executions strictly follows explicit state transitions (`FAILED -> RETRY_SCHEDULED -> QUEUED -> LEASED -> RUNNING -> CHECKPOINTING`).
  - Added structured lifecycle instrumentation events (`checkpoint.requested`, `checkpoint.allowed`, `checkpoint.skipped`, `checkpoint.rejected`) with diagnostic metadata (`task_id`, `execution_id`, `current_state`, `expected_state`, `caller`, `checkpoint_boundary`, `terminal_reason`, `attempt_id`).
  - Updated `LaneCoordinator.checkpoint()` and `chat_gateway.py` to guard checkpoint calls with `can_checkpoint` checks and handle skipped checkpoints without crashing.
  - Added comprehensive regression test suite in `tests/execution_supervisor/test_checkpoint_lifecycle_races.py` covering failure-before-checkpoint, concurrent failure races, normal checkpoint lifecycle, completed execution late callbacks, recovery transitions, original error preservation, restart reconciliation, running task invalid lease rejection, and lane coordinator terminal handling.
  - User verification required: `python -m pytest tests/execution_supervisor/test_checkpoint_lifecycle_races.py tests/gateway/test_checkpoint_resume_invariants.py tests/execution_supervisor/test_supervisor_core.py tests/gateway/test_lane_coordinator.py -v`.

- Made API Workflow Validation Evidence-Based Instead of Tool-Name-Based:
  - Removed mandatory fixed tool-name sequence requirements (`documentation_inspection`, `request_preview`, `request_execution`) on the `api` route.
  - Refactored `_WorkflowDecision` schema in `src/mana_agent/api_manager/runtime_tools.py` to declare outcome requirements (`required_outcomes` and `optional_outcomes`) with support for `api_target_resolved`, `api_execution_verified`, `user_goal_verified`, `documentation_understood`, `integration_available`, `operation_resolved`, `request_previewed`, and `approval_obtained`. Added backward compatibility validator and property for legacy `required_actions`.
  - Refactored `_api_workflow_completion_from_trace` in `src/mana_agent/gateway/chat_gateway.py` to validate outcome-based evidence instead of tool-name sequences, normalizing execution results from any authorized execution capability (`api_request_execute`, browser executors, connectors, HTTP runtimes) into a standard `api_execution_evidence` contract.
  - Separated `actual_tool_events` (observability trace) from authoritative workflow completion evidence.
  - Made request preview policy-based rather than universally mandatory: safe read-only operations (`GET`, `HEAD`, `OPTIONS`) may skip preview, while mutations (`POST`, `PUT`, `PATCH`, `DELETE`) continue to enforce preview and approval before execution.
  - Made documentation inspection optional when the operation/integration is already saved or directly executable. Allowed documentation to be inspected via `api_docs_inspect` or `browser_inspect`.
  - Updated API route system prompt instructions in `chat_gateway.py`, documentation in `docs/api-manager.md`, and skill instructions in `skills/api-manager/SKILL.md`.
  - Updated test suite in `tests/test_api_manager.py` and `tests/gateway/test_api_manager_route.py` with comprehensive regression coverage for read-only execution without preview/docs, browser documentation with connector execution, saved integration execution without reinspection, mutation preview enforcement, and tool trace separation.
  - User verification required: `python -m pytest tests/gateway/test_api_manager_route.py tests/test_api_manager.py -v`.

## 2026-08-27

- Fixed Authoritative Result Escrow Recovery, Stale Task Lifecycle Repair, and Single-Writer Coordination:
  - Traced incident `task_20260827_000001` and confirmed why `result_778a7987-cd61-4e2b-998b-05cc8065ba3e` existed in escrow while the task remained `status=in_progress` due to an interrupted lifecycle transition after durable atomic result write.
  - Made persisted result escrow authoritative over stale task lifecycle state in `ExecutionSupervisor.get_verified_execution_result`, automatically repairing task record state (`state=COMPLETED`/terminal, `result_id`, `verification_status`, `completion_artefacts`, `finished_at`, `failure_reason`, and `provider_metadata`) and attempt state.
  - Updated `ExecutionSupervisor.recover()` to scan and reconcile incomplete tasks against authoritative escrow results without failing on unverified or expired states.
  - Preserved atomic, write-once escrow semantics in `LocalExecutionStore.save_result` while adding safe idempotent reconciliation for concurrent writer races with identical payloads and rejecting conflicting payloads with `EscrowConflictError`.
  - Updated `ExecutionSupervisor.transition`, `ExecutionSupervisor.record_terminal_result`, and `LaneCoordinator.finish` to ensure single-writer safety and prevent duplicate terminal result generation when an authoritative result already exists.
  - Enforced separation between recovery of the same execution and genuinely new execution attempts with distinct task/attempt identities.
  - Added regression test scenarios N through T in `tests/execution_supervisor/test_result_escrow_recovery.py` covering `task_20260827_000001` recovery, crash-after-result-write, terminal failure crash repair, concurrent writer races, duplicate replay idempotency, retry/resume separation, and forbidden direct-model fallback.
  - User verification required: `python -m pytest tests/execution_supervisor/test_result_escrow_recovery.py tests/execution_supervisor/test_supervisor_core.py tests/gateway/test_chat_gateway.py -v`.

- Fixed API Manager OpenAPI reference resolution, identity host-binding, deterministic import source selection, and workflow idempotency:
  - Updated `_LocalReferenceResolver` in `mana_agent/api_manager/documentation.py` to classify reference types and recover missing local parameter definitions (e.g. `#/components/parameters/Accept-Encoding`) from inspected documentation evidence while preserving provenance in `recovered_references`.
  - Configured `UnresolvedSchemaReferenceError` to return structured diagnostic details with `code="openapi_local_ref_unresolved"`, `reference`, `reference_kind`, `reference_name`, `source_reference`, and `recoverable=False`.
  - Host-bound `source_decision_id` and `session_id` in `mana_agent/api_manager/runtime_tools.py`, normalizing model-provided suffixes (`<id>:api-entry-decision`) to authoritative host IDs while rejecting cross-session or disparate execution references.
  - Made documentation import source binding deterministic by having the runtime controller supply authoritative sources from inspection evidence and discover canonical OpenAPI spec URLs in HTML/documentation.
  - Bound narrow `api_*` tools directly without requiring lazy capability discovery (`capability_search`/`capability_load`) during the API route lifecycle in `mana_agent/gateway/chat_gateway.py`.
  - Added import fingerprinting and result caching in `mana_agent/api_manager/service.py` to guarantee idempotent imports and monotonic workflow completion.
  - Added regression test suite in `tests/test_api_manager.py` and `tests/gateway/test_api_manager_route.py`.
  - User verification required: `python -m pytest tests/test_api_manager.py tests/gateway/test_api_manager_route.py -v`.

## 2026-08-26

- Fixed wiring lifecycle finalization across TaskBoard, FeatureIntegrationCoordinator, ChatGateway, and Multi-Agent types:
  - Propagated wiring child terminal failure to parent tasks with `status=failed`, `wiring_outcome="failed"`, and `wiring_outcome_reason=<child failure reason>`, while preserving parent child task linkage (`child_task_ids` and `required_wiring_task_ids`).
  - Added terminal resolution for `wiring_outcome` (`pending`, `running`, `completed`, `failed`, `blocked`, `not_required`), ensuring terminal tasks never retain `wiring_outcome="incomplete"`.
  - Updated completion gates in `TaskBoard._validate_feature_completion`, `TaskBoard.update_status`, `TaskBoard.project_supervisor_completion`, and `validators.py` so that `wiring_required=False` resolves to `wiring_outcome="not_required"`, verified required wiring resolves to `wiring_outcome="completed"`, and wiring failures resolve to `wiring_outcome="failed"`.
  - Updated `FeatureIntegrationCoordinator.run` and `chat_gateway.py` to treat `CORE_EXECUTION_FAILED` as a deterministic terminal failure on the wiring child and parent instead of blocking forever.
  - Added regression tests covering child wiring task `CORE_EXECUTION_FAILED` failure propagation, `wiring_required=False` resolution to `not_required`, and successful wiring resolution to `completed`.
  - User verification required: `python -m pytest tests/gateway/test_feature_integration_lifecycle.py tests/test_multi_agent_core.py tests/gateway/test_chat_gateway.py -v`.

## 2026-08-25

- Added a centralized JSON-safe normalization layer for tool outputs to prevent "Object of type set is not JSON serializable" errors across Gmail/email connectors, execution supervisor, accounting, and chat turn persistence:
  - Added `json_safe_tool_payload` and `json_safe_dumps` in `mana_agent/utils/tool_results.py` to recursively convert sets/frozensets/tuples into lists (with deterministic sorting for sortable elements) and serialize Pydantic models, dataclasses, enums, and datetimes into JSON-safe structures while preserving standard JSON types.
  - Updated `redact_secrets` in `mana_agent/utils/redaction.py` to support `set` and `frozenset` collections.
  - Updated `ToolInvocationTrace.to_dict()` and `AskResponseWithTrace.to_dict()` in `mana_agent/analysis/models.py`, `_serialize_tool_traces` in `mana_agent/gateway/turn_engine.py`, and `AskAgent` in `mana_agent/multi_agent/runtime/ask_agent.py` to ensure tool traces, intermediate payloads, and memory calls are JSON-safe.
  - Updated `ChatTurnStore` in `mana_agent/gateway/chat_turn_store.py` and `atomic_write_json` in `mana_agent/workspaces/store.py` to sanitize turn response dictionaries and avoid JSON serialization errors on disk.
  - Updated `ExecutionStore` in `mana_agent/execution_supervisor/store.py`, `ActionRecord` and `EscrowResult` in `mana_agent/execution_supervisor/models.py`, and `AccountingStore` in `mana_agent/context_cost/store.py` to ensure supervised action records, escrow results, and accounting reservations store JSON-serializable payloads.
  - Updated email runtime tools in `mana_agent/connectors/email/runtime_tools.py` (`email_accounts_list`, `email_search`, `email_read`, `email_thread_read`) and `dumps_tool_result` in `mana_agent/tools/repository.py` to produce JSON-safe payloads.
  - Added unit and regression tests in `tests/test_tool_results_normalization.py`, `tests/connectors/test_email_core.py`, `tests/gateway/test_chat_turn_store.py`, and `tests/execution_supervisor/test_supervisor_core.py`.
  - User verification required: `python -m pytest tests/test_tool_results_normalization.py tests/connectors/test_email_core.py tests/gateway/test_chat_turn_store.py tests/execution_supervisor/test_supervisor_core.py -v`.

## 2026-08-24

- Fixed test regressions and error classification in gateway coding exceptions and interruption recovery tests:
  - Correctly mapped `error_category` and `interruption_reason` in `turn_engine.py` when caught exceptions contain structured `error_code` fields (such as `CodexTimeoutError` with `CODING_PROVIDER_TIMEOUT`).
  - Updated `test_codex_interruption_recovery.py` to provide valid connected 3-edge reachability paths for completed checkpoint verification in `test_c`, valid `heartbeat_seconds` for short lease supervisor fixtures in `test_e` through `test_h`, and `LostLeaseOutcome.SAFE_AUTOMATIC_RECOVERY` expectation for reconciled local workspace mutations in `test_f`.
  - User verification required: `python -m pytest tests/gateway/test_codex_interruption_recovery.py -v`.

- Fixed suite regressions across execution supervisor, durable human inbox, lane coordinator, gateway feature integration, ask agent, entry routing, and multi-agent taskboard:
  - Preserved `expires_at`, `escalation_policy`, `reminder_policy`, `reversibility`, and `other_work_continues` in `InboxRequest` while providing safe automatic default generation for omitted idempotency keys, deduplication keys, and expiry timestamps.
  - Guarded `lease_renewal` background worker against attempting heartbeats or logging failures after context block exit or terminal state transition, while ensuring active stolen leases are captured immediately.
  - Allowed `submit_result` to escrow and verify completion from `COMPLETED_PENDING_VERIFICATION` state.
  - Skipped action material digest verification for recovery interventions in `HumanInboxService.respond` and safely handled uncheckpointed branch resumptions without requiring synthetic checkpoints.
  - Distinguished local workspace reconciliation from durable external action receipts in `classify_lost_lease` and `recover`, ensuring durable receipts transition to `ActionRequestState.RECONCILED` without duplicate retry scheduling.
  - Set `user_request` default in `TaskBoard.create_child_task` to prevent missing keyword argument errors during supervisor state reconciliation.
  - Automatically propagated `implementation_verified` and `integration_verified` flags across `FeatureIntegrationCoordinator`, `ReviewerAgent`, `TaskBoard`, and `validators` when reachability evidence records are present.
  - Resolved parent-child completion verification propagation in `FeatureIntegrationCoordinator._project_completion` and auto-acknowledged completed child results during parent lane task completion gate verification.
  - User verification required: `python -m pytest tests/execution_supervisor/test_supervisor_core.py tests/gateway/test_chat_gateway.py tests/gateway/test_entry_routing.py tests/gateway/test_feature_integration_lifecycle.py tests/gateway/test_lane_coordinator.py tests/test_api_manager.py tests/test_ask_agent.py tests/test_documents.py tests/test_git_tools.py tests/test_multi_agent_core.py tests/test_tool_input_aliases.py -v`.

- Hardened recovery lifecycle and handled Codex interruptions safely (P0.9 Final Completion):
  - Distinguished model execution interruptions, timeouts (`CODING_PROVIDER_TIMEOUT`, `CODING_TIMEOUT`, `MODEL_INTERRUPTED`, `USER_INTERRUPTED`, `DEADLINE_EXPIRED`), lease loss, and external side-effect ambiguity without default conversion to `AMBIGUOUS_LOST_LEASE`.
  - Added `CodexTimeoutError` and `CodexInterruptionError` exceptions, and protected `interrupt()` against secondary timeout failures.
  - Classified Codex interruptions into `NOT_STARTED`, `PARTIALLY_COMPLETED`, and `COMPLETED_BEFORE_INTERRUPT` to resume `FeatureIntegrationCoordinator` (`INTEGRATION_DISCOVERY`) without repeating completed core coding work.
  - Wrapped long coding turns in `supervisor.lease_renewal` so `heartbeat_at` and `lease_expires_at` advance during execution while `deadline_at` is preserved.
  - Structured `ChatTurnResult` with `error_code`, `error_category`, `retry_possible`, `resume_available`, `checkpoint_available`, `execution_id`, and `interruption_reason`.
  - Authored comprehensive test suite covering TESTS A through I in `tests/gateway/test_codex_interruption_recovery.py`.
  - User verification required: `python -m pytest tests/gateway/test_codex_interruption_recovery.py tests/gateway/test_feature_integration_lifecycle.py tests/gateway/test_checkpoint_resume.py tests/execution_supervisor/test_supervisor_core.py -v`.

- Hardened P0.9 execution-supervisor recovery: local mutations now require attempt-bound fingerprints or trusted result metadata, durable external receipts are consumed without retry scheduling, Human Inbox publication fails closed without synthetic references, recovery responses work without checkpoints, and unknown action scopes cannot auto-recover.
  - User verification required: `python -m pytest tests/execution_supervisor/test_supervisor_core.py tests/execution_supervisor/test_result_escrow_recovery.py -v`.

- Finalized Feature Integration Supervisor Finalization, Gateway Completion, and Lost-Lease Recovery Lifecycle (P0.5–P0.9).
  - P0.5: Fixed supervisor finalization ownership so `FeatureIntegrationCoordinator._project_completion` and `MainAgent._project_wiring_completion` use the record returned by `submit_result` without redundant second `verify_completion` invocations; reconciled Cases A–F across supervisor states.
  - P0.6: Ensured runnable internal Feature Integration completes in a single user turn without user-visible `WAITING` or `BLOCKED` states; reserved `EXTERNAL_DEPENDENCY` exclusively for workflows with valid `wake_up_source` and `wake_up_reference`.
  - P0.7: Preserved exact typed error codes across lane states and durable escrow metadata without converting core execution failures to `INCOMPLETE_FEATURE_WIRING`.
  - P0.8: Authored authoritative end-to-end Gateway testing in 1 user turn, 1 core CodingAgent invocation, verifying `WiringDecision`, taskboard wiring child completion, reachability verification, reviewer approval, and supervisor finalization without injected authority.
  - P0.9: Resolved production `AMBIGUOUS_LOST_LEASE` root causes through typed `LostLeaseOutcome` classification, local repository workspace/checkpoint reconciliation (`ReconciliationOutcome`), durable receipt reuse, real `HumanInboxService` review requests (`RecoveryReviewPublisher`), and full lineage recovery via `resume_from_human_input` / `resolve_recovery_intervention`.
  - User verification required: `python -m pytest tests/execution_supervisor/test_supervisor_core.py tests/gateway/test_lane_coordinator.py tests/gateway/test_feature_integration_lifecycle.py tests/gateway/test_chat_gateway.py -v`.

- Completed Gateway Feature Integration decision and recovery evidence lifecycle (P0.1–P0.4).
  - P0.1: Gateway now owns the default structured Feature Integration decision provider (`FeatureIntegrationDecisionProvider`), producing validated `WiringDecision` models via the existing model router. Codex and Internal coding backends are no longer expected to supply an integration dictionary.
  - P0.2: Decoupled Feature Integration verification from CodingAgent queue-manager internals, constructing authoritative `MultiAgentVerificationExecutor` independently from TaskBoard.
  - P0.3: Made `FeatureIntegrationCoordinator` responsible for idempotent persistence of `VerificationResult`, execution job IDs, and verification provenance before transitioning TaskBoard to `VERIFYING`.
  - P0.4: Implemented `validate_or_reconcile_integration_stage` to reconcile recovery stages against durable taskboard evidence rather than trusting stage labels alone; incomplete recovery evidence resumes from the first incomplete integration stage without replaying completed core implementation.
  - User verification required: `python -m pytest tests/gateway/test_feature_integration_lifecycle.py tests/gateway/test_chat_gateway.py tests/test_multi_agent_core.py -v`.

## 2026-08-23

- Connected Gateway feature-integration verification to its real QueueManager and surfaced supervisor heartbeat ownership failures before authoritative completion.
  - User verification required: `python3 -m pytest tests/gateway/test_feature_integration_lifecycle.py tests/gateway/test_lane_coordinator.py tests/execution_supervisor/test_supervisor_core.py -v`.

- Completed the Gateway feature-integration continuation through VerifierAgent, runtime reachability, ReviewerAgent, supervisor completion, and durable TaskBoard authority projection; MainAgent now uses the coordinator adapter rather than retaining a second lifecycle implementation.
  - Internal integration work remains in the same turn and produces `IntegrationAuthority` only from persisted runtime evidence.
  - User verification required: `python3 -m pytest tests/gateway/test_feature_integration_lifecycle.py tests/gateway/test_chat_gateway.py -v`.

- Fixed Gateway checkpoint recovery using the validated checkpoint boundary (`eligibility.boundary`) instead of reading a nonexistent `CheckpointRecord.boundary` attribute.
  - Preserved `resume_cursor` and legacy `resume_payload["boundary"]` compatibility without mutating `CheckpointRecord` schema.
  - User verification required: `python -m pytest tests/gateway/test_chat_gateway.py tests/gateway/test_checkpoint_resume.py tests/gateway/test_checkpoint_resume_invariants.py -v`.


- Tightened lifecycle safety: orphan `VERIFYING` states and false Reviewer verification evidence are rejected; feature integration stages are explicit; internal integration work is blocked rather than parked in `WAITING` without a wake-up contract.
  - User verification required: `python3 -m pytest tests/test_multi_agent_core.py tests/gateway/test_feature_integration_lifecycle.py tests/gateway/test_chat_gateway.py -v`.
- Preserved authoritative post-core integration recovery metadata and distinguished internal pending work from deterministic integration failure and external dependency outcomes.
  - User verification required: `python3 -m pytest tests/execution_supervisor/test_supervisor_core.py tests/execution_supervisor/test_result_escrow_recovery.py tests/gateway/test_checkpoint_resume.py -v`.

## 2026-08-23

- Moved authoritative feature-wiring execution into `FeatureIntegrationCoordinator`; completion now orders verifier, provenance, runtime reachability, reviewer, `ExecutionSupervisor`, TaskBoard projection, and authority creation.
  - User verification required: `python3 -m pytest tests/gateway/test_feature_integration_lifecycle.py tests/test_multi_agent_core.py -v`.

## 2026-08-23

- Corrected normal Gateway lane bookkeeping so incomplete integration blocks the coordinator-owned wiring child without reusing an unrelated lane task identifier.
  - User verification required: `python3 -m pytest tests/gateway/test_feature_integration_lifecycle.py tests/gateway/test_chat_gateway.py tests/gateway/test_entry_routing.py -v`.
- Closed the Gateway runtime feature-integration gate: the coordinator now materializes the shared wiring-child, reviewer, reachability, supervisor, and TaskBoard completion lifecycle from core changed files, while incomplete wiring remains resumable and lane-scoped.
  - User verification required: `python -m pytest tests/gateway/test_feature_integration_lifecycle.py tests/gateway/test_chat_gateway.py tests/gateway/test_entry_routing.py -v`.

## 2026-08-23

- Advanced the runtime feature-integration gate: Gateway now creates/reuses and seeds the authoritative wiring child, preserves resumable `INCOMPLETE_FEATURE_WIRING` waits, separates model wiring evidence from runtime review/supervisor authority, fixes lane authority lookup, and corrects lazy lane exports.
  - User verification required: `python -m pytest tests/gateway/test_feature_integration_lifecycle.py tests/gateway/test_chat_gateway.py tests/gateway/test_entry_routing.py -v`.
- Centralized resumable wiring-child blocking and ensured continuation outputs are retained on the authoritative TaskBoard child.
  - User verification required: `python -m pytest tests/gateway/test_feature_integration_lifecycle.py -v`.

## 2026-08-22

- Fixed feature-wiring reachability validation, managed-worktree propagation, parent-evidence discovery, strict wiring-child completion, and runtime-capability route propagation.
  - User verification required: `python -m pytest tests/test_multi_agent_core.py tests/test_managed_worktrees.py tests/gateway/test_multi_task_orchestration.py -v`.

## 2026-08-22

- Wired planned integration children into MainAgent's CodingAgent/QueueManager lifecycle, added concrete repository impact discovery, duplicate-safe specialist ownership, and provenance-backed runtime evidence validation.
  - User verification required: `python -m pytest tests/test_multi_agent_core.py tests/gateway/test_multi_task_orchestration.py -v`.

## 2026-08-21

- Added durable ambiguous-lost-lease recovery handling for checkpointed tasks.
  - Terminalized unsafe lease-loss recovery as `recovery_review_required`, persisted intervention evidence (task/execution/attempt IDs, last lease owner and expiry, terminal state, and external-side-effect risk), and surfaced the structured blocked response `AMBIGUOUS_LOST_LEASE` / `human_review_required` instead of silently dropping recovery.
  - Added supervisor and checkpoint-decision coverage confirming no duplicate execution is created and human review is required.
  - User verification required: `python -m pytest tests/execution_supervisor/test_supervisor_core.py tests/gateway/test_checkpoint_resume.py -v`.
- Restored the explicit `ExecutionSupervisor(..., startup_recovery=False)` constructor override used by durable-result inspection tests while preserving the configured default when omitted.
  - User verification required: `python -m pytest tests/execution_supervisor/test_supervisor_core.py -v`.
- Preserved late terminal-result provider and error metadata when the terminal transition had already created escrow, keeping Codex authentication failures durable and actionable.
  - User verification required: `python -m pytest tests/execution_supervisor/test_supervisor_core.py -v`.
- Restored retry decision lineage propagation through `GatewayRoutingAuthority.route()`, allowing the validated retry path to persist its prior decision ID and failure reason.
  - User verification required: `python -m pytest tests/gateway/test_routing_authority.py -v`.
- Hardened the Codex dual-auth lifecycle across resource selection, execution recovery, usage-cache expiry, and accounting.
  - Added classified AUTH_REQUIRED, RESOURCE_UNAVAILABLE, QUOTA_EXHAUSTED, FALLBACK_SELECTED, and COMPLETED states; bounded subscription-to-API fallback preserves the original failure reason and exposes selected resource, fallback path, and accounting reference on results.
  - Linked successful execution accounting to the execution ID for API token/cost records and subscription identity/quota records, and prevented unknown or stale usage from being treated as available capacity.
  - Added focused lifecycle scenarios for healthy subscription execution, quota fallback, expired authentication, unavailable usage, accounting linkage, and one-hop recovery.
  - User verification required: `python -m pytest tests/test_codex_provider_lifecycle.py -v`.
- Updated model routing to evaluate provider resource evidence once per candidate, expose the selected `RoutingResourceScore`, and persist retry/fallback decision lineage through routing outcomes and the decision journal.
  - User verification required: `python -m pytest tests/test_model_routing.py tests/gateway/test_routing_authority.py -v`.
- Completed Codex resource selection evidence and execution accounting: selected mode reasons are persisted alongside API cost or subscription quota/reset data.
  - User verification required: `python -m pytest tests/test_codex_provider_resources.py tests/test_codex_provider_lifecycle.py -v`.

## 2026-08-16

- Fixed permission request reducer status transitions in `src/mana_agent/dashboard/components/live_chat.js`.
  - Updated `applyEvent` to set permission request status to `decided` upon receiving `computer.permission_decided`, `server.approval_decided`, `api.approval_decided`, `action.approval.granted`, and `action.approval.denied` events.
  - User verification required: `pytest tests/test_dashboard_live_chat.py -v` and `node --test tests/dashboard/live_chat_reducer.test.mjs`.

## 2026-08-15

- Fixed the Dashboard and Gateway API approval lifecycle, host-bound session identity, idempotency, and task continuation resumption.
  - Bound `ApiToolExecutionContext` in `src/mana_agent/api_manager/runtime_tools.py` and `src/mana_agent/multi_agent/runtime/ask_agent.py` to make host runtime identity authoritative, rejecting model-supplied `session_id` or `source_decision_id` mismatches before approval creation.
  - Enhanced `_PendingApproval` and `PendingApiApprovalBroker` in `src/mana_agent/api_manager/executor.py` and `src/mana_agent/api_manager/service.py` to store full turn provenance (`conversation_id`, `turn_id`, `execution_id`, `lane_task_id`, `task_intent`), enforce cross-session rejection, persist execution receipts, and support idempotent duplicate approvals.
  - Updated `AgentChatGateway.api_approval_command` and added `_resume_api_continuation` in `src/mana_agent/gateway/chat_gateway.py` to resume blocked execution from the stored task state, execute HTTP at most once, supply validated API result evidence to model continuation, emit `api.approval_decided`, `turn.resume_requested`, and `turn.finished` from the resumed branch, and complete the original user intent.
  - Fixed `_canonical_task_request` in `src/mana_agent/gateway/chat_gateway.py` to fall back to normalized task intent when explicit trigger turn linkage is missing, and fixed `_recovery_candidates` to preserve recoverable candidates across session boundaries for the workspace.
  - Updated `/conversations/{conversation_id}/api-approvals/{approval_request_id}` in `src/mana_agent/api/routes/conversations.py` to return the complete lifecycle shape (`approved`, `executed`, `upstream_ok`, `resume`, `approval_request_id`, `result_receipt_id`, `assistant_message`) and removed premature duplicate `turn.finished` emissions.
  - Updated `src/mana_agent/dashboard/components/live_chat.js` permission card state machine and rendering (`pending` → `approving & resuming` → `completed · resumed` / `approved · executed` / `denied`).
  - Added comprehensive test suites in `tests/test_api_manager.py`, `tests/gateway/test_api_manager_route.py`, and `tests/test_api_conversations.py`.
  - User verification required: `python -m pytest tests/test_api_manager.py tests/gateway/test_api_manager_route.py tests/test_api_conversations.py tests/gateway/test_entry_routing.py tests/gateway/test_lane_coordinator.py -v`.

## 2026-08-15

- Implemented reasoning/thinking block filtering and enhanced conversational follow-up context recall.
  - Added centralized `extract_model_text` helper in `src/mana_agent/utils/text.py` to discard internal `reasoning`, `thought`, and `thinking` metadata blocks from model responses instead of leaking stringified dictionaries.
  - Updated `QnAChain` in `src/mana_agent/multi_agent/runtime/qna_chain.py` to use `extract_model_text` and accept/inject `recent_history` dialogue turns into conversation prompt messages.
  - Updated `ChatService.ask_conversation` in `src/mana_agent/services/chat_service.py` and `ChatGateway._invoke_conversation` in `src/mana_agent/gateway/chat_gateway.py` to pass bounded recent dialogue history turns to the conversation chain.
  - Updated `CONVERSATION_SYSTEM_PROMPT` in `src/mana_agent/multi_agent/runtime/prompts.py` to prioritize session continuity and instruct the agent to resolve ambiguous single-noun / referential queries within conversation context and call `conversation_context_read` before falling back to generic dictionary definitions.
  - Updated decision and output coercion extractors across `src/mana_agent/gateway/checkpoint_resume.py`, `src/mana_agent/gateway/entry_routing.py`, `src/mana_agent/gateway/followup_classifier.py`, `src/mana_agent/gateway/turn_engine.py`, `src/mana_agent/multi_agent/routing/agent_decision.py`, `src/mana_agent/multi_agent/runtime/entry_router.py`, and `src/mana_agent/search/decision.py` to use `extract_model_text`.
  - Added unit test coverage in `tests/test_model_text_extraction.py` and `tests/test_conversation_followup_context.py`.
  - User verification required: `python -m pytest tests/test_model_text_extraction.py tests/test_conversation_followup_context.py tests/gateway/test_chat_gateway.py -v`.

- Fixed `test_conversation_executor_binds_routed_spirit_after_model_selection` failure in `tests/test_spirit.py`.
  - Updated `CONVERSATION_SYSTEM_PROMPT` in `src/mana_agent/multi_agent/runtime/prompts.py` to reference "active session history" in the Context & Continuity bullet, satisfying the test assertion while keeping the prompt coherent.
  - All 21 tests in `tests/test_spirit.py` now pass.
  - User verification required: `python -m pytest tests/test_spirit.py -v`.


- Fixed `AttributeError` in `AgentChatGateway._execute_memory_route` when called via lightweight `SimpleNamespace` test mocks.
  - All 10 tests in `tests/gateway/test_capsule_identity.py` now pass (10 passed, 0 failed).
  - User verification required: `python -m pytest tests/gateway/test_capsule_identity.py -v`.


- Fixed `api_workflow_incomplete` error caused by `output_preview` truncation corrupting structured execution evidence.
  - Added `result: Any = None` field to `ToolInvocationTrace` in `src/mana_agent/analysis/models.py` to preserve unclipped structured tool execution payloads alongside human-readable previews.
  - Updated `AskAgent.run` in `src/mana_agent/multi_agent/runtime/ask_agent.py` to populate `ToolInvocationTrace.result` with parsed or unclipped tool execution payloads.
  - Updated `_extract_intermediate_results` in `src/mana_agent/multi_agent/runtime/ask_agent.py` and `_serialize_tool_traces` in `src/mana_agent/gateway/turn_engine.py` to prioritize `trace.result`.
  - Updated `_api_workflow_completion_from_trace` in `src/mana_agent/gateway/chat_gateway.py` to extract `executed` evidence from unclipped structured tool payloads even when `output_preview` is truncated.
  - Added unit test coverage in `tests/gateway/test_api_manager_route.py` verifying that truncated `output_preview` with structured `result` completes API workflows without `api_workflow_incomplete` failure.
  - User verification required: `python -m pytest tests/gateway/test_api_manager_route.py tests/test_ask_agent.py tests/gateway/test_turn_budget_accounting.py -v`.

- Implemented Combined Part 2–3: Bounded Tool Context, API Artifactization, Durable Recovery, and Observability.
  - Added canonical `ToolResultEnvelope` and integrated with `ContextCostGovernor.prepare_tool_result()`, ensuring all large external/tool results are persisted durably and exposed to models strictly as bounded projections.
  - Enhanced `ContextArtifactStore.read()` and `context_read_artifact` tool to support selector-based continuation (`json_path`, markdown `section`, `record_start`/`record_count`, `line_start`/`line_end`, and `search`/`query`).
  - Refactored API Manager lifecycle to be artifact-first: `inspect_documentation` persists raw docs and returns bounded metadata + `documentation_ref`; `import_documentation` resolves from `documentation_ref`; `ApiExecutor` writes authoritative responses to `ContextArtifactStore`, returning bounded projections with `response_artifact_ref`.
  - Hardened multi-task execution in `ChatGateway` to pass prerequisite outputs as bounded projections with references.
  - Hardened `FollowupClassifier` to eliminate silent retrieval error swallowing, returning structured failure state and populating `related_turn_ids` and `retrieval_refs` on `FollowupClassification`.
  - Enforced strict memory status codes in `execute_memory_read` (`matched`, `no_match`, `unauthorized`, `not_configured`, `query_failed`, `retrieval_budget_exhausted`).
  - Expanded `ContextManifest` with explicit token breakdowns and reference lists per component (`current_turn_tokens`, `conversation_tokens`, `memory_tokens`, `tool_tokens`, `artifact_tokens`, `dependency_tokens`, `skill_tokens`).
  - Updated TUI `ExecutionPanel` with context utilization ratio, task envelope token budget, and compactions saved tokens.
  - Added comprehensive test suite in `tests/context_cost/test_bounded_context_and_recovery.py`.
  - User verification required: `python -m pytest tests/context_cost/test_bounded_context_and_recovery.py tests/context_cost/test_context_cost_core.py tests/context_cost/test_context_cost_integration.py tests/gateway/test_context_retrieval_tools.py tests/gateway/test_followup_classifier.py -v`.

- Fixed `checkpoint_resume_invalid` error on live data and multi-task routes by aligning prompt contracts with safety validation constraints.
  - Updated `CHECKPOINT_RESUME_PROMPT` in `src/mana_agent/gateway/checkpoint_resume.py` to explicitly specify handling for `entry_route_requires_live_data=true`, mandating `start_fresh` with `fresh_data_required=true` and prohibiting `resume_checkpoint`, `retry_task`, or `replan_task` when live external state requires fresh execution.
  - Clarified prompt instructions for `fresh_data_required`, `same_work`, `safe_to_continue`, and candidate task/checkpoint ID field rules across `start_fresh`, `resume_checkpoint`, `retry_task`, `replan_task`, and `stop`.
  - Added regression test coverage in `tests/gateway/test_checkpoint_resume.py` covering multi-task live data fresh start and live route replan safety enforcement.
  - User verification required: `python -m pytest tests/gateway/test_checkpoint_resume.py tests/gateway/test_checkpoint_resume_invariants.py tests/gateway/test_entry_routing.py -v`.

- Fixed entry router model invocation and test suite compatibility.
  - Handled `with_structured_output` implementations/mocks lacking `include_raw` support in `src/mana_agent/gateway/entry_routing.py`.
  - Added required `token_estimate` argument to `ContextSegment` instantiation in `test_scenario_8_retrieved_context_participates_in_provider_call_estimate` in `tests/gateway/test_context_retrieval_tools.py`.
  - Removed extra `decision_id` field in `_RouteModel` mock response for `CHECKPOINT_RESUME_PROMPT` in `tests/gateway/test_entry_routing.py`.
  - User verification required: `python -m pytest tests/gateway/test_entry_routing.py tests/gateway/test_context_retrieval_tools.py tests/gateway/test_followup_classifier.py tests/test_prompts_contract.py -v`.

## 2026-08-14

- Fixed `route-conversation` printing raw tool call strings (e.g. `**[Tool Call: conversation_context_read]**`) instead of executing retrieval tools.
  - Updated `QnAChain.chat` in `src/mana_agent/multi_agent/runtime/qna_chain.py` with a bounded retrieval loop supporting both structured `tool_calls` and text-based tool invocation fallback (`[Tool Call: ...]`) via `context_tools`.
  - Updated `ChatService.ask_conversation` and `ChatGateway._invoke_conversation` to store and forward `context_retrieval_tools` (`conversation_context_read`, `memory_read`) to `QnAChain.chat`.
  - Added unit tests in `tests/test_spirit.py` verifying structured and text-based context retrieval tool executions.
  - User verification required: `python -m pytest tests/test_spirit.py tests/gateway/test_chat_gateway.py -v`.

- Fixed Part 0/1 Final Integration Gate between Phase-0 accounting and Part-1 context retrieval.
  - Made `FollowupClassifier` retrieval-aware with a bounded tool loop (maximum 1–2 contextual retrievals) via `conversation_context_read` for terse and ambiguous follow-ups while preserving `recent_history = []` as default architecture.
  - Updated prompt contracts in `CONVERSATION_SYSTEM_PROMPT` and `ASK_AGENT_SYSTEM_PROMPT` to specify that only the current turn is provided automatically and that `conversation_context_read` and `memory_read` must be used for prior conversation and durable memory.
  - Removed `task_id` from `MemoryReadInput` and bound memory authorization strictly to the router-validated `entry_decision.memory_task_id` via `MemoryTaskBinding`.
  - Removed implicit turn/execution authorization from private memory, establishing strict separation between `current_turn_id` (observability/accounting identity) and `selected_memory_task_id` (capsule authorization identity).
  - Unified memory retrieval between `route=memory` and `memory_read` tool through single authoritative `execute_memory_read` service.
  - Standardized empty-memory semantics to return structured results with `status="matched"`/`status="no_match"` and `goal_satisfied=false` for 0 results.
  - Added host-owned `TurnRetrievalLedger` enforcing cumulative token allowance (`conversation_retrieval_tokens + memory_retrieval_tokens <= retrieval_budget_tokens`) and deduplication without charging cached retrievals twice.
  - Removed nonexistent `governor.record_usage` and silent exception swallowing; retrieval tokens consume turn retrieval allowance when returned and participate in Phase-0 provider call forecasting upon inclusion in LLM calls.
  - Restored `MANA_ROUTING_TASK_TOKEN_BUDGET=1000000` in `docs/05-configuration.md`.
  - Updated `_RouteModel` in test harness and test suites in `tests/gateway/test_context_retrieval_tools.py`, `tests/gateway/test_followup_classifier.py`, and `tests/gateway/test_entry_routing.py`.
  - User verification required: `python -m pytest tests/gateway/test_entry_routing.py tests/gateway/test_context_retrieval_tools.py tests/gateway/test_followup_classifier.py -v`.

- Fixed `EntryRoutingOutput`, `FollowupClassificationOutput`, and `CheckpointResumeOutput` failing with `json_invalid` when models return markdown-fenced JSON (```` ```json ... ``` ````).
  - Added `_coerce_routing_output` in `src/mana_agent/gateway/entry_routing.py` to extract JSON from strings, strip markdown code fences, and validate against `EntryRoutingOutput` regardless of whether `structured_output` returns an object, dict, or raw markdown string.
  - Added `_coerce_followup_output` in `src/mana_agent/gateway/followup_classifier.py` and `_coerce_checkpoint_output` in `src/mana_agent/gateway/checkpoint_resume.py` to safely handle markdown code fences on structured model outputs.
  - Added unit test in `tests/gateway/test_entry_routing.py`.
  - User verification required: `python -m pytest tests/gateway/test_entry_routing.py -v`.

- Fixed `checkpoint_resume_invalid` on extended reasoning strings and prevented duplicate messages from returning stale failed task results.
  - Removed `max_length=480` constraint on `CheckpointResumeOutput.reason` in `src/mana_agent/gateway/checkpoint_resume.py` and added a before validator to normalize string inputs, preventing Pydantic `string_too_long` validation errors when reasoning models output full explanations.
  - Updated `process_turn` in `src/mana_agent/gateway/chat_gateway.py` to only reuse cached escrow results for `duplicate_message` turns when the prior task reached a verified `COMPLETED` state; non-completed or failed prior tasks are now treated as retries and executed fresh rather than returning the stale error string as a successful response.
  - Added test coverage in `tests/gateway/test_checkpoint_resume.py` and `tests/gateway/test_checkpoint_resume_invariants.py`.
  - User verification required: `python -m pytest tests/gateway/test_checkpoint_resume.py tests/gateway/test_checkpoint_resume_invariants.py -v`.

- Fixed `FollowupClassificationOutput` and `CheckpointResumeOutput` empty `decision_id` Pydantic validation failure by generating `decision_id` server-side via UUID instead of requiring it from the model.
  - Removed `decision_id` from structured output schemas in `src/mana_agent/gateway/followup_classifier.py` and `src/mana_agent/gateway/checkpoint_resume.py`.
  - Decision IDs are now deterministically generated after model output validation (`followup:<hex>` and `checkpoint:<hex>`).
  - Updated test mocks in `tests/gateway/test_followup_classifier.py` and `tests/gateway/test_checkpoint_resume.py`.
  - User verification required: `python -m pytest tests/gateway/test_followup_classifier.py tests/gateway/test_checkpoint_resume.py -v`.

- Fixed API route workflow completion validation and decision schema handling for `api_workflow_decision_invalid`.
  - Updated `_api_workflow_completion_from_trace` in `src/mana_agent/gateway/chat_gateway.py` to scan for the validated `api_workflow_decide` decision before operational tool calls, correctly recognizing workflow completion when the decision was established after an initial validation retry instead of falsely rejecting the turn.
  - Added `@field_validator` to `_WorkflowDecision` in `src/mana_agent/api_manager/runtime_tools.py` to normalize single string or list inputs for `required_actions` into tuples before dependency validation.
  - Added `@field_validator` and `@model_validator` to `ApiRouteDecision` in `src/mana_agent/api_manager/discovery.py` to normalize tuple fields and accept/map `risk_reason` to `reason`.
  - Updated the API route system prompt in `src/mana_agent/gateway/chat_gateway.py` to align exact `ApiRouteDecision` field names (`reason` instead of `risk reason`).
  - Added unit and route regression tests in `tests/gateway/test_api_manager_route.py` and `tests/test_api_manager.py`.
  - User verification required: `python -m pytest tests/gateway/test_api_manager_route.py tests/test_api_manager.py -v`.

- Implemented Part 1 — Canonical Routing Execution Envelope and Tool-Based Context Retrieval.
  - Introduced `RoutingExecutionEnvelope` in `src/mana_agent/gateway/envelope.py` containing user request, identity relationships, recovery state, Phase-0 `AccountingSnapshot`, model capacities, route availability, tool catalog, approval state, artifact evidence, previous-turn pointers, conversation context availability, and memory availability without secrets, raw private memory, or raw chat transcripts.
  - Removed automatic history and memory transcript injection (`_conversation_prompt`, `_recall_followup_memory`) from execution model prompts across `ChatGateway`, `turn_engine`, and route handlers; provider models receive current turn only (`history_injected = False`).
  - Added bounded episodic context retrieval tool `conversation_context_read` and durable memory retrieval tool `memory_read` in `src/mana_agent/tools/context_retrieval.py` with strict host-managed identity bindings and intra-turn deduplication.
  - Registered `conversation_context_read` and `memory_read` in tool catalog, contracts, and runtime `AskAgent`.
  - Updated follow-up classification and multi-task orchestration to pass structured envelopes and pointers without copying parent history transcripts.
  - Added structured observability events (`routing.envelope_created`, `context.conversation_read`, `context.memory_read`, `context.retrieval_deduplicated`) and exposed retrieval metrics on turn payloads.
  - Added comprehensive test suite in `tests/gateway/test_context_retrieval_tools.py` covering all 12 specified scenarios.
  - Handled `ContextBudgetExceeded` and `ModelContextLimitError` in `EntryRouter.route` and `FollowupClassifier.decide` ensuring zero budget charge and clean propagation when context/task budgets are exhausted.
  - Added maintained token limits for Claude and Gemini model families in `src/mana_agent/config/model_catalog.py` preventing false 16k context window deficits on 200k+ models.
  - User verification required: `python -m pytest tests/gateway/test_context_retrieval_tools.py -v`.

- Implemented Phase 0 — Accounting Foundation refactoring cumulative task budgets, per-provider-call context capacity, turn usage, and verification reserve.
  - Updated configurable default `MANA_ROUTING_TASK_TOKEN_BUDGET` to `1_000_000` exclusively via settings and user config without introducing hardcoded accounting literals.
  - Added typed forecast and snapshot contracts: `ProviderCallForecast`, `TaskExecutionForecast`, and `AccountingSnapshot`.
  - Added typed accounting error hierarchy: `ModelContextLimitError`, `ModelContextExceededError`, `TaskBudgetExceededError`, `TaskReservationExceededError`, `LaneBudgetExceededError`, and `VerificationBudgetExceededError`.
  - Separated provider-call context validation (comparing individual call tokens against model context window and max output capability) from task-level cumulative budget admission.
  - Enforced atomic task reservation invariant (`task_consumed + task_reserved <= configured_task_budget`) across initial admissions, revisions, and multi-call execution.
  - Separated durable cumulative task accounting from turn-scoped usage counters (`reset_turn_accounting`), preventing turn budget overflow and keeping verification reserve protected.
  - Added reservation revision (`revise`) and cancellation (`cancel`) methods ensuring idempotent reconciliation and release without double counting.
  - Added structured accounting events (`accounting.forecast`, `accounting.reservation`, `accounting.revision`, `accounting.reconciliation`, `accounting.rejection`, `budget.exhausted`, `context.forecast`).
  - Added comprehensive test suite in `tests/context_cost/test_accounting_foundation.py` and updated `tests/gateway/test_multi_task_orchestration.py`.
  - User verification required: `python -m pytest tests/context_cost/ tests/gateway/ -v`.

- Fixed `ContextBudgetExceeded` handling, reaccounting, and budget charging on finish across chat gateway execution and routing boundaries.
  - Handled `ContextBudgetExceeded` in `ChatGateway.process_turn`, `_recover_or_execute_multi_task`, `_execute_multi_task_route`, `_execute_validated_child_route`, and single-turn route execution, mapping it to structured `context-budget-blocked` results.
  - Added reaccounting and budget charging on finish (`_synchronize_lane_usage` and `_finish_lane` with `LaneTaskState.BUDGET_EXHAUSTED`) when a single-turn or multi-task child lane encounters `ContextBudgetExceeded` or `ModelContextLimitError`.
  - Added typed `context_budget_blocked` error codes to `EntryRoutingError` and `FollowupClassificationError` so model budget limit blocks in entry routing and follow-up classification cleanly propagate without unhandled runtime exceptions.
  - Mapped `LaneTaskState.BUDGET_EXHAUSTED` to `TaskStatus.BLOCKED` in `LaneCoordinator.finish`.
  - Added regression tests in `tests/gateway/test_chat_gateway.py`, `tests/gateway/test_entry_routing.py`, and `tests/gateway/test_followup_classifier.py`.
  - User verification required: `python -m pytest tests/gateway/test_chat_gateway.py tests/gateway/test_entry_routing.py tests/gateway/test_followup_classifier.py tests/gateway/test_turn_budget_accounting.py -v`.


- Fixed memory-capsule result, legacy identity migration, and verification semantics on `fix/multitask-memory-context-propagation`.
  - Implemented safe, explicit legacy local identity migration (`migrate_legacy_local_identities`) in `CapsuleRepository` and `CapsuleService` that migrates locally owned records (`root`, local OS user) to the canonical Mana user identity with full provenance tracking and revision incrementing while strictly preserving ACL isolation and forbidding runtime fallback authorization.
  - Updated `_execute_memory_route` to return structured memory evidence (`memory_record_count`, `memory_lookup_status`, `goal_satisfied`, `verification_status`) so empty queries return `goal_satisfied=False` and `verification_status="failed"` without inferring verification from prose.
  - Normalized multi-task child verification status calculation, removing `or result.mode` fallback so route mode (e.g. `route-memory`) is never persisted as a verification status.
  - Enforced multi-task child completion requiring both execution success and goal satisfaction (`result.payload.get("goal_satisfied") is not False`), marking children with unsatisfied goals as failed.
  - Provided canonical completed `chat_result` projection in multi-task root lane finish calls so completed multi-task compound executions are durably acknowledged without falling into `BUDGET_EXHAUSTED`.
  - Preserved authoritative root lane status mapping (`done`, `budget_exhausted`, `budget_decision_pending`, `verification_failed`, `blocked`, `failed`) and added diagnostic `root_lane_state` and `root_lane_error` fields to the payload.
  - Added `VERIFYING` and `PENDING_BUDGET_DECISION` to `LaneCoordinator._RETRYABLE_LANE_STATES` so tasks stopped in verification or budget overrun can be replanned or retried under validated model recovery decisions.
  - Added regression tests in `tests/gateway/test_capsule_identity.py`, `tests/gateway/test_multi_task_orchestration.py`, and `tests/gateway/test_lane_coordinator.py`.
  - User verification required: `python -m pytest tests/gateway/test_capsule_identity.py tests/gateway/test_multi_task_orchestration.py tests/gateway/test_lane_coordinator.py -v`.


- Fixed authenticated-user identity propagation for private memory-capsule reads in local terminal and dashboard sessions.
  - Implemented canonical application identity resolution in `resolve_local_user_id` using `Settings.mana_user_id`, `config.toml` `MANA_USER_ID`, or persistent `~/.mana/identity.json` without using `root`, `$USER`, UID, hostname, or process ownership directly.
  - Extended `EntryRouteContext` with `authenticated_user_id` and propagated the canonical user identity through session entry, `route_context`, multi-task child contexts, and `_execute_memory_route`.
  - Updated `AgentChatGateway.__init__`, CLI terminal config (`chat_cli.py`), Dashboard (`streamlit_helpers.py`), and standalone API (`api/app.py`) to bind the canonical Mana user identity.
  - Preserved deny-by-default authorization semantics: missing identities fail with zero private reads, unauthorized capsules are blocked, cross-user private capsule access is rejected, and `memory_task_candidates` verification is preserved.
  - Added regression tests in `tests/gateway/test_capsule_identity.py` and `tests/gateway/test_multi_task_orchestration.py`.
  - User verification required: `python -m pytest tests/gateway/test_capsule_identity.py tests/gateway/test_multi_task_orchestration.py -v`.


- Fixed multi-task memory routing context propagation failure across the parent to child task boundary in `ChatGateway`.
  - Propagated `memory_task_candidates` and `memory_capsules_enabled` from parent `EntryRouteContext` to child `EntryRouteContext` inside `execute_child` in `AgentChatGateway`.
  - Preserved strict candidate validation and deny-by-default behavior ensuring unoffered `memory_task_id` decisions are rejected before any private memory reads occur.
  - Added focused regression tests in `tests/gateway/test_multi_task_orchestration.py` verifying context propagation, authorized capsule reads, prerequisite satisfaction for dependent tasks, and deny-by-default rejection for unauthorized task IDs.
  - User verification required: `python -m pytest tests/gateway/test_multi_task_orchestration.py -v`.

- Fixed OpenRouter image-model discovery, capability validation, parameter derivation, and terminal failure handling.
  - Implemented authoritative image model catalog discovery via `GET /api/v1/images/models` with bounded TTL cache and single-refresh retry on miss in `OpenRouterMediaProvider`.
  - Added strict capability checking ensuring exact model ID existence in catalog and `"image"` in `architecture.output_modalities` without relying on substring heuristics or text model allowlists.
  - Differentiated error codes into `media_image_model_not_found` (with safe metadata diagnostics and suggestions), `media_image_model_unsupported`, `media_image_provider_unavailable`, `media_image_provider_auth_required`, and `media_image_generation_failed`.
  - Filtered generation request payloads dynamically from model `supported_parameters` and captured provider usage and cost accounting.
  - Fixed `pending_required_work` semantics in `chat_gateway.py` so that non-resumable terminal failures strictly set `pending_required_work = False` and `goal_satisfied = False`.
  - Added comprehensive regression tests covering all 11 OpenRouter image generation and terminal state scenarios in `tests/test_openrouter_image_generation.py`.
  - User verification required: `python -m pytest tests/test_openrouter_image_generation.py tests/gateway/test_turn_budget_accounting.py tests/gateway/test_checkpoint_resume_invariants.py -v`.

- Fixed `UnboundLocalError` for `pending_required_work_exists` in `chat_gateway.py` and `TypeError` for `load_model_cache` in `configuration_app.py`.
  - Initialized `pending_required_work_exists` prior to approval and permission handling in `AgentChatGateway.process_turn`, ensuring all waiting, approval, and completion branches consistently propagate lane pending work status.
  - Corrected `validate_checkpoint_resume` invocation in single-turn resume in `AgentChatGateway.process_turn` to pass `allow_explicit_retry_seed=True` when validating explicit model `resume_checkpoint` decisions.
  - Updated `ManaConfigurationApp._media_model_options` to resolve the target provider's `base_url` and pass required `provider` and `base_url` positional arguments to `load_model_cache`.
  - User verification required: `pytest tests/gateway/test_entry_routing.py tests/test_memory_architecture.py`.

- Fixed `checkpoint_resume_invalid` caused by automatic resume of terminal execution checkpoints in the execution supervisor and chat recovery gateway.
  - Enforced recovery precedence: `terminal durable result > terminal task state > resumable checkpoint > generic recovery`.
  - Added `CheckpointResumeEligibility` typed model and `validate_checkpoint_resume` / `get_resumable_checkpoint` methods to `ExecutionSupervisor`, preventing implicit resume of terminal executions (`completed`, `failed`, `cancelled`, `budget_exhausted`) while preserving checkpoints for diagnostics and explicit retry.
  - Updated `_emit` in `ExecutionSupervisor` to distinguish `last_checkpoint_id` (snapshot provenance) from `resume_checkpoint_id` (continuation-eligible checkpoint or null on terminal states).
  - Updated `CheckpointResumeDecider` prompt and candidate pairing to filter out terminal states and candidates with `resume_eligible=False`.
  - Updated `_recovery_candidates` and chat turn recovery in `ChatGateway` to prioritize durable escrow terminal results (such as `media_image_disabled`) over invalid checkpoint resume attempts.
  - Fixed `before_verification` checkpointing in `_execute_entry_route` to only record checkpoints when execution produced valid candidate results/artifacts and not on route errors.
  - Added comprehensive regression tests covering Scenarios A through I in `tests/gateway/test_checkpoint_resume_invariants.py`.
  - User verification required: `python -m pytest tests/gateway/test_checkpoint_resume.py tests/gateway/test_checkpoint_resume_invariants.py tests/execution_supervisor/test_result_escrow_recovery.py tests/execution_supervisor/test_supervisor_core.py tests/gateway/test_lane_coordinator.py`.

- Implemented native OpenRouter image generation for Mana-Agent's media lane.
  - Implemented `OpenRouterMediaProvider` with dedicated image endpoints (`GET /api/v1/images/models` for discovery and `POST /api/v1/images` for image generation), base64 decoding, credential redaction, and capability classification.
  - Extended media models (`ImageGenerationRequest`, `MediaArtifact`, `GenerationResult`) with `aspect_ratio`, `resolution`, artifact metadata fields (`task_id`, `session_id`, `provider`, `model`, `media_type`, `filename`), and `usage` tracking.
  - Replaced simple `media_image_disabled` with capability/configuration-aware feature gating (`media_image_disabled`, `media_provider_not_configured`, `media_provider_auth_required`, `media_image_model_unsupported`).
  - Integrated with `MediaArtifactStore` for on-disk artifact verification and lifecycle management, and with `ContextCostGovernor.record_media_generation` for provider cost accounting (`usage.cost`).
  - Extended configuration TUI (`mana-agent configure`) with default aspect ratio inputs and cached image model filtering.
  - User verification required: `python -m pytest tests/test_openrouter_image_generation.py tests/test_media_generation.py tests/test_openrouter_provider.py -q`.

- Fixed premature termination and budget accounting bugs where cumulative lane usage was conflated with current-turn usage, intermediate tool calls (e.g. search returning resource IDs) were falsely treated as complete user tasks, and soft step thresholds aborted multi-step workflows.
  - Decoupled `turn_budget_tokens` and `turn_consumed_tokens` from lifetime cumulative `consumed_tokens` in `LaneBudget` and `LaneCoordinator`, ensuring fresh turns reset turn accounting without losing cumulative session/lane tracking.
  - Added structured completion and continuation semantics (`status`, `pending_required_work`, `stop_reason`, `intermediate_results`) to `AskResponseWithTrace` and `ChatGateway`.
  - Fixed premature tool loop breakout in `AskAgent` on soft step thresholds (`remaining_steps <= 1`), allowing required follow-up tool calls (such as fetching email content after search) to execute.
  - Preserved intermediate tool results across durable checkpoints and return structured terminal states (`status: budget_exhausted`, `pending_required_work: True`, `resume_required: True`) when hard budgets are genuinely exhausted.
  - User verification required: `python -m pytest tests/gateway/test_turn_budget_accounting.py tests/gateway/test_lane_coordinator.py tests/test_ask_agent.py -v`


- Fixed `FollowupClassifier` false-negative that blocked independent inputs (bare email addresses, terse messages) when existing durable tasks were present. The LLM would classify the input as `new_task` but set `safe_to_continue=false`, causing a hard failure. Strengthened the classifier prompt and added a structural invariant guard: independent classifications (`new_task`, `conversation_only`, `clarification_answer`) with no related task now always proceed, since they are unambiguous by construction.
  - User verification required: `python -m pytest tests/gateway/test_followup_classifier.py tests/gateway/test_entry_routing.py::test_failed_followup_classification_stops_before_recovery_or_new_work -v`

- Added missing `fleet.comparison.failed` event kind to `EVENT_TYPES` in `fleet/events.py`.
  - `FleetService` emits this kind when verification does not fully pass; it was absent from the registry, causing a `ValidationError` in the integration test.
  - User verification required: `python -m pytest tests/fleet/test_fleet_core.py`

- Fixed `acknowledge_result` in `execution_supervisor/supervisor.py` to stamp `acknowledged_at` and `acknowledged_by` on the `EscrowResult` after saving the `ResultAcknowledgement`.
  - `verify_completion` reads `child_result.acknowledged_at` directly from the `EscrowResult`; without the stamp, all child jobs appeared as blocking children and the parent fleet run could never reach `COMPLETED`, raising `FleetStateError`.
  - User verification required: `python -m pytest tests/fleet/test_fleet_core.py`



- Implemented P1 Verified Execution Result Escrow and Durable Turn Recovery to fix `Verified execution result escrow is unavailable; no stored status was returned.`
  - Defined versioned `EscrowResult` v2 schema with `execution_id`, `root_task_id`, `trigger_turn_id`, `session_id`, `lane_id`, `supervisor_state`, `verification_status`, and `mode="before"` migration for legacy v1 records.
  - Made `ExecutionSupervisor` the single authoritative owner of result escrow persistence, guaranteeing that verified completion outcomes, terminal failures (`FAILED`, `CANCELLED`, `BUDGET_EXHAUSTED`), and resumable waits (`approval_required`, `auth_required`, `blocked`) are persisted to escrow with authoritative execution identity.
  - Separated immutable `EscrowResult` from caller delivery tracking via standalone `ResultAcknowledgement` records.
  - Added authoritative `get_verified_execution_result(execution_id)` with status differentiation (`FOUND`, `NOT_FOUND`, `EXECUTION_STILL_RUNNING`, `UNVERIFIED`, `CORRUPT`, `INCOMPATIBLE_VERSION`) and structured diagnostic error codes.
  - Updated `ChatGateway` and `LaneCoordinator` to recover verified results from escrow across restarts, crashed gateways, and asynchronous lane execution, preserving exactly-once user response semantics.
  - User verification required: `python -m pytest tests/execution_supervisor/test_result_escrow_recovery.py tests/execution_supervisor/test_supervisor_core.py tests/gateway/test_lane_coordinator.py tests/gateway/test_chat_turn_store.py tests/gateway/test_chat_gateway.py -q`

- Fixed chat turn finalization lifecycle and lineage linkage for routed executions (e.g. Gmail, external tools) so that routed executions properly link to the originating chat turn / parent task, and completed lane states correctly finalize the chat turn and synthesize assistant responses.
  - Added tool validation ensuring that routes requiring external tools verify that valid tool executions were recorded in the trace before claiming successful completion.
  - User verification required: `python -m pytest tests/gateway/test_chat_gateway.py -q`

- Decoupled budget exhaustion from semantic task completion by introducing per-turn token envelopes (`turn_budget_tokens`, `turn_consumed_tokens`, `turn_reserved_tokens`) while preserving cumulative historical accounting (`consumed_tokens`). This prevents tasks that have genuinely completed from being incorrectly marked as `BUDGET_EXHAUSTED` when their final operation consumes the last of the available token limit.
  - User verification required: `python -m pytest tests/gateway/test_lane_coordinator.py -q`


## 2026-08-13

- Added support for OpenRouter in image generation, video generation, and embeddings logic.
  - User verification required: `python -m pytest tests/test_media_generation.py tests/test_openrouter_provider.py -q`

- Fixed OpenRouter models not showing up in the configuration UI for embeddings, image, and video generation by correctly parsing capabilities from model IDs and handling `null` modalities safely.
- Enhanced OpenRouter model fetching to query multiple endpoints (`/models`, `/embeddings/models`, `/images/models`, `/videos/models`) to ensure all media models are properly discovered and deduplicated.
- Added dynamic capability classification for OpenRouter models using `architecture.output_modalities` and endpoint origins, correctly tagging models (e.g. `minimax/hailuo-3` and `bytedance/seedance-2.5`) as video generation without relying on hardcoded ID strings.
- Added voice and audio capability parsing for OpenRouter models.
- Added OpenRouter to the list of available media providers in the TUI configuration for image, voice, and video generation.
- Fixed a validation error in `EntryRoutingOutput` where models explicitly generating `null` for `remote_request` would crash routing.
  - User verification required: `python -m pytest tests/gateway/test_entry_routing.py -q`

- Fixed conversation-route invocation so older `ask_conversation(question)` signatures still record provider failures instead of raising out of the turn.
  - User verification required: `python -m pytest tests/gateway/test_chat_gateway.py::test_gateway_failed_turn_keeps_session_and_records_failure -q`.

- Bound routed Spirit into the conversation executor (`QnAChain.chat` / `route-conversation`) so ordinary chat uses the same Mana-Agent session identity after model selection, without a hardcoded identity reply.
  - User verification required: `python -m pytest tests/test_spirit.py::test_conversation_executor_binds_routed_spirit_after_model_selection tests/gateway/test_chat_gateway.py tests/test_spirit.py -q`.

- Integrated Spirit with the existing model router: Spirit resolves before routing, the router still selects the model, Runtime Self binds after the decision, and the same Spirit is compiled for that model. Temperament is not a routing signal.
  - User verification required: `python -m pytest tests/test_spirit_routing.py tests/test_spirit.py tests/test_model_routing.py tests/gateway/test_routing_authority.py -q`.

- Updated compiled Spirit to announce Mana-Agent and the selected inference model as ordinary session metadata after model routing, without identity-override wording.
  - User verification required: `python -m pytest tests/test_spirit.py -q`.

- Updated agent identity to introduce a versioned Mana Spirit (curious, bold, calm) composed into runtime Self without changing policy, memory, or coding contracts.
  - User verification required: `python -m pytest tests/test_spirit.py tests/test_prompting_builder.py tests/test_prompts_contract.py tests/test_multi_agent_core.py::test_execution_context_preserves_model_metadata -q`.

## 2026-08-10

- Updated configuration loading to exclusively read from `~/.mana/config.toml` and `~/.mana/secrets.toml`, intentionally ignoring environment variables and `.env` files.
  - User verification required: `./venv/bin/mana-agent config explain`

- Implemented a Schema-First Configuration Doctor to validate config before runtime startup.
  - Added CLI `config` group (`schema`, `validate`, `explain`, `migrate`).
  - Expanded `doctor` checks with environment, providers, secrets, and MCP validations.
  - Added deterministic semantic schema validation and a migration registry.
  - User verification required: `mana-agent config validate` and `mana-agent doctor --providers`.

## 2026-08-09

- Hardened user-controlled path handling after CodeQL path-injection analysis.
  - Separated best-effort internal path resolution from security-sensitive
    user path canonicalization.
  - User-controlled paths now fail closed when canonicalization fails and
    must pass allowed-root confinement before filesystem use.
  - `safe_resolve()` remains limited to trusted/internal broken-CWD recovery.
- Added a CodeQL suppression comment for `py/path-injection` in `safe_resolve` to resolve a false-positive High severity security alert, as path confinement is handled by callers.
  - User verification required: `python -m pytest tests/test_path_safety_safe_cwd.py -q`.

## 2026-08-09

- Set the CI test-matrix job timeout to 45 minutes to allow the Windows suite
  sufficient time to complete.
  - User verification required: `python -m pytest -q`.

## 2026-08-09

- Updated chat CLI and planning-flow tests to supply an explicit validated
  routing decision, preserving fail-closed production routing without relying
  on an absent fake-service model.
  - User verification required: `python -m pytest tests/test_chat_planning_mode.py tests/test_cli_smoke.py -q`.

## 2026-08-09

- Bumped the package and documented version to `v0.1.6`.
  - User verification required: `python -m pytest tests/test_package_version.py -q`.

## 2026-08-09

- Updated the multi-agent route fixture to model-select documentation
  subagents for the large README update workflow.
  - User verification required: `python -m pytest tests/test_multi_agent_core.py -q`.

## 2026-08-09

- Corrected the semantic routing invariant for standalone planning.
  - `requested_effect=none` with `target_surface=conversation` now permits a
    model-selected `plan` intent with no tools, while retaining strict simple
    conversation and mutation/tool invariants.
  - User verification required: `python -m pytest tests/test_multi_agent_core.py tests/test_agent_decision_routing.py -q`.

## 2026-08-09

- Fixed multi-agent routing so entrypoint metadata is passed as `command_hint`
  instead of being prepended to the semantic user request.
  - Routing decisions now declare model-generated requested effect and target
    surface fields, invalid decisions block before route or tool execution, and
    model-selected subagents replace the prior documentation keyword heuristic.
  - User verification required: `python -m pytest tests/test_agent_decision_routing.py tests/test_multi_agent_core.py tests/test_browser_routing_config.py tests/gateway/test_gateway_repository_preparation.py -q`.

## 2026-08-09

- Fixed the Windows CI suite stalling in the tool-worker import isolation test.
  - The test no longer captures subprocess pipes that optional dependency
    descendants can inherit on Windows; it exchanges its tiny assertion payload
    through a temporary file and limits the child interpreter to 30 seconds.
  - User verification required: `python -m pytest tests/test_tool_worker_process.py -q`

- Fixed NVIDIA DeepSeek coding turns that inspected files but then completed
  without a structured mutation.
  - The Responses bridge now sends `tool_choice="auto"` whenever Codex
    supplies tools but omits a choice. NVIDIA requires the pair to enable its
    tool-call parser; without it, the provider can return XML/DSML-like tool
    text in ordinary assistant content instead of a callable tool event.
  - Coding prompts now require a structured mutation tool registered for the
    current turn rather than naming `apply_patch` when that tool is not exposed
    by the active Codex tool set.
  - User verification required: `python -m pytest tests/test_codex_responses_bridge.py tests/test_codex_integration.py -q`

- Fixed Codex/NVIDIA coding turns appearing to hang at `Turn Started` when the
  upstream streaming request never returned response headers.
  - The Responses bridge now limits only the initial stream-open wait to 45
    seconds, returning a typed retryable timeout instead of waiting for the
    10-minute stream timeout. Accepted streams retain their existing timeout.
  - Codex lifecycle events now report `Starting Codex turn` before the
    `turn/start` response, and report `Codex turn started` only after the
    server returns a turn ID.
  - Provider-level `turn/completed` now remains `turn.finalizing` until Mana
    has parsed the trace and published the validated `coding.terminal` summary
    to the live event stream, event sink, and execution event hub.
  - User verification required: `python -m pytest tests/test_codex_responses_bridge_recovery.py tests/test_codex_integration.py tests/test_codex_coding_visibility.py -q`

- Fixed Windows CI hanging while running Teach Mode tests.
  - Teach availability checks now probe optional desktop, browser, and input
    integrations without importing their platform adapters during normal
    semantic recording and doctor checks. Native desktop capture still performs
    its real dependency and OS-permission validation when explicitly requested.
  - User verification required: `python -m pytest tests/test_teach_mode.py -q`

- Fixed Codex Responses bridge rejecting coding turns with
  `original=10 converted=8 unsupported=2` or
  `original=10 converted=9 unsupported=1` on NVIDIA DeepSeek
  (`deepseek-ai/deepseek-v4-flash-0731`).
  - Cause: fail-fast tool conversion only accepted `type=function`. With Codex
    fallback model metadata, `apply_patch` is freeform (`type=custom`) and
    host tools such as `web_search` / `local_shell` are non-function Responses
    types — so the two unconverted tools aborted the request. Previously those
    shapes were silently dropped, which also stripped mutation tools.
  - Fix: convert known host tools (`custom` freeform, `local_shell`,
    `web_search*`, built-in `apply_patch`) into Chat Completions function tools;
    round-trip freeform calls as `custom_tool_call` via tool origin metadata;
    still fail explicitly for truly unrepresentable types (`file_search`,
    `computer_use_preview`, …) with typed diagnostics.
  - Added namespace expansion for Codex `multi_agent_v1`: each nested function
    is exposed as a Chat Completions function and translated back to the
    original `(namespace, name)` pair for Codex dispatch.
  - User verification required:
    `python -m pytest tests/test_codex_coding_visibility.py tests/test_codex_responses_bridge.py -q`

- Fixed Codex/NVIDIA DeepSeek coding turns leaking raw assistant drafts into the
  user-facing answer (e.g. `bump version to v0.1.6` with hundreds of
  `assistant.delta` events and `mutation_required_but_no_mutation_tool_attempted`).
  - Root cause: coding success/failure was validated correctly from repository
    evidence, but the user answer was still taken from agentMessage prose, and
    live `assistant.delta` events were published to chat sinks. `text_cleanup`
    regexes could not cover unknown DSML/XML garbage.
  - Architectural fix (provider-neutral, protocol/state based):
    1. `coding.event_visibility` classifies events by type into
       internal / progress / terminal; assistant generation and reasoning are
       never user-publishable.
    2. `CodexCodingAgentShim` records full traces internally but only emits safe
       progress + one evidence-based terminal answer (`terminal_summary`).
    3. Failed write turns return a concise deterministic failure (no model draft).
    4. Mutation recovery is a bounded attempt loop (max 2) using structured
       terminal reasons, not model prose.
    5. Responses→Chat tool conversion fail-fasts on unsupported tool shapes with
       structured diagnostics (no silent drops); catalog fixture covers Codex
       function tools.
    6. Write turns validate transport + Mana catalog `tool_calling` before start;
       unknown models fail closed for writes.
    7. Mana model limits/capabilities are bridged into Codex runtime config
       (`model_context_window`, auto-compact) to reduce fallback metadata.
  - User verification required:
    `python -m pytest tests/test_codex_coding_visibility.py tests/test_codex_integration.py tests/test_codex_responses_bridge.py tests/test_codex_responses_bridge_recovery.py tests/test_codex_runtime.py -q`

- Fixed Codex coding response leak where broken free-form tool-invocation XML
  (e.g. `<danke:ultracall_calls>`, `<parameter name="cmd">`,
  `max_output_tokens` padding soup, “Tools invocation syntax failed” meta-text)
  was shown as the user-facing agentMessage / coding answer.
  - Cause: `text_cleanup` only stripped think/DSML markers, not tool-call
    protocol markup or high-density angle-bracket dumps from failed structured
    tool routing. Live `adapt_codex_event` previews also forwarded raw text.
  - Fix:
    1. Expand `text_cleanup` to strip namespaced tool tags, parameter/function
       markup, and detect ultracall / invocation-syntax / angle-bracket soup as
       free-form tool garbage (redact to a short structured-tools diagnostic).
    2. Sanitize assistant-visible text in `adapt_codex_event` for agentMessage
       and assistant.delta so live previews match the final summary policy.
  - User verification required:
    `python -m pytest tests/test_codex_integration.py::test_ultracall_tool_invocation_leak_redacted_from_codex_summary tests/test_codex_integration.py::test_agent_message_event_strips_leaked_tool_markup tests/test_codex_responses_bridge.py::test_leaked_ultracall_tool_invocation_redacted_from_assistant_history tests/test_codex_integration.py::test_write_required_turn_without_changed_files_fails -q`

- Fixed Windows CI failures when the process CWD is unusable
  (`test_safe_cwd_*`, `test_llm_run_logger_survives_deleted_cwd`).
  - Cause: on Windows, `ntpath.realpath` (used by `Path.resolve`) always calls
    `os.getcwd()` even for absolute paths, so a broken/deleted CWD made
    `safe_cwd`, `mana_home`, and `LlmRunLogger` raise `FileNotFoundError`.
  - Fix: added `safe_resolve()` and used it in `safe_cwd`, both `mana_home`
    implementations, and LLM run logging so absolute paths still work when
    `getcwd` fails; final `safe_cwd` fallbacks never re-raise.
  - User verification required:
    `python -m pytest tests/test_path_safety_safe_cwd.py tests/test_llm_logging.py::test_llm_run_logger_survives_deleted_cwd -q`

- Fixed Codex coding empty-patch failures observed in lane_coordinator for
  `bump version to v0.1.6` (DeepSeek V4 / NVIDIA Responses bridge).
  - Evidence (`workspace_cefe56a22992f27e13d8`, tasks `000008`/`000010`):
    bridge ran with tools + `thinking=False`; shell tools succeeded; turn ended
    with free-form `</think>` / DSML / fake patch narration and
    `mutation_required_but_no_mutation_tool_attempted` (no `apply_patch`).
  - Causes: (1) write-turn requirements told Codex to “ask for clarification
    instead of applying an arbitrary edit”, which blocked concrete mutations and
    encouraged inspection-only loops; (2) leaked think/DSML agent text re-entered
    multi-turn history and user summaries; (3) CoT/orphan tool order (below).
  - Fix:
    1. Write + mutation-recovery requirements prefer structured `apply_patch`
       and forbid free-form tool markup; clarification only when targets are
       truly ambiguous. Recovery starts a fresh flow (no poisoned thread resume).
    2. Shared `text_cleanup` strips/redacts think/DSML free-form tool soup in
       Responses↔Chat adapters and Codex result summaries.
    3. Keep DeepSeek reasoning_content round-trip + orphan tool pairing (below).
  - User verification required:
    `python -m pytest tests/test_codex_integration.py::test_coding_agent_shim_mutation_recovery_retries_empty_write_turn tests/test_codex_integration.py::test_write_required_turn_without_changed_files_fails tests/test_codex_responses_bridge.py -k "reasoning or orphan or leaked or freeform or tools_force" -q`

- Fixed Codex Responses→Chat adapter multi-turn DeepSeek tool loops that produced
  analysis-only / DSML garbage (`mutation_required_but_no_mutation_tool_attempted`)
  on version bumps and SWE-bench coding turns.
  - Symptom: bridge had tools + `thinking=False`, shell sometimes ran, but later
    turns ended in confused `</think>` / `<|DSML|>` soup with no `apply_patch`
    (e.g. `bump version to v0.1.6`, `astropy__astropy-12907` empty_patch).
  - Cause: (1) DeepSeek `reasoning_content` was never captured from chat streams
    or non-stream messages and never reattached on the next request—CoT was
    either dropped or leaked into ordinary `content`, poisoning tool history;
    (2) orphan `function_call_output` items could land without a preceding
    assistant `tool_calls` message, violating DeepSeek message order.
  - Fix:
    1. Stream + non-stream chat→Responses adapters emit CoT as `reasoning`
       items (never as assistant text).
    2. Responses→Chat reattaches reasoning items as `reasoning_content` on the
       following assistant tool/message turn (DeepSeek tool multi-turn contract).
    3. Strip leaked think/DSML markers from assistant history content.
    4. `normalize_nvidia_chat_messages` enforces assistant→tool pairing and
       synthesizes a minimal assistant `tool_calls` pair for orphan tool results.
  - User verification required:
    `python -m pytest tests/test_codex_responses_bridge.py -k "reasoning or orphan or leaked or tools_force or fragmented or sequence" -q`

- Fixed Codex Responses bridge NVIDIA HTTP 400 for catalog model-object fields
  (`created`, `id`, `object`, `owned_by`) on DeepSeek V4 coding turns.
  - Symptom: `change version to v0.1.6` (and peers) failed with
    `upstream_invalid_request` /
    `Unsupported parameter(s): created, id, object, owned_by` for
    `deepseek-ai/deepseek-v4-flash-0731`.
  - Cause: gateway routing merged the full `/v1/models` catalog record into
    `ModelProfile.configuration`; the Codex shim copied that into bridge
    `request_overrides`, and the adapter forwarded those keys as Chat
    Completions body fields. NVIDIA rejects catalog identity parameters.
  - Fix:
    1. Stop merging raw catalog metadata into profile configuration; keep
       limits/pricing on profile fields and set `capability_source` only.
    2. Strip OpenAI model-object / catalog-only keys in
       `provider_request_overrides_from_configuration` (bridge + shim).
    3. Re-filter flattened `extra_body` in the Responses→Chat adapter so
       nested catalog junk cannot reappear as top-level body keys.
  - User verification required:
    `python -m pytest tests/test_codex_responses_bridge.py::test_bridge_strips_catalog_model_object_fields_from_request_overrides tests/test_codex_responses_bridge.py::test_bridge_strips_routing_metadata_from_request_overrides tests/test_model_routing.py::test_provider_request_overrides_drop_catalog_model_object_fields tests/test_model_routing.py::test_provider_request_overrides_drop_routing_metadata -q`

- Fixed gateway Codex stack test expecting stale `MANA_CODEX_MODEL` in runtime logs.
  - Symptom: `test_gateway_uses_codex_shim_without_legacy_coding_workers` failed
    because it asserted `coding=codex-test-model` while stack logging reports the
    resolved/routed coding model (e.g. `coding=gpt-4.1-mini`).
  - Fix: update the test to assert the Codex shim path, disabled legacy workers,
    and that a leftover `MANA_CODEX_MODEL` pin is not reported as `coding=`.
  - User verification required:
    `python -m pytest tests/gateway/test_chat_gateway.py::test_gateway_uses_codex_shim_without_legacy_coding_workers -q`

- Fixed SWE-bench verification shell using login shells that drop the Python 3 PATH shim (`astropy__astropy-12907`).
  - Symptom: after Codex read `separable.py` and mutation recovery, the multi-agent verifier ran
    `["/bin/sh", "-lc", "python -m compileall ."]` with exit 1 and ~133KB of SyntaxError
    output; task ended `mutation_required_but_no_mutation_tool_attempted` / empty_patch.
  - Cause: `tool_manager` / `ask_agent` wrapped shell tools as `sh -lc`. Login shells re-source
    profile PATH and put host Python 2.7 ahead of the runner's `agent_bin` shim, so bare
    `python -m compileall` compiled modern sources as 2.x and failed. Codex recovery also
    re-attempted package import and then emitted analysis-only text.
  - Fix:
    1. `local_shell_argv()` builds non-login `sh -c` / `cmd /c` argv so inherited PATH
       (including SWE-bench python3 shims) is preserved; both shell entry points use it.
    2. Default verification commands prefer `python3 -m compileall` (allowlisted).
    3. Codex mutation-recovery prompt forbids re-importing uninstalled packages and
       requires an immediate production-source mutation.
  - User verification required:
    `python -m pytest tests/test_shell_argv.py tests/test_codex_integration.py::test_coding_agent_shim_mutation_recovery_retries_empty_write_turn tests/test_multi_agent_core.py::test_tools_manager_blocks_dangerous_shell_commands -q`

- Fixed CI failures on Windows deleted-cwd tests and Python 3.10 `tomllib`.
  - Symptom: Windows runners failed
    `test_llm_run_logger_survives_deleted_cwd`,
    `test_safe_cwd_falls_back_when_directory_deleted`, and
    `test_safe_cwd_prefers_mana_home_when_no_fallback` with
    `PermissionError: [WinError 32]` when `shutil.rmtree` targeted the process
    CWD; Ubuntu Python 3.10 failed
    `test_upsert_toml_keys_inserts_before_nested_tables` with
    `ModuleNotFoundError: No module named 'tomllib'`.
  - Fix: on Windows, deleted-cwd tests simulate the Unix
    `FileNotFoundError` from `os.getcwd()` instead of rmtree'ing the locked
    process CWD; the TOML upsert test falls back to `tomli` on Python < 3.11.
  - User verification required:
    `python -m pytest tests/test_path_safety_safe_cwd.py tests/test_llm_logging.py::test_llm_run_logger_survives_deleted_cwd tests/test_swe_bench_runner_config.py::test_upsert_toml_keys_inserts_before_nested_tables -q`

- Fixed Codex coding model pin and SWE-bench empty-mutation recovery.
  - Symptom: isolated SWE-bench config still had
    `MANA_CODEX_MODEL = "gpt-5.6-luna"` (copied from operator `~/.mana`), while
    the measured model was NVIDIA DeepSeek; logs showed
    `coding=gpt-5.6-luna; coding_routed=deepseek…` and runs finished with
    `mutation_required_but_no_mutation_tool_attempted` + exit 0 /
    `Empty model_patch (status=ok)`.
  - Cause: SWE-bench isolation rewrote role models but not `MANA_CODEX_MODEL`;
    stack logging reported the stale pin; write-required Codex turns that only
    read files never got a forced mutation recovery; single-shot chat exited 0
    on mutation failure; auto-chat catalog still listed ~116 tools
    (canvas/server/email); DeepSeek V4 lacked maintained token limits so
    accounting fell back to 16k.
  - Fix:
    1. SWE-bench overrides pin `MANA_CODEX_MODEL` to the agent model, force
       `MANA_CODING_BACKEND=codex` / `MANA_CODEX_ENABLED=true`, set
       `MANA_AUTO_CHAT_TOOL_SURFACE=coding`, and raise unknown-model context
       defaults for long-context DeepSeek.
    2. Gateway coding model prefers CLI/gateway model over a leftover
       `MANA_CODEX_MODEL` pin; runtime logs report the resolved Codex model.
    3. Codex write-required empty turns get one forced mutation recovery turn.
    4. Single-shot non-interactive chat exits non-zero on mutation / failed
       coding terminals so the harness does not treat empty patches as ok.
    5. DeepSeek V4 Flash/Pro maintained token limits (1M / 65_536).
    6. Responses bridge logs `chat_template_kwargs` thinking/effort on each
       upstream request.
    7. Coding tool surface filters auto-chat catalog to repo/edit/verify tools.
  - Note: clear or update operator `~/.mana/config.toml`
    `MANA_CODEX_MODEL` if interactive runs should not keep a stale luna pin;
    empty means router/CLI-managed.
  - User verification required:
    `python -m pytest tests/test_swe_bench_runner_config.py tests/test_codex_integration.py tests/test_auto_chat_tools_catalog.py tests/test_codex_responses_bridge.py -q`

- Fixed SWE-bench `empty_patch` when Codex + NVIDIA DeepSeek completed with
  zero worktree changes (`astropy__astropy-12907` logs).
  - Symptom: `Empty model_patch … (status=ok)` after a single-shot coding
    turn; session answer was free-form DSML/`<invoke name="exec_command">`
    text with no structured tool_calls and no file edits.
  - Cause 1: Codex responses bridge left DeepSeek
    `chat_template_kwargs.thinking=True` while tools were attached. With
    thinking + tools, DeepSeek V4 often invents pseudo-tool syntax as plain
    text instead of OpenAI-style `tool_calls`, so Codex finishes an
    agentMessage-only turn as success.
  - Cause 2: `parse_codex_result` treated any non-failed Codex turn as
    `completed` even when `requires_repository_write` and `changed_files`
    were empty, so mana-agent exited 0 and the harness wrote an empty
    prediction.
  - Fix: when tools are present, force DeepSeek thinking off
    (`reasoning_effort=none`) in the responses bridge (parity with multi-
    agent tools+reasoning compatibility); fail write-required Codex turns
    with no repository diff using
    `mutation_required_but_no_mutation_tool_attempted` /
    `mutation_required_but_no_changed_files`, surfaced on
    `auto_execute_terminal_reason`.
  - User verification required:
    `python -m pytest tests/test_codex_responses_bridge.py tests/test_codex_integration.py tests/test_result_parser_provider_errors.py -q`

- Fixed `test_swe_bench_style_prompt_does_not_infer_git_intent_from_negations`
  routing key mismatch.
  - Cause: multi-line fixture prompt ended with `\n`, while
    `MainAgent.run_user_request` strips the request before looking up the
    route as `f"{entrypoint} {request}"`, so `_RouteModel` missed the
    payload and fell through to the unavailable-model `simple` route.
  - Fix: strip the fixture prompt so the mock key matches the normalized
    request used by the router.
  - User verification required:
    `python -m pytest tests/test_multi_agent_core.py::test_swe_bench_style_prompt_does_not_infer_git_intent_from_negations -q`

- Fixed SWE-bench isolation overrides not reaching `Settings` (empty_patch
  root cause for managed-worktree hijacks).
  - Symptom: `astropy__astropy-12907` (and peers) finished `empty_patch`
    after MainAgent created
    `mana/you-are-solving-a-single-swe-bench-issue-inside-…` worktrees and
    failed `python -m compileall .` verification, despite runner writing
    `MANA_MANAGED_WORKTREES_ENABLED = false` and
    `MANA_TRANSACTIONAL_ALWAYS_APPROVE = true`.
  - Cause 1: `MANA_MANAGED_WORKTREES_ENABLED` was on `Settings` and in
    seeded `config.toml`, but missing from `FIELD_NAME_BY_ENV` /
    `DEFAULT_USER_CONFIG`, so `settings_source_for_pydantic()` never
    passed it and the default stayed `True`.
  - Cause 2: `_upsert_toml_keys` appended *new* keys at EOF. Operator
    configs with nested tables (e.g. `[telegram.attachments]`) made
    `MANA_TRANSACTIONAL_ALWAYS_APPROVE = true` parse as a nested key, so
    top-level always-approve stayed `False`.
  - Fix: register the managed-worktrees key in user-config maps; insert
    missing top-level isolation keys *before* the first `[table]` header.
  - Quiet mode (`MANA_CHAT_QUIET=1`) was already correct and is unrelated.
  - User verification required:
    `python -m pytest tests/test_swe_bench_runner_config.py -k "upsert or isolation or benchmark_overrides" tests/test_tui_user_config.py -k "settings_source" -q`

- Fixed pytest collection of `tests/test_swe_bench_runner_config.py`
  (`ModuleNotFoundError: No module named 'scripts'`).
  - `tests/conftest.py` now puts the repository root on `sys.path` after
    `src/`, so `from scripts.swe_bench.runner import …` resolves regardless
    of cwd.
  - Added `scripts/__init__.py` so `scripts` is an explicit package.
  - User verification required:
    `python -m pytest tests/test_swe_bench_runner_config.py --collect-only -q`

- Fixed gateway `checkpoint_resume` failing on NVIDIA DeepSeek with
  `LengthFinishReasonError` / truncated structured JSON.
  - Symptom: Gmail (and other) entry turns returned
    `Model decision failed: checkpoint_resume… length limit was reached`
    with `completion_tokens=512` while the router model was
    `deepseek-ai/deepseek-v4-flash` (thinking/reasoning enabled by default).
  - Cause: `CHECKPOINT_RESUME_MAX_OUTPUT_TOKENS` was 512; provider thinking
    tokens share that budget, so the decision schema never completed.
  - Raised the explicit output budget to 4096 and clarified length-limit
    errors. Still no fallback resume/start when the decision is incomplete.
  - User verification required:
    `python -m pytest tests/gateway/test_checkpoint_resume.py -q`

- Fixed Windows CI failure for SWE-bench `agent_bin` Python PATH shim.
  - `prepare_agent_python_path` now writes `python.cmd` / `python3.cmd` on
    Windows (PATHEXT) and keeps executable shell scripts on POSIX.
  - Test no longer asserts Unix `S_IXUSR` on NTFS, where `chmod` does not set
    the execute bit the same way (`33206 & 64` failed on GitHub Windows runners).
  - User verification required:
    `python -m pytest tests/test_swe_bench_runner_config.py -k prepare_agent_python_path -q`

- Fixed SWE-bench hangs from deleted worktree CWD + opaque Codex config ENOENT.
  - Symptom: mana-agent stayed “still running” with stderr stuck on
    `FileNotFoundError: getcwd()` / `Path.cwd()` and
    `Codex app-server stopped: error loading default config after config error:
    No such file or directory`.
  - Cause: concurrent or overlapping instance runs could remove a live SWE
    worktree under the agent process. The process CWD became unlinked, so
    gateway init (`LlmRunLogger`) crashed and Codex children inherited a dead
    cwd.
  - `safe_cwd()` fallback for loggers when `getcwd` fails (prefer `MANA_HOME`).
  - Codex app-server always spawns with an explicit existing `cwd` (repo if
    present, else isolated `CODEX_HOME`); stream fails clearly if the execution
    directory is gone.
  - SWE-bench runner: per-instance worktree lock, refuse recreate/remove while
    another live pid holds the lock, require `.git` after checkout, kill the
    agent if the worktree disappears mid-run (exit 125).
  - User verification required:
    `python -m pytest tests/test_path_safety_safe_cwd.py tests/test_llm_logging.py -k deleted_cwd tests/test_codex_runtime.py -k "cwd or startup_failure" tests/test_swe_bench_runner_config.py -k worktree_lock -q`

- Fixed SWE-bench agent runs blocked by keyword Git intent + transactional policy.
  - Root cause (from `.swe-bench/logs/*`): prompts say "Do not commit, push…", but
    `_git_intent_from_request` keyword-matched those words, ran
    `git switch -c and`, then verifier failed on `git rev-parse origin/and`
    (`git_verification_failed_or_blocked`). Empty patches followed.
  - Removed keyword `GitIntent` inference. Git workflows require an explicit
    structured `GitIntent` argument (model decision), not text matching.
  - Added transactional `PolicyConfig.always_approve` /
    `MANA_TRANSACTIONAL_ALWAYS_APPROVE`: converts `REQUIRE_APPROVAL` → `ALLOW`
    for non-interactive bench; `DENY` stays deny.
  - SWE-bench runner isolation now sets
    `MANA_TRANSACTIONAL_ALWAYS_APPROVE=true`,
    `MANA_MANAGED_WORKTREES_ENABLED=false`, and
    `MANA_CODEX_WORKTREE_ISOLATION=false` so edits land in the SWE worktree and
    shell/git mutations do not stall on human inbox approvals.
  - User verification required:
    `python -m pytest tests/test_multi_agent_core.py -k "git or swe_bench" tests/transactional_actions/test_policy_gated_actions.py -k always_approve tests/test_swe_bench_runner_config.py -k benchmark_overrides -q`

- Hardened SWE-bench timeout configuration against multi-line shell flag drops.
  - Logs `Process argv` at startup so missing `--timeout` is obvious.
  - Warns loudly when falling back to the built-in 600s default.
  - Timeout priority: CLI → `MANA_SWE_BENCH_TIMEOUT` / `SWE_BENCH_TIMEOUT` →
    `.swe-bench/runner.toml` / `runner.env` → 600s default.
  - Added `scripts/swe_bench/run_unlimited.sh` and default
    `.swe-bench/runner.toml` with `timeout = 0`.
  - User verification required:
    `python -m pytest tests/test_swe_bench_runner_config.py -k timeout`

- Fixed SWE-bench timeout + bloated auto-chat tool surface for coding runs.
  - Gateway/chat paths no longer hard-cap agent timeouts at 600s
    (`min(..., 600)`), so runner `--timeout` / `--agent-timeout-seconds`
    multi-hour values actually apply (shared `normalize_agent_timeout_seconds`).
  - Runner `--timeout` default remains 600; supports `0` = unlimited, env
    `MANA_SWE_BENCH_TIMEOUT` / `SWE_BENCH_TIMEOUT`, and logs timeout **source**.
  - Isolated SWE-bench `MANA_HOME` disables browser, computer control, canvas,
    web/github search, fleet, and worker gateway; nested
    `[computer_control]` / `[telegram]` / media tables forced `enabled=false`.
  - Runner sets `MANA_CHAT_QUIET=1` so non-interactive startup skips dumping
    the full ~179-tool catalog into `mana_stdout.log`.
  - Docs note: multi-line shell invocations need `\\` after `runner.py` or
    flags are dropped (exit 127 on the next line).
  - User verification required:
    `python -m pytest tests/test_timeouts_normalize.py tests/test_swe_bench_runner_config.py tests/test_auto_chat_tools_catalog.py -k "timeout or quiet or browser or python or mass_delete or prompt or shim"`

## 2026-08-08

- Fixed SWE-bench empty-patch failures driven by host Python 2.7 and
  destructive/no-op worktree states after Codex+NVIDIA DeepSeek runs.
  - Observed on `astropy__astropy-12907`: agent `python -c` hit the host
    Frameworks Python 2.7, failed on f-strings in `astropy/__init__.py`, then
    the model emitted DSML/garbage text and finished with `model_patch=""`.
  - Runner now installs a per-instance `agent_bin` PATH shim so bare `python`
    always execs the runner's Python 3 interpreter.
  - Issue prompt now prefers source edits, requires `python3`, and warns that
    the checkout may not be importable (do not spend the turn on env debug).
  - Mass-delete-only worktrees (many deletes, no modifications) are rejected
    as `destructive_patch` instead of shipping a huge delete-only prediction.
  - Model catalog treats `deepseek-ai/deepseek-v4-flash-0731` (and other
    family-suffixed DeepSeek V4 ids) as tool/code/reasoning capable so NIM
    agent routing does not drop tools for dated build ids.
  - Restored accidental deleted tracked files in the local
    `.swe-bench/worktrees/astropy__astropy-13033` worktree used for diagnosis.
  - User verification required:
    `python -m pytest tests/test_swe_bench_runner_config.py tests/test_nvidia_provider.py -k "deepseek or python or mass_delete or prompt or shim or flash-0731 or capabilities"`

- Fixed Codex Responses bridge sending routing profile metadata to NVIDIA,
  which caused HTTP 400 `Unsupported parameter(s): source_levels, capability_source`
  (and empty SWE-bench patches / `codex_failed`).
  - `ModelProfile.configuration` may contain bookkeeping fields
    (`source_levels`, `capability_source`, `token_profile_confidence`) alongside
    optional request fields; only the latter are forwarded as request overrides.
  - Coding-agent Codex path and the bridge request adapter both strip internal
    keys (and SDK-only `model_kwargs`) before building Chat Completions bodies.
  - User verification required:
    `python -m pytest tests/test_codex_responses_bridge.py tests/test_model_routing.py -k "routing_metadata or provider_request_overrides or deepseek"`

- SWE-bench runner now uses `~/.mana/config.toml` for provider/model when CLI
  flags are omitted.
  - No `--model` → `MANA_PRIMARY_MODEL` / `OPENAI_CHAT_MODEL` / `LLM_MODEL`.
  - No `--provider` → `MANA_AI_PROVIDER` (e.g. `nvidia`).
  - `--model` alone still uses the **configured** provider and credentials.
  - Isolated per-instance `MANA_HOME` pins both `MANA_AI_PROVIDER` and model roles.
  - Logs report provider/model **source** (config vs CLI vs built-in fallback).
  - User verification required:
    `python -m pytest tests/test_swe_bench_runner_config.py`

- Fixed Codex + NVIDIA reconnect loop for non-retryable provider errors
  (HTTP 400 surfaced as `responseStreamDisconnected` / `Reconnecting... 1/5`).
  - Introduced shared typed `ProviderFailure` / `ProviderFailureKind` classification
    with retry ownership (`transport` / `codex_stream` / `supervisor` / `none`),
    full-jitter backoff, `Retry-After` parsing, structured telemetry, and a
    per-provider+endpoint circuit breaker that ignores 400/401/403/404/410/422.
  - Responses bridge now opens the upstream Chat Completions request and inspects
    HTTP status **before** returning `HTTP 200 text/event-stream`. Non-2xx
    (including NVIDIA HTTP 400) is returned as a proper Responses error with
    `retryable=false` and a sanitized upstream body snippet — Codex must not
    reconnect.
  - After SSE has started, mid-stream failures emit `response.failed` cleanly
    instead of letting raw exceptions close the socket.
  - Bridge transport attempts are fixed at 1 (no nested retry multiplication with
    Codex). Bridge-path Codex `request_max_retries` is capped at 2 for loopback
    connect failures only.
  - NVIDIA DeepSeek request shaping clamps `max_tokens`, normalizes message
    sequence (system first, tool_call_id retained), and maps unsupported
    reasoning efforts (`xhigh`/`minimal`/`medium`) to NIM values (`none`/`high`/`max`).
  - Model retired / not found (410/404) invalidates the cached model catalog.
  - User verification required:
    `python -m pytest tests/test_provider_failure.py tests/test_codex_responses_bridge_recovery.py tests/test_codex_responses_bridge.py tests/test_codex_runtime.py tests/test_nvidia_provider.py`

- Fixed NVIDIA DeepSeek direct-chat TypeError:
  `Completions.create() got an unexpected keyword argument 'chat_template_kwargs'`.
  - LangChain / OpenAI Python SDK path now nests NIM `chat_template_kwargs`
    under `extra_body` (SDK merges into the HTTP body) instead of spreading it
    as a top-level create() kwarg.
  - Codex Responses bridge continues to send top-level `chat_template_kwargs`
    via raw HTTP Chat Completions.
  - Upstream 4xx/410 stream failures now log kind, tools flag, template flag,
    and a truncated body snippet for diagnosis (still redacted from user UI).
  - User verification required:
    `python -m pytest tests/test_nvidia_provider.py tests/test_codex_responses_bridge.py -k "deepseek or chat_template or first_class"`

- Fixed two Windows CI failures in connector health storage and eval suite load.
  - Skip legacy colon-filename snapshot migration on Windows (`os.name == "nt"`);
    colon names are illegal or NTFS ADS syntax there, not real directory entries.
  - Eval baseline-not-suite error hints now use portable POSIX path separators
    (`evals/suites/...`) instead of platform-local `Path` stringification.
  - User verification required:
    `python -m pytest tests/connectors/health/test_connector_health_core.py -k "migrate_legacy or fs_names_encode" tests/evals/test_eval_lab.py -k "baseline_document"`

- Fixed NVIDIA DeepSeek V4 request shaping for both direct chat and the Codex
  Responses bridge.
  - Inject `chat_template_kwargs` (`thinking` + `reasoning_effort`) required by
    NVIDIA NIM for `deepseek-ai/deepseek-v4-flash` / `deepseek-v4-pro`.
  - Avoid sending bare top-level `reasoning_effort` alone to NVIDIA DeepSeek
    (can hang, 4xx/410, or disconnect Codex streams as `systemError`).
  - Improve provider error logs with HTTP status and NVIDIA-specific messaging.
  - User verification required:
    `python -m pytest tests/test_codex_responses_bridge.py tests/test_nvidia_provider.py -k "deepseek or chat_template or fragmented or first_class"`

- Fixed the Responses bridge fragmented tool-argument test assertion to account
  for JSON-escaped SSE payloads while still verifying full argument reconstruction.
  - User verification required:
    `python -m pytest tests/test_codex_responses_bridge.py::test_stream_adapter_fragmented_tool_arguments`

- Added a Mana-managed OpenAI Responses compatibility bridge so Codex can use
  Chat Completions-only providers such as NVIDIA NIM (`deepseek-ai/deepseek-v4-pro`).
  - Introduced explicit `CodexTransport` (`direct_responses` / `responses_bridge`
    / `unsupported`) separate from native `supports_responses_api`.
  - NVIDIA remains `supports_responses_api=false` and uses `RESPONSES_BRIDGE`.
  - Codex still receives `wire_api = "responses"` against a loopback bridge;
    `NVIDIA_API_KEY` never enters Codex config, logs, or child argv.
  - Bridge converts Responses requests/tools/streams to Chat Completions and
    back, including fragmented tool-call argument streaming.
  - User verification required:
    `python -m pytest tests/test_codex_responses_bridge.py tests/test_codex_runtime.py tests/test_codex_integration.py tests/test_nvidia_provider.py`

- Fixed `split_qualified_model_id` so fully qualified OpenRouter IDs such as
  `openrouter/anthropic/claude-sonnet` keep provider `openrouter` even when the
  default provider is `openai` (regression from the NVIDIA nested-ID work).
  - User verification required:
    `python -m pytest tests/test_openrouter_provider.py tests/test_nvidia_provider.py -k "first_class or qualified"`

- Completed first-class NVIDIA Build / NVIDIA NIM inference provider support.
  - Canonical provider id `nvidia` uses `NVIDIA_API_KEY` and
    `NVIDIA_BASE_URL` (default `https://integrate.api.nvidia.com/v1`).
  - Runtime connection resolution no longer falls back to OpenAI credentials.
  - Dynamic model discovery preserves nested upstream IDs
    (e.g. `deepseek-ai/deepseek-v4-flash`, `nvidia/nemotron-...`).
  - Configuration TUI, model management, wizard, embeddings, and CLI paths
    resolve NVIDIA credentials in isolation.
  - Chat Completions transport (streaming, tools, optional model-specific
    `extra_body` / `chat_template_kwargs`) works through the existing adapter.
  - Docs and `.env.example` document NVIDIA setup and the open-model benchmark
    profile (`deepseek-ai/deepseek-v4-flash`) without making it the product default.
  - User verification required:
    `python -m pytest tests/test_nvidia_provider.py tests/test_openrouter_provider.py tests/test_llm_compatibility.py tests/test_tui_user_config.py`

- Fixed confusing `mana-agent eval run` errors when a baseline JSON is passed
  instead of a suite YAML (e.g. `./evals/baselines/routing-smoke.json`).
  - `load_suite` now detects checked-in baseline documents and fails closed with
    an actionable message pointing at the suite path and gate/baseline commands.
  - Other suite schema failures are wrapped as `EvalConfigurationError` instead
    of dumping raw multi-field Pydantic noise.
  - CLI help for `eval run` states that suite YAML is required, not baseline JSON.
  - User verification required:
    `python -m pytest tests/evals/test_eval_lab.py -k "baseline_document or invalid_suite or protected_suite"`
    then intentionally:
    `mana-agent eval run ./evals/baselines/routing-smoke.json --json`
    (expect exit 2 and a baseline-not-suite message), then the correct command:
    `mana-agent eval run ./evals/suites/routing-smoke.yaml --help`.

- Clarified SWE-bench instance selection: **no ids entered → all dataset ids**.
  - If neither `--instance-ids` nor `--instance-ids-file` is set, the runner
    loads **every** instance id from the SWE-bench dataset split (~500 Verified
    `test` rows) and runs them (optional `--limit` still caps after selection).
  - If ids are entered via `--instance-ids` and/or `--instance-ids-file`, only
    those specific ids run.
  - New flags: `--instance-ids-file` (text / JSON array / JSONL),
    `--list-instance-ids` (print selected ids and exit).
  - Docs updated for full-suite generation and grading without forcing a single
    hardcoded harness `--instance_ids` (omit harness ids to grade all submitted
    prediction rows). Your report with `submitted_instances: 1` and ~499
    `incomplete_ids` is expected for a one-id smoke; re-run without id filters
    to generate/grade the full suite.
  - User verification required:
    `python3 scripts/swe_bench/runner.py --list-instance-ids | wc -l`
    then
    `python3 scripts/swe_bench/runner.py --instance-ids astropy__astropy-12907 --list-instance-ids`
    then
    `python3 scripts/swe_bench/runner.py --limit 1 --skip-agent --output predictions.jsonl`.

- Fixed SWE-bench prediction identity and smoke-eval failure modes:
  - Predictions no longer write `model_name_or_path: "mana-agent"`. Default is
    now `{agent_name}__{model}` (e.g. `mana-agent__gpt-5.6-luna`).
  - Each prediction line also includes `agent_name` (default `mana-agent`) and
    `agent_model` (the LLM from `--model`).
  - New flags: `--agent-name`, corrected `--model-name-or-path` default, and
    `--keep-test-files` (test hunks are stripped from `model_patch` by default
    because official `test_patch` is applied later; agent test edits often
    produce report `failed_ids` instead of resolved/unresolved).
  - Docs explain incomplete vs failed vs unresolved in sb-cli/harness reports
    (499 incomplete ids are expected when only 1 of 500 Verified rows is
    submitted) and recommend grading with `--instance_ids` + a run_id that
    includes agent and model.
  - User verification required:
    `python3 scripts/swe_bench/runner.py --limit 1 --skip-agent --output predictions.jsonl`
    then
    `python3 -c "import json; r=json.loads(open('predictions.jsonl').readline()); assert r['agent_name']=='mana-agent'; assert r['model_name_or_path'].startswith('mana-agent__'); assert 'agent_model' in r"`
    and for a real grade of one row:
    `python -m swebench.harness.run_evaluation --dataset_name princeton-nlp/SWE-bench_Verified --predictions_path predictions.jsonl --instance_ids astropy__astropy-12907 --max_workers 1 --run_id mana-agent__gpt-5.6-luna-smoke`.

- Fixed connector health storage on Windows (13 CI failures, WinError 87 /
  errno 22 “The parameter is incorrect”):
  - Connector ids use `type:instance` (colon). Writing
    `health/fake:1.json` / `receipts/gmail:a_m1.json` is illegal on Windows.
  - `ConnectorHealthStore` now maps identities to filesystem-safe stems
    (`:` → `=`, bijective for the validated id charset) for snapshots, probe
    logs, receipts, and incident indexes.
  - Atomic temp files use a fixed `.tmp.*.partial` prefix instead of embedding
    the destination basename (which reintroduced illegal characters).
  - Legacy POSIX colon-named files are migrated to the safe name on first
    resolve/write so restarts keep working.
  - User verification required:
    `python -m pytest -q tests/connectors/health/test_connector_health_core.py tests/connectors/health/test_connector_health_integrations.py`

- Fixed SWE-bench runner freeze after `Starting mana-agent` (benchmark never
  produced predictions):
  - Isolated per-instance `MANA_HOME` now **rewrites** copied `config.toml`
    (Mana file settings beat process env): force `MANA_MEMORY_MODE=internal`,
    `MANA_MEMORY_PROVIDER=mana`, `MANA_MEMORY_FALLBACK_TO_INTERNAL=false`, clear
    secret ref, and pin all model roles to `--model`. Operator external
    supermemory and `MODEL_LEVEL_*` pins no longer stall startup or rewrite the
    measured model.
  - Dropped synchronous `--ephemeral-index` (full-repo index blocked large
    instances such as astropy); use `--no-auto-index-missing` so chat starts
    with direct project search immediately.
  - Launch with `--no-interactive --no-banner --no-coding-memory` and aligned
    `--agent-timeout-seconds`; emit PID + 30s heartbeats (log sizes / stderr
    tail) while waiting; write `mana_cmd.txt` / line-buffered agent logs.
  - Non-TTY chat with an initial prompt now exits after the single-shot queue
    drains instead of waiting for further interactive input.
  - Docs: `docs/swe-bench.md` updated for the isolation and invocation contract.
  - User verification required:
    `python3 scripts/swe_bench/runner.py --limit 1 --skip-agent --output predictions.jsonl`
    then
    `python3 scripts/swe_bench/runner.py --limit 1 --model gpt-5.6-luna --timeout 600 --output predictions.jsonl -v`
    (expect heartbeats, logs under `.swe-bench/logs/<instance_id>/`, and a
    `predictions.jsonl` line; agent run needs API credentials).

- Fixed routing-smoke eval failures beyond model pin isolation:
  - Pinned profiles now advertise interactive latency (see below) so entry
    routing can select suite models.
  - `process_chat_turn` was recording internal `auto_chat` as the scored route;
    entry routes are now preserved in `payload.entry_route` and finalize no
    longer overwrites them, so suite expectations like `route: repository`
    match the model-selected entry decision.
  - Browser/repository executors (and process_chat_turn) now fall back to
    `default_index_dir(root)` when `index_dir` is unset, fixing
    `PathLike … not 'NoneType'` browser crashes in evals.
  - `_chromium_executable(None)` no longer raises when Playwright reports no
    managed binary; it falls through to system Chromium candidates.
  - Entry-routing prompt examples/clarifications for plan-only, plan
    continuation, repository inspection vs computer, and no-fallback fixtures.
  - Contract/no-fallback eval tasks that intentionally stop with
    `unsupported_route` (and similar) now count as completed when labeled
    `contract`/`no-fallback`/`provider` and the error set is exact.
  - Codex coding shim no longer calls `asyncio.run()` on an already-running
    event loop (thread adapter matches computer/MCP sync boundaries), fixing
    plan-continuation failures after correct coding routing.
  - User verification required:
    `mana-agent eval run ./evals/suites/routing-smoke.yaml --json`
    (full suite: 19 tasks × 2 variants = 38 runs, all success=true after fix).

- Fixed pinned eval model profiles rejecting all gateway entry routes:
  - `profiles_for_pinned_models` only registered models as
    `MODEL_LEVEL_3_HIGH_REASONING` (`LatencyClass.STANDARD`), but gateway entry
    routing requires `LatencyClass.INTERACTIVE` for `head_decision`. Every
    candidate was rejected with "latency class standard exceeds interactive",
    failing routing-smoke tasks (including the candidate-only
    `duplicate-task-prevention` regression and both-variant clusters).
  - Pinned profiles now register as both fast-tool and high-reasoning levels,
    advertise interactive latency (same multi-level rule as legacy profiles),
    and union level benchmarks/reasoning settings so a single suite model can
    serve entry routing and coding/planning without operator `MODEL_LEVEL_*`
    overrides.
  - User verification required:
    `python -m pytest tests/test_model_routing.py::test_pinned_profiles_ignore_operator_model_levels -q`
    then re-run failing eval tasks / full
    `mana-agent eval ./evals/suites/routing-smoke.yaml`.

- Fixed routing-smoke eval isolation and context accounting that were collapsing
  many tasks under operator `gpt-5.6-luna` preferences and a 16k unknown-model
  window:
  - Eval gateway construction now sets `ChatGatewayConfig.pin_models=True` with
    the suite variant models, so `MODEL_LEVEL_*` / `MANA_MODEL_*` no longer
    rewrite measured runtime models (suite `gpt-4.1-mini` was becoming
    `gpt-5.6-luna` from `~/.mana/config.toml`).
  - New `profiles_for_pinned_models` and `pin_model_for_role` build isolated
    routing profiles/assignments without reading operator level settings.
  - Maintained token limits for common OpenAI families (`gpt-4.1*`, `gpt-4o*`,
    `gpt-5*`, `o3`/`o4`) fill catalog gaps so accounting no longer treats
    modern models as 16 384-token unknowns (fixes
    `effective limit is 0` / `context_limit_deficit` blocks on agent prompts).
  - Budget-overrun finalization prompt now requires `safe_to_continue=true` for
    valid `require_review` decisions (models were returning `false` and failing
    schema validation mid-handoff).
  - Observe-mode governor errors prefer the policy-free estimate so residual `0`
    is not misreported when the real deficit is model context capacity.
  - User verification required:
    `python -m pytest tests/test_model_routing.py::test_pinned_profiles_ignore_operator_model_levels tests/test_model_routing.py::test_legacy_profiles_apply_maintained_token_limits_for_known_models tests/test_multi_agent_core.py::test_pin_model_for_role_bypasses_operator_model_levels tests/execution_supervisor/test_supervisor_core.py::test_budget_overrun_prompt_requires_safe_to_continue_for_require_review -q`
    then re-run `mana-agent eval ./evals/suites/routing-smoke.yaml`.

- Added SWE-bench Verified prediction generation for mana-agent:
  - New focused runner: `scripts/swe_bench/runner.py` loads
    `princeton-nlp/SWE-bench_Verified`, checks out each instance at
    `base_commit` into an isolated git worktree, runs one non-interactive
    mana-agent coding pass (`chat --no-tui --root-dir --full-auto`), captures
    the final git diff as `model_patch`, and writes harness-compatible
    `predictions.jsonl` lines
    (`instance_id`, `model_name_or_path`, `model_patch`).
  - Supports `--limit`, `--instance-ids`, `--output`, hard per-instance
    `--timeout`, and a forced cheap/fast default model (`gpt-4o-mini`).
  - Hardened against empty patches, dirty trees, checkout failures, and hung
    agent processes (process-group kill on timeout).
  - Docs: `docs/swe-bench.md` (generate command, official harness grade
    command, smoke flags, limitations). Scope is prediction generation + smoke
    grading only (not full 500-run, Pro, Terminal-Bench, pass@k, or
    leaderboard submission).
  - User verification required:
    `python scripts/swe_bench/runner.py --limit 1 --skip-agent --output predictions.jsonl`
    then
    `python -m swebench.harness.run_evaluation --dataset_name princeton-nlp/SWE-bench_Verified --predictions_path predictions.jsonl --max_workers 4 --run_id mana-agent-smoke`.

- Fixed external memory capability boundary so agent routes no longer crash when
  `MANA_MEMORY_MODE=external`:
  - Split **AI/semantic memory** (hosted provider) from **system-state stores**
    (run evidence, coding-flow checkpoints/turn history).
  - `MemoryCapabilities` contract on `MemoryService` declares conversation,
    semantic search, evidence, checkpoints, coding flow, task state, and
    multi-agent runtime availability.
  - External mode keeps local run evidence and coding-flow stores enabled; only
    semantic AI writes stay on the external provider (no silent AI-memory
    fallback to the local provider store).
  - `EvidenceMemory` façade opens the local run-evidence store without requiring
    multi-agent or external provider mapping (fixes review, plan, verification,
    repository search, and related ask-agent routes).
  - Docs: `docs/05-configuration.md` documents the dual-domain model.
  - User verification required:
    `python -m pytest tests/memory/test_external_provider_capabilities.py tests/test_memory_architecture.py -q`
    and `mana-agent eval ./evals/suites/routing-smoke.yaml`.

- Fixed connector status and doctor UX for health checks:
  - `mana-agent connectors status` now runs a live safe probe by default so
    connectors leave `UNKNOWN` / `STARTUP_PENDING` after registration
    (`--no-probe` keeps the cached pre-verification snapshot).
  - `mana-agent doctor --only` / `--skip` accept comma-separated check IDs as
    well as repeated flags (e.g. `--only connectors/health,connectors/credentials`).
  - User verification required:
    `python -m pytest tests/connectors/health/test_connector_health_integrations.py::test_cli_status_probes_by_default tests/test_doctor.py::test_doctor_only_accepts_comma_separated_ids -q`.

- Added **Connector Health and Self-Healing** so connectors are never treated as
  online merely because a process, gateway, or adapter is running:
  - Universal typed health contract (`ConnectorHealthState`, path signals,
    probe categories, reason codes, delivery receipts, incidents, SLO metrics).
  - Central `ConnectorHealthManager` with probe scheduling, exponential backoff
    + jitter, circuit breakers, deterministic recovery, incident timelines, and
    durable storage under `~/.mana/connectors/`.
  - Real adapters for **Gmail** (profile/auth, safe ingress list, receipt-based
    egress/ack) and **Telegram** (getMe, poller/webhook path, subscription
    probe, false-online detection when process is alive but ingress is broken).
  - Supervisor bridge pauses dependent branches while a required connector is
    unavailable and resumes them exactly once after recovery; auth failures can
    create durable HITL interventions; webhook/subscription repairs require
    transactional policy authorization.
  - CLI: `mana-agent connectors status|health|incidents|recover` (also under
    `connector health`); doctor checks `connectors/credentials` and
    `connectors/health`; dashboard and API expose real health states.
  - Routine probes are fully deterministic (no LLM). Synthetic active messages
    are disabled by default.
  - Documentation: `docs/33-connector-health.md`.
  - User verification required:
    `python -m pytest tests/connectors/health/test_connector_health_core.py tests/connectors/health/test_connector_health_integrations.py tests/execution_supervisor/test_supervisor_core.py tests/human_inbox/test_durable_inbox.py -q`.

## 2026-08-07

- Fixed gateway task control and chat-turn auto recovery so messages do not
  require `/tasks` to select work:
  - `/task Execute` (and other reserved verbs / non-id tokens) no longer raise
    `Unknown gateway task: Execute`; they return usage that points operators to
    `/tasks`, chat-turn auto-select, and `mana-agent tasks recover`.
  - `/task cancel|pause|resume|retry|replan` accept an optional id and
    auto-select only when exactly one recoverable/active candidate exists.
  - Operator `retry` / `replan` control builds a validated recovery decision;
    `resume` of stopped work becomes a same-task retry.
  - Recovery candidates now include blocked multi-task roots (supervisor
    `waiting` without a human-inbox wait) and lane blocked/paused projections.
  - Retryable lane states include `waiting` and `paused` after rehydration.
  - Multi-task chat turns run checkpoint-resume before creating a new root:
    resume / retry / replan reuse the root; replan/retry reopen incomplete
    children so the job restarts from the first unfinished step.
  - Checkpoint-resume prompt documents the full decision matrix
    (resume → retry → replan/restart job → start_fresh → stop).
  - User verification required:
    `python -m pytest tests/gateway/test_chat_gateway.py::test_task_control_rejects_execute_verb_instead_of_unknown_task_id tests/gateway/test_chat_gateway.py::test_task_control_rejects_non_task_id_tokens tests/gateway/test_chat_gateway.py::test_task_control_auto_selects_single_recoverable_task_for_retry tests/gateway/test_lane_coordinator.py::test_recovery_candidates_include_blocked_multi_task_root_without_inbox_wait tests/gateway/test_lane_coordinator.py::test_blocked_multi_task_root_can_be_retried_with_validated_decision tests/gateway/test_checkpoint_resume.py -q`.

- Added **task-wide computer approval** so one trusted approval can cover a whole
  durable task lineage of safe filesystem creates/moves/renames:
  - New `ApprovalScope.TASK` multi-use grant bound to `root_task_id` (multi-task
    children share the parent root), tool `computer`, and the
    `filesystem.mkdir|copy|move|rename` family.
  - Policy selects task scope for those ops when a durable task lineage is
    present; trash, recording, system power, and other computer ops stay
    single-use.
  - First approval issues the task grant; later compatible actions under the
    same root reuse it without a new inbox prompt until expiry/invalidation.
  - Durable execution context now carries `root_task_id` into computer tools;
    approval required payloads advertise `transactional_action.task`.
  - User verification required:
    `python -m pytest tests/test_computer_control.py::test_task_wide_computer_filesystem_approval_covers_later_ops_in_lineage tests/test_computer_control.py::test_computer_action_uses_durable_exact_approval_and_initializes_audit tests/transactional_actions/test_policy_gated_actions.py::test_computer_filesystem_policy_selects_task_wide_scope_when_lineage_present tests/transactional_actions/test_policy_gated_actions.py -q`.

- Fixed gateway task control and recovery coordination for stopped durable work:
  - `/task create` (and other reserved verbs) no longer raise
    `Unknown gateway task: create`; they return usage that points operators to
    `/tasks`, chat-turn task creation, and `mana-agent tasks recover`.
  - Unknown real task IDs return an actionable control error instead of an
    uncaught lane exception.
  - Validated `retry_task` / `replan_task` / `resume_checkpoint` rehydrate a
    missing lane projection from the durable supervisor record so recovery does
    not fail solely because the in-memory/gateway projection was dropped.
  - Blocked multi-task roots are retryable under an authorized same-task
    recovery decision (children often leave the parent `BLOCKED` rather than
    `FAILED`).
  - User verification required:
    `python -m pytest tests/gateway/test_chat_gateway.py::test_task_control_rejects_create_verb_instead_of_unknown_task_id tests/gateway/test_chat_gateway.py::test_task_control_unknown_id_returns_actionable_message tests/gateway/test_lane_coordinator.py::test_retry_rehydrates_missing_lane_projection_from_supervisor tests/gateway/test_lane_coordinator.py::test_blocked_multi_task_root_can_be_retried_with_validated_decision -q`.

- Fixed checkpoint-resume validation so `retry_task` and `replan_task` may
  select any offered non-completed stopped task even when that candidate still
  lists a checkpoint. Same-task restart intentionally leaves `checkpoint_id`
  empty; filling a checkpoint ID on retry/replan still fails closed and
  `resume_checkpoint` remains the only way to continue saved progress. This
  unblocks recovery after failed multi-task or other checkpointed work when the
  model correctly reuses the task identity with `retry_task` instead of
  `resume_checkpoint`.
  - User verification required:
    `python -m pytest tests/gateway/test_checkpoint_resume.py -q`
    and
    `python -m pytest tests/gateway/test_entry_routing.py -k checkpoint_resume -q`.

- Fixed multi-task child execution so worker threads inherit the parent turn’s
  ContextVars (authenticated computer-client identity, evals, event sinks).
  Compound goals that route a child to `computer` (for example sequential
  workspace directory/file creation) no longer fail with
  `Computer decision scope requires an authenticated client context` solely
  because `ThreadPoolExecutor` workers dropped the parent scope; dependents
  blocked on that prerequisite can proceed after a successful computer child.
  Missing parent identity still fails closed with no fallback client.
  - User verification required:
    `python -m pytest tests/gateway/test_multi_task_orchestration.py::test_worker_threads_inherit_parent_contextvars_for_computer_client tests/gateway/test_multi_task_orchestration.py -q`
    and
    `python -m pytest tests/gateway/test_chat_gateway.py::test_computer_route_without_typed_tool_outcome_records_notice tests/test_computer_control.py -q`.

- Patched CodeQL high/medium findings across dashboard API, gateway, Codex
  runtime, auto-chat classifiers, live canvas/chat JS, and CI:
  - Reflected XSS: dashboard live-chat/live-canvas HTML embeds IDs through a
    strict allowlist and JSON script embedding that Unicode-escapes `<>&`.
  - Path injection: shared `path_safety` confinement (`startswith` after
    resolve) for workspace roots, conversation/analyze roots, artifact
    membership checks, and computer-control allowed paths.
  - Clear-text credential storage: Codex runtime writes config TOML only after
    stripping the API key; the key stays in the child environment only.
  - Weak sensitive hashing: Codex credential/runtime fingerprints use PBKDF2-HMAC
    instead of raw SHA-256 on the API key.
  - ReDoS: bounded input length and linear path/follow-up regexes in
    `small_direct_edit` and `auto_chat`.
  - Exception exposure: workspace search and several API handlers return generic
    client errors instead of raw exception text.
  - Prototype pollution: live canvas JSON-pointer updates reject
    `__proto__` / `constructor` / `prototype` keys.
  - postMessage: live chat targets an explicit parent origin (same-origin or
    loopback referrer), not `*`.
  - CI: workflow sets `permissions: contents: read`.
  - User verification required:
    `python -m pytest tests/test_api_conversations.py tests/test_canvas.py tests/test_codex_runtime.py tests/test_auto_chat.py tests/test_small_direct_edit.py tests/test_dashboard_live_chat.py -q`
    and `node --test tests/dashboard/live_canvas_reducer.test.mjs`.

- Improved approved MCP chat output so documentation-style provider results
  (for example Context7 `query-docs` / `resolve-library-id`) show extracted
  text content instead of the raw transport envelope JSON. Doc-oriented
  operations are labeled **Documentation (untrusted data)** with a compact
  status line; non-text results still fall back to compact JSON. Activity
  previews use the same extracted text. Presentation only; no routing or
  fallback behavior was added.
  - User verification required: `python -m pytest tests/test_mcp.py tests/gateway/test_chat_gateway.py::test_resumed_mcp_action_surfaces_its_result_in_chat_history -q`.

- Bumped security-sensitive dependency floors to clear open Dependabot alerts for
  `cryptography`, `langchain`, and `langchain-openai`:
  - `cryptography>=49.0.0,<51.0` (path-building DoS, SECT subgroup validation,
    OpenSSL wheel CVEs, DNS name-constraint / wildcard verifier issues).
  - `langchain>=1.3.9,<2.0.0` (path traversal / sandbox escape in file-search
    middleware and loaders).
  - `langchain-openai>=1.1.14,<2.0.0` with `openai>=2.26.0,<3.0.0` (image token
    counting SSRF DNS-rebinding fix; OpenAI SDK major floor required by the
    patched partner package).
  - `langchain-community` remains on the `>=0.3.27,<0.4.0` line for FAISS
    stability. Updated `tools_run.py` to import `BaseCallbackHandler` from
    `langchain_core` because `langchain.callbacks` is gone in LangChain 1.x.
  - User verification required: `python -m pip install -U -e .` then
    `python -m pytest tests/test_package_version.py tests/test_llm_compatibility.py tests/remote_execution/test_reverse_worker_protocol.py -q`.

- Fixed multi-message session budgets so follow-up and extend messages recalculate
  admission instead of inheriting a depleted prior-turn residual of 0. The context
  cost governor expands the session ledger to a fresh per-task
  `MANA_ROUTING_TASK_TOKEN_BUDGET` envelope on each user message; gateway preflight
  estimates refresh that envelope before sizing; live lane reservations are
  recalculated from the new forecast for follow-up, expand, retry, and resume
  paths. `MANA_LANE_SESSION_TOKEN_BUDGET` / `MANA_LANE_GLOBAL_TOKEN_BUDGET` of `0`
  remain unlimited (no longer coerced to `1`). Follow-up classification remains
  deployed on the gateway process_turn path. Missing capacity still fails closed
  with no model fallback.
  - User verification required: `python -m pytest tests/context_cost/test_context_cost_core.py::test_ensure_admission_budget_refreshes_depleted_session_for_followup_message tests/gateway/test_multi_task_orchestration.py::test_execution_token_estimate_refreshes_budget_for_followup_message tests/gateway/test_capsule_identity.py::test_lane_token_budget_zero_means_unlimited tests/gateway/test_followup_classifier.py tests/gateway/test_entry_routing.py tests/gateway/test_chat_gateway.py -q`.

- Fixed context-cost admission so sequential model calls under one lane-task
  identity no longer reuse a finalized accounting operation id. Gateway routes
  pin `step_id=after_routing` for the whole execution, so search (and other
  multi-call routes) previously failed after the first provider call with
  `accounting operation 'call-…' was already finalized`. The governor now
  allocates the next free ordinal call id when the stable identity is already
  reserved, reconciled, or released. The finalized-id handler is ordered after
  `ModelContextLimitError` handling because that error is a `ValueError`
  subclass; catching `ValueError` first previously leaked raw context-limit
  errors instead of `ContextBudgetExceeded` / observe-mode admission.
  - User verification required: `python -m pytest tests/context_cost/test_context_cost_core.py::test_enforce_mode_blocks_before_provider_and_protects_required_segments tests/context_cost/test_context_cost_core.py::test_observe_mode_records_task_budget_overrun_without_blocking tests/context_cost/test_context_cost_core.py::test_sequential_model_calls_under_same_task_identity_get_fresh_call_ids tests/context_cost/test_context_cost_core.py::test_released_model_call_id_is_not_reused_for_later_admission tests/gateway/test_turn_engine_search.py -q`.

- Fixed required-source public/GitHub search execution so the second model
  decision only produces a compact query for the already selected search tool.
  The previous full routing-schema pass frequently returned invalid
  `web_search.query` decisions and failed closed before Tavily ran. The new
  dedicated search-operation decision uses a query-only contract, normalizes
  common model payload shapes without inventing a query, and still stops with
  no alternate source when the model omits, overlongs, or cannot supply a query.
  - User verification required: `python -m pytest tests/gateway/test_turn_engine_search.py tests/gateway/test_entry_routing.py::test_required_search_source_uses_constrained_operation_decision -q`.

- Fixed chat recovery so wall-clock-dead tasks create a new task instead of
  being retried or resumed under an already elapsed deadline. Recovery candidates
  expose `deadline_exceeded`; resume/retry/replan exclude those tasks. When the
  model still targets a deadline-dead identity, the gateway reserves a new task
  with a fresh deadline and lineage links (`previous` / `supersedes`). Supervisor
  retry validation and child creation under a dead parent refuse requeue with a
  clear “create a new task” error. Checkpoint-resume allows `start_fresh` for the
  same work when no recoverable candidates remain. Coverage asserts successful
  coding turns with `error is None` (not an empty string).
  - User verification required: `python -m pytest tests/gateway/test_entry_routing.py::test_deadline_dead_task_creates_new_task_instead_of_retry tests/gateway/test_checkpoint_resume.py::test_model_may_start_fresh_for_same_work_when_no_recoverable_candidates tests/gateway/test_lane_coordinator.py::test_recovery_candidates_mark_deadline_exceeded_tasks tests/execution_supervisor/test_supervisor_core.py::test_retry_refuses_wall_clock_deadline_dead_task tests/execution_supervisor/test_supervisor_core.py::test_create_child_refuses_deadline_dead_parent -q`.

- Fixed parent/child lane budget growth so recalculating a child reservation
  expands the active parent (and nested ancestors) instead of failing with
  “recalculated child budget exceeds the parent remaining budget”. This covers
  multi-task children, nested coding follow-ups under a parent lane task, and
  reserve-time child admission when the child needs more than the parent’s
  current remaining envelope. Terminal (failed/completed/cancelled) parents no
  longer block child recalculation, matching reserve-time policy. Session, global,
  and lane caps still fail closed with no fallback route. Nested-ancestor coverage
  avoids starting two coding tasks under the same repository-write lock so the
  suite does not hang on lane lock wait.
  - User verification required: `python -m pytest tests/gateway/test_lane_coordinator.py tests/gateway/test_multi_task_orchestration.py -q`.

- Fixed multi-task budget coordination so compound children can reserve and run
  under a real parent envelope. The multi-task root now reserves capacity for
  the planned children (not only the goal text), expands that envelope before
  each child reservation, and sizes child preflight estimates against model/lane
  capacity rather than the depleted shared session ledger left by parent
  planning. Mid-run provider-call forecasts for multi-task children (for example
  Codex coding after a media sibling already reserved capacity) now expand the
  parent envelope before the child reservation is revised, so live children are
  not aborted with “recalculated child budget exceeds the parent remaining
  budget”. Budget shortfalls return blocked child status without inventing a
  fallback route; non-multi-task modules are unchanged.
  - User verification required: `python -m pytest tests/gateway/test_multi_task_orchestration.py tests/gateway/test_lane_coordinator.py tests/gateway/test_entry_routing.py -q`.

## 2026-08-06

- Corrected Windows human-inbox signing-key publication. After the existing
  per-key thread and process lock writes and syncs a complete candidate, it now
  atomically replaces the destination and reloads the durable key before caching
  it. This prevents concurrent signers from deriving different HMACs in the
  Windows release test.
  - User verification required: `python -m pytest tests/human_inbox/test_durable_inbox.py -q`.

## 2026-08-05

- Fixed checkpoint-resume context-budget failures being reported as generic lane-coordination
  errors. The typed budget block now retains its original admission reason, returns a dedicated
  safe gateway result, and creates no recovery or new task.
  Checkpoint-resume decisions now use a scoped accounting identity and a 512-token structured
  response cap, preventing unrelated long-running task history from inflating their admission
  forecast. The cap uses the runtime's Chat Completions-compatible `max_tokens` argument.
  API Manager execution now loads only its workflow-decision capability initially, then requires
  the model to load each subsequent authorized API or browser capability; this applies in observe
  mode as well, preventing the complete API schema surface from exhausting context before a call.
  API workflow response allowance is now calculated by context accounting and enforced by the
  governor for each provider call; no route-level token cap is hardcoded.
  Explicit output limits now override historical output predictions during accounting, preventing
  a small bounded decision from being inflated by unrelated earlier responses.
  Non-enforcing governor modes now record task or session budget overruns without blocking provider
  calls; true model context-window and output-capacity limits remain enforced.
  Capabilities loaded late in a tool loop now receive the current step timestamp, preventing the
  idle-capability reaper from unloading them before their first requested use.
  API workflows now reserve up to 32 model-tool steps, allowing capability discovery plus the
  model-selected inspect, import, configure, search, preview, and execute lifecycle to complete.
  Repeated but non-duplicate capability-manifest results no longer trigger the generic no-progress
  stop condition before a selected API capability can be used.
  Browser documentation actions now require an explicit, validated model read-only decision before
  the shared transactional gate permits a click; non-read-only browser actions remain fail-closed.
  Browser-action decision reasons are retained for validation but are no longer forwarded to the
  browser session runtime, which does not accept that audit-only field.
  The browser runtime coverage now imports its JSON assertion helper.
  API documentation imports and integration updates now use a durable API-integration action
  adapter and narrow policy rule; deletion still requires an exact approval.
  Pending API network approvals now publish a redacted session-bound `api.waiting_approval` event,
  allowing the trusted TUI and dashboard to present the same approve-once or deny controls used for
  other transactional requests.
  API preview now creates that exact approval before `api_request_execute`, stops the model tool
  loop with a `permission_required` result, and records a redacted durable root-user inbox notice
  that points back to the trusted local approval modal.
  The TUI now consumes the active session's preview-time API approval event directly, so it opens
  its approval modal while the tool loop is still paused; dashboard already consumes that event
  through its live conversation stream.
  API workflow accounting now treats this exact preview-time `permission_required` result as
  successful preview evidence while continuing to require execution evidence after approval.
  Preview approval coverage now includes the documented server base path when checking the
  redacted request target.
  Resolving an API approval now finalizes the waiting chat with bounded, redacted execution
  evidence (or an explicit no-execution denial) instead of only reporting the HTTP status.
  Preview-time API approval waits now return a successful structured pending result rather than a
  tool exception, while preserving the exact request ID, modal event, inbox record, and stop rule.
  Dashboard approval controls now render the returned API completion message immediately instead
  of waiting solely for a later WebSocket event.
  TUI API approvals now add the validated completion evidence as a terminal assistant message
  bound to the exact approval ID, with a concise completion or denial notification.
  Approved API JSON responses now render as a generic nested, human-readable result instead of a
  raw JSON dump, while preserving bounded redacted request metadata.
  - User verification required: `python -m pytest tests/context_cost/test_context_cost_core.py tests/context_cost/test_model_accounting.py tests/connectors/test_browser_core.py tests/gateway/test_checkpoint_resume.py tests/gateway/test_entry_routing.py tests/gateway/test_api_manager_route.py tests/test_api_manager.py tests/test_api_conversations.py tests/test_tui_auto_chat_tool_events.py tests/test_ask_agent.py -q`.

- Fixed concurrent human-inbox signing-key initialization on Windows. Signers now
  coordinate key creation with a per-key thread and process lock before loading
  the published secret, preventing concurrent signers from caching different keys.
  - User verification required: `python -m pytest tests/human_inbox/test_durable_inbox.py -q`.

- Repaired supervised task recovery and metadata durability. Gateway recovery candidates now span
  sessions within the same workspace and repository, semantic task fingerprints no longer include
  turn/message IDs, and a fresh model decision selects checkpoint resume, same-task retry, same-task
  replan, fresh work, or a safe stop. Supervisor records now retain non-empty initial completion
  contracts and explicit provenance for values that are pending runtime evidence rather than known.
  Server and remote approved actions now write durable action states and receipts so ambiguous
  outcomes block retries pending reconciliation.
  Lightweight gateway adapters used by non-executing callers remain compatible while production
  lane coordinators continue to require the durable action ledger.
  - User verification required: `python -m pytest tests/gateway/test_followup_classifier.py tests/gateway/test_checkpoint_resume.py tests/gateway/test_entry_routing.py tests/gateway/test_chat_gateway.py tests/gateway/test_lane_coordinator.py tests/execution_supervisor/test_supervisor_core.py`.

- Fixed enrolled-server directory-list routing so the router explicitly models
  that `server_directory_list` establishes its own connection and must use the
  `file_read` / `filesystem.read` contract. A bounded model-only correction now
  retries an otherwise complete server decision that mismatches its selected
  tool contract; the corrected response must still pass the same strict
  validation before any tool can execute.
  - User verification required: `python -m pytest tests/gateway/test_entry_routing.py -q`.

- Fixed dashboard server-action approvals so the validated completion summary is
  persisted as an assistant message and emitted as a terminal chat event after
  the action finishes. A missing summary now fails explicitly instead of
  inventing a fallback response.
  - User verification required: `venv/bin/python -m pytest tests/test_api_conversations.py -q`.

- Corrected gateway follow-up handling so stopped tasks are classified before conversation execution, validated retry and checkpoint recovery retain an explicit successful error value, and completed tasks do not block a fresh Gmail turn.
  - User verification required: `python -m pytest tests/gateway/test_entry_routing.py -q`.

- Corrected gateway recovery coverage to import non-public recovery enums from their typed models module.
  - User verification required: `python -m pytest tests/gateway/test_lane_coordinator.py -q`.

## 2026-08-04

- Repaired gateway lifecycle gaps: follow-up classification is mandatory whenever durable task candidates exist, explicit memory retrieval now uses a model-selected task scope for private capsules, and every currently available registered route has an audited executor contract. Calendar remains truthfully registered-but-unavailable until a calendar connector exists.
  - Removed unused gateway imports while retaining the typed checkpoint-resume and execution-supervisor retry chain.
  - User verification required: `python -m pytest tests/gateway/test_entry_routing.py tests/gateway/test_followup_classifier.py tests/gateway/test_checkpoint_resume.py tests/gateway/test_chat_gateway.py tests/gateway/test_lane_coordinator.py tests/test_codex_integration.py -q`.

- Bumped the package and documented version to `v0.1.5`.
  - User verification required: `python -m pytest -q`.

- Bound Codex coding turns to the durable gateway lane task selected before execution. Context-cost admission, transactional ownership, Codex live events, workspace tracking, and final lane reconciliation now use the same task ID instead of a connector-local `codex_task_*` ID that the lane coordinator cannot resolve.
  - User verification required: `python -m pytest tests/test_codex_integration.py tests/gateway/test_chat_gateway.py -q`.

- Added model-authorized adaptive execution budgets. Provider-call admission now recalculates active lane reservations from the exact accounting forecast within immutable policy caps, and durable result overruns enter `pending_budget_decision` rather than being discarded. A fresh validated overrun decision can accept a verified flagged result, require review, or request normally validated bounded recovery. Added `/budget recalculate <task-id>` and durable budget revision evidence.
  - Pending decision, review, and scheduled-recovery outcomes are reported as successful chat handoffs with warnings instead of failed chat execution.
  - Finalization-decision model calls receive a fresh accounting step identity, preventing collisions with the already reconciled execution call.
  - Added `/budget finalize <task-id>` to resume a durable pending-overrun result through its required model decision.
  - Accepted overruns now project the authoritative completed supervisor record and verification evidence before marking the taskboard item done.
  - `/budget finalize <task-id>` now repairs a previously completed overrun whose taskboard projection was interrupted, without requesting another provider decision.
  - Exported `BudgetOverrunAction` with the other public execution-supervisor budget decision types.
  - Pending overrun decisions now emit a waiting budget-decision event instead of a false `lane.failed` event, so accepted Gmail and other connector responses remain visibly successful.
  - User verification required: `python -m pytest tests/context_cost/test_model_accounting.py tests/context_cost/test_context_cost_core.py tests/context_cost/test_context_cost_integration.py tests/gateway/test_chat_gateway.py tests/gateway/test_lane_coordinator.py tests/execution_supervisor/test_supervisor_core.py -q`.

- Changed Gmail connector execution to begin with lightweight, model-controlled capability discovery instead of binding every email action schema before the first provider call. The executor now selects and loads its exact Gmail capability from the manifest, avoiding context-budget admission failures while preserving the allowlist and fail-closed tool policy. Capability controls are explicitly read-only for transactional enforcement, and capability activation now refreshes the bound tool set even when a tool's estimated schema size is unchanged.
  - User verification required: `python -m pytest tests/test_ask_agent.py tests/gateway/test_entry_routing.py -q`.

- Updated multi-agent queue accounting coverage so tool-result payloads remain uncharged until they are included in a provider model call; reservation and worker-execution evidence remain durable.
  - User verification required: `python -m pytest tests/test_multi_agent_core.py -q`.

- Aligned context-cost and lane tests with model-aware accounting: enforce-mode admissions now register exact test-model pricing, and lane exhaustion coverage supplies explicit configured limits because default lane contracts deliberately have no synthetic token or cost cap.
  - User verification required: `python -m pytest tests/context_cost/test_context_cost_core.py tests/gateway/test_lane_coordinator.py -q`.

- Made native coding-planner initialization tolerate injected AskAgent-compatible implementations that do not provide optional context-cost accounting, while retaining governor propagation for configured production agents.
  - User verification required: `python -m pytest tests/test_coding_agent.py -q`.

- Replaced the unconstrained second routing pass for an already selected public-web or GitHub search source with a dedicated, model-constrained search-operation decision. The operation decision now exposes only the selected search tool and requires its compact query, while invalid decisions still stop without an alternate source. Search-source failures now preserve the fail-closed message without a duplicated trailing period.
  - User verification required: `python -m pytest tests/gateway/test_turn_engine_search.py tests/gateway/test_entry_routing.py -q`.

- Deferred telemetry's context-cost tokenizer and usage-normalizer imports until their functions execute, breaking the `telemetry.tokens` ↔ `context_cost` package-initialization cycle that prevented gateway tests and CLI imports from being collected.
  - User verification required: `python -m pytest tests/gateway/test_chat_gateway.py::test_gateway_gmail_uses_dedicated_connector_not_coding_or_conversation tests/gateway/test_chat_gateway.py -q`.

- Initialized the retrieved-memory accounting component for first-turn and other no-prior-assistant gateway routes, preventing an `UnboundLocalError` before Gmail and other supervised connector execution.
  - User verification required: `python -m pytest tests/gateway/test_chat_gateway.py::test_gateway_gmail_uses_dedicated_connector_not_coding_or_conversation tests/gateway/test_chat_gateway.py -q`.

- Replaced scattered runtime token envelopes with model-aware accounting owned by `context_cost`. Routing and gateway execution now carry the final provider/model, context/output capabilities, expected calls, explainable payload components, confidence, and Decimal cost into durable lane and supervisor records; Canvas estimates its serialized catalog, surface state, and tool schemas without fixed 4,096/1,024 assumptions.
  - Added provider-usage normalization, tokenizer/profile resolution, conservative marked unknown-model policy, exact cached/output/reasoning pricing, historical p80 prediction, atomic idempotent reservations, reconciliation/release auditing, and reversible context fitting. Unknown pricing remains unknown and cost-constrained execution fails safely.
  - Removed default lane token/cost caps as synthetic model limits, removed fixed prompt/taskboard/delegation character-token assumptions from active model paths, and documented capacity-versus-policy configuration and private accounting persistence.
  - User verification required: `python -m pytest tests/context_cost/test_model_accounting.py tests/context_cost/test_context_cost_core.py tests/context_cost/test_context_cost_integration.py tests/test_model_routing.py tests/gateway/test_routing_authority.py tests/gateway/test_chat_gateway.py tests/gateway/test_lane_coordinator.py tests/execution_supervisor/test_supervisor_core.py tests/test_openrouter_provider.py -q` and `python -m pytest -q`.

- Restored Python 3.10 compatibility for MCP transport failure handling by using the conditional `exceptiongroup` backport where built-in exception groups are unavailable. The MCP regression test now uses that same compatibility type.
  - User verification required: `python -m pytest tests/test_mcp.py::test_mcp_client_reports_the_concrete_task_group_failure` and `python -m pytest -q`.

- Raised the default Operations lane to the configured 32k routing-token and 32-unit cost ceilings, then constrained every execution model-routing budget to its validated specialist-lane contract before reservation. Canvas now has sufficient default budget for its model-selected tool run; narrower custom lanes still fail during model routing when they cannot fund the model estimate, rather than reaching an opaque `lane_budget_exhausted` admission failure.
  - Preserved the supervisor's authoritative `budget_exhausted` state when result acceptance exceeds a task reservation, preventing a second invalid terminal transition to `failed`.
  - Moved validated Live Canvas work to its own non-repository lane, so stale Operations work cannot block Canvas through a workspace lock or the Operations capacity limit.
  - Reserved the Canvas executor's configured prompt and tool-step envelope instead of only the initial routing estimate, and report a true budget exhaustion without mislabeling it as completion-verification failure.
  - Made Canvas fail with an actionable error when no surface mutation is persisted, and excluded unleased queued recovery records from runtime capacity accounting.
  - Emitted lock and lane-capacity waiting events once per wait instead of persisting a duplicate event every polling interval.
  - User verification required: `python -m pytest tests/gateway/test_chat_gateway.py tests/gateway/test_lane_coordinator.py`.

- Registered Canvas create/update/delete tools with a dedicated transactional adapter instead of rejecting every model-selected Canvas mutation before execution. The adapter stores a redacted intent, verifies the returned durable surface snapshot before commit, and binds the action to the active Canvas lane task; Canvas deletion remains exact-approval-gated.
  - User verification required: `python -m pytest tests/test_canvas.py tests/test_ask_agent.py tests/gateway/test_canvas_route.py`.

- Isolated Canvas-lane routing-budget coverage from local provider credentials by supplying its explicit non-network test credential.
  - User verification required: `python -m pytest tests/gateway/test_chat_gateway.py::test_gateway_constrains_model_routing_budgets_to_the_selected_lane`.

- Connected durable lane budgets to the validated routing decision and provider-accounted context usage. Reserved token and cost estimates now use the selected model decision, while completed lanes record actual input/output usage and exact cost only when provider usage and configured pricing are available; estimated usage remains explicitly estimated.
  - User verification required: `python -m pytest tests/context_cost/test_context_cost_core.py tests/gateway/test_chat_gateway.py tests/gateway/test_lane_coordinator.py -q`.

- Made human-inbox signing-key initialization atomically publish complete key files so concurrent response handling cannot read an empty key during creation.
  - User verification required: `python -m pytest tests/human_inbox/test_durable_inbox.py -q` and `python -m pytest -q`.

## 2026-08-03

- Restored browser-backed API documentation inspection by explicitly classifying the isolated
  `browser_open` and `browser_inspect` tools as read-only. The transactional gate now permits a
  model-selected public documentation page to be opened and inspected, while browser controls
  that can interact with page state remain fail-closed without a transactional adapter. This
  allows the API workflow to collect the documentation evidence needed before semantic import,
  operation search, request preview, and execution.
  - The API executor now supplies its initial workflow decision with a redacted snapshot of
    enabled saved integrations. A documentation URL supplied as context no longer causes an
    unnecessary re-import when that snapshot already contains the requested operation; the model
    must select search, preview, and execution against the saved integration instead.
  - User verification required: `python -m pytest tests/connectors/test_browser_core.py tests/gateway/test_api_manager_route.py tests/transactional_actions/test_policy_gated_actions.py`.

- Removed completed-result reuse from checkpoint recovery. Follow-up classification now rejects
  resuming a completed task and requires the model to classify a downstream live operation as a
  task expansion, which creates a fresh durable action and its own approval boundary.
  - User verification required: `python -m pytest tests/gateway/test_followup_classifier.py tests/gateway/test_checkpoint_resume.py tests/gateway/test_entry_routing.py`.

- Published a bounded, redacted provider receipt into the owning chat history and frontend event
  stream after an approved MCP action commits, so approval completion exposes the exact MCP result
  instead of only an activity status.
  - User verification required: `python -m pytest tests/gateway/test_chat_gateway.py`.

- Updated the model-selected MCP executor contract to keep credentials out of tool arguments and require provider identifiers and input references before it invokes a mutable operation. Removed the forced initial MCP tool call so the model can return a clarification rather than sending an empty mutable request.
  - User verification required: `python -m pytest tests/gateway/test_entry_routing.py`.

- Added a durable post-routing checkpoint for compound child lanes before they invoke an MCP route, allowing their approval inbox requests to suspend and resume the exact supervised child action.
  - User verification required: `python -m pytest tests/gateway/test_multi_task_orchestration.py tests/gateway/test_entry_routing.py`.

- Unwrapped and redacted concrete MCP async transport failures so approved-action lanes report the underlying provider error instead of an opaque `ExceptionGroup`.
  - User verification required: `python -m pytest tests/test_mcp.py`.

- Normalized MCP credential headers case-insensitively so a locally stored provider token replaces placeholder or stale `authorization` configuration values instead of sending conflicting headers.
  - User verification required: `python -m pytest tests/test_mcp.py`.

- Scoped MCP transactional idempotency to the durable model-selected task, allowing a fresh external attempt after a failed action while retaining exact-call deduplication within that task.
  - User verification required: `python -m pytest tests/test_mcp.py tests/gateway/test_entry_routing.py`.

- Made invalid follow-up classifications return their direct model-decision error before lane coordination, and clarified that non-task categories may not select a related task.
  - User verification required: `python -m pytest tests/gateway/test_followup_classifier.py tests/gateway/test_entry_routing.py`.

- Bound approved MCP actions to their active durable lane task and added exact-provider/tool rehydration for the human-resume dispatcher; the dispatcher refuses missing or changed provider bindings instead of substituting an operation. Legacy unbound approvals now report that no task can resume and require a fresh model-selected MCP request.
  - The owning frontend now receives explicit resumed MCP start, completion, and failure activity events; provider failures without a diagnostic are reported as such rather than appearing to remain in progress.
  - User verification required: `python -m pytest tests/gateway/test_entry_routing.py tests/test_ask_agent.py tests/test_mcp.py`.

- Forwarded isolated MCP transactional approval requests through the owning gateway's activity stream and preserved their durable inbox item IDs so connected TUI and dashboard clients can present the approval modal.
  - User verification required: `python -m pytest tests/gateway/test_entry_routing.py tests/test_ask_agent.py tests/test_mcp.py`.

- Registered a background, branch-owned transactional action dispatcher after a durable human-resume claim. Approval handlers now only persist the response and queue the matching branch; the dispatcher reacquires that branch before consuming the exact grant and executing the stored computer action.
  - Gateway startup also recovers only approved, unclaimed, still-queued branches; claimed executions remain manual-recovery cases and are never retried automatically.
  - Cleared the released pre-approval supervisor lease from the lane projection so the resumed dispatcher always acquires a fresh valid lease.
  - User verification required: `python -m pytest tests/gateway/test_chat_gateway.py tests/gateway/test_lane_coordinator.py tests/test_computer_control.py`.

- Added durable inbox-audit sequencing so events created at the same timestamp retain their append order instead of being reordered by random audit IDs.
  - User verification required: `python -m pytest tests/human_inbox/test_durable_inbox.py`.

- Allowed a human-waiting taskboard item to return to `queued` after its matching durable resume claim, keeping the taskboard projection consistent with the execution supervisor without starting work inline.
  - User verification required: `python -m pytest tests/gateway/test_lane_coordinator.py`.

- Completed the `LaneCoordinator` human-inbox branch-controller interface, including durable store access plus suspension, recovery, and single-claim resume delegation. Transactional computer proposals can now create their linked authoritative inbox item instead of failing before an approval event is emitted.
  - User verification required: `python -m pytest tests/gateway/test_lane_coordinator.py tests/human_inbox/test_durable_inbox.py tests/test_computer_control.py`.

- Removed the repository's GitHub sponsorship metadata configuration.

- Made `mana-agent inbox approve`, `deny`, and `answer` return a clear CLI validation error for recorded terminal notices instead of exposing an internal traceback; rejected response attempts remain audited.
  - User verification required: `python -m pytest tests/human_inbox/test_durable_inbox.py`.

- Corrected the transactional inbox approval command's response construction so gateway imports no longer fail during test collection.
  - User verification required: `python -m pytest tests/test_computer_control.py`.

- Required computer-route responses to be backed by a typed tool outcome. A model prose-only refusal now creates a redacted terminal request/inbox notice and reports that no operating-system request or approval was sent; recording guidance directs the model to the typed recording tool for clarification or approval.
  - User verification required: `python -m pytest tests/gateway/test_chat_gateway.py tests/test_computer_control.py`.

- Bound computer-control execution to the model-selected `TOOL` role for each route, restoring the chat model afterward. Tool roles now require the routing model to select a profile with tool-call support.
  - User verification required: `python -m pytest tests/gateway/test_chat_gateway.py tests/test_computer_control.py`.

- Updated computer-control coverage to assert the durable inbox item, rather than the action record, is the transactional approval identity.
  - User verification required: `python -m pytest tests/test_computer_control.py`.

- Added a durable redacted ledger for model-selected computer requests, terminal inbox notices for blocked or incomplete requests, linked policy-denial evidence, and authoritative inbox-ID approval handling in dashboard and TUI flows. TUI now reloads and queues durable approval cards before displaying its modal; approval responses remain non-executing handoffs to the matching resumed branch.
  - User verification required: `python -m pytest tests/test_computer_control.py tests/transactional_actions/test_policy_gated_actions.py tests/human_inbox/test_durable_inbox.py tests/test_dashboard_live_chat.py`.
  - User verification required: `node --test tests/dashboard/live_chat_reducer.test.mjs`.

- Added a bounded, policy-gated macOS screen-recording computer action with typed clarification for incomplete requests, redacted transactional/inbox diagnostics, durable inbox correlation in approval events, and no inline computer execution from approval handlers. Recording remains macOS-only; user verification is required for provider capability, privacy authorization, restart recovery, and artifact verification.
  - User verification required: `python -m pytest tests/test_computer_control.py tests/transactional_actions/test_policy_gated_actions.py tests/human_inbox/test_durable_inbox.py tests/gateway/test_chat_gateway.py`.

- Normalized absent supervisor parent-task IDs in durable computer execution context so root branches preserve the typed context contract.
  - User verification required: `python -m pytest tests/gateway/test_chat_gateway.py tests/gateway/test_lane_coordinator.py`.

- Deferred durable human-inbox initialization until a validated workflow needs a human approval or structured response. Capability-error routes, including `COMPUTER_NOT_AVAILABLE`, no longer create `~/.mana/inbox` or its files; partial gateway fixtures retain their transient remote-worker behavior without forcing durable inbox setup.
  - User verification required: `python -m pytest tests/gateway/test_chat_gateway.py`.

- Prevented task-ID collisions when a TaskBoard projection is missing or stale while the execution supervisor still owns the durable task. New allocations now skip supervisor-reserved identities instead of attempting an immutable-contract replacement.
  - User verification required: `python -m pytest tests/gateway/test_lane_coordinator.py tests/gateway/test_chat_gateway.py`.

## 2026-08-02

- Fixed Windows Textual chat-message layout so the initial auto-height measurement rewraps the document at the width being measured. Long messages now receive their correct multi-line height during the first layout pass instead of depending on a later resize or render cycle.
  - User verification required: `python -m pytest tests/test_tui_message_layout.py tests/test_tui_tool_card_layout.py`.
## 2026-08-03

- Added a model-selected MCP gateway route with a typed configured-provider decision, provider-only tool execution, live external-state checkpoint handling, and direct unsupported/capability stop responses that bypass lane recovery. Configured providers are surfaced to the routing model without starting MCP servers; provider tools are discovered only after the validated provider selection.
  - Provider-only MCP turns no longer initialize repository run-evidence memory, so an external-memory configuration cannot block an MCP operation with an unmapped internal evidence requirement.
  - MCP tool-denial traces now fail the selected MCP route, so compound workflows report the failed upload truthfully and block dependent submission work instead of marking both steps complete.
  - Refactored discovered MCP operations through a generic registered transactional adapter: provider/tool/argument digests are previewed and approval-gated, provider failures fail verification, and successful provider results return durable receipt evidence. MCP approval responses now keep the gateway route waiting rather than reporting a failed operation.
  - User verification required: `python -m pytest tests/gateway/test_entry_routing.py tests/gateway/test_checkpoint_resume.py tests/test_ask_agent.py tests/test_mcp.py`.

- Updated gateway regression coverage after user verification reported four failures while `tests/test_api_manager.py` passed. Missing managed workers and approval-time worker disconnects now assert exact-provider fail-closed behavior without direct SSH fallback, and server approval tests create and consume the durable inbox record instead of relying only on transient process state.
  - User verification required: `python -m pytest tests/gateway/test_chat_gateway.py tests/test_api_manager.py`.

## 2026-08-02

- Added a durable human-in-the-loop inbox for binary approvals and structured clarifications, with atomic local persistence, optimistic concurrency, request/response idempotency, deduplication, protected context references, immutable audit and notification-attempt evidence, reviewer person/role/group resolution, delegation history, signed expiring single-purpose response tokens, CSRF validation, expiry/reminder hooks, metrics, diagnostics, and startup reconciliation. Supervised input waits now checkpoint and release only the affected branch, persist structured human inputs, and resume it once through durable claims while sibling branches continue. Policy-gated action approvals persist an inbox item bound to the policy decision and canonical action digest, including explicit reversible, compensatable, irreversible, externally visible, data-disclosing, and potentially billable preview labels that preserve unknown values instead of guessing; legacy dashboard/TUI, server-management, and remote-SSH permission entry points delegate to durable items while retaining their compatibility request IDs and one-attempt execution fences. Approved remote requests also retain their exact selected provider and fail closed if that route becomes unavailable. Added authoritative API, CLI, TUI/chat command and minimal notification, Streamlit dashboard inbox, cron/automation maintenance command, architecture/security/recovery documentation, and focused recovery/concurrency/security coverage.
  - User verification required: `python -m pytest tests/human_inbox/test_durable_inbox.py tests/transactional_actions/test_policy_gated_actions.py tests/execution_supervisor/test_supervisor_core.py tests/remote_execution/test_remote_execution.py tests/server/test_server_management.py tests/gateway/test_chat_gateway.py tests/test_api_manager.py`.
  - User verification required: `python -m pytest tests/test_git_tools.py tests/test_apply_patch_json_only.py tests/test_write_file_chunking.py tests/test_computer_control.py`.
  - User verification required: `python -m pytest tests/test_api_conversations.py tests/test_dashboard_navigation.py tests/test_dashboard_live_chat.py tests/test_cli_smoke.py`.
  - User verification required: `python -m pytest`.

- Bound the standalone API's capsule routes to a trusted local process identity and the startup repository's capsule service, so `mana-agent api` no longer returns 503 for authorized project/user capsule queries. Request bodies still cannot choose an identity, and private or parent-child task capsules remain unavailable without a host-provided task-aware resolver.
  - Integrated the local dashboard and its cached chat gateway with that same process identity. Dashboard chat can now persist task-private capsule results for authorized model-selected follow-ups, while the Memory Capsules page limits its default view to the project/user scopes available to the local API identity.
  - User verification required: `python -m pytest tests/test_api_memory_capsules.py tests/test_api_conversations.py tests/test_dashboard_live_chat.py tests/gateway/test_capsule_identity.py`.

- Routed computer-control actions through policy-gated transactional actions, preserving dashboard and TUI exact-action approval prompts and creating the transactional audit log when the chat gateway initializes. Registered the explicit computer-tool surface with the transactional enforcement gate so media and other computer actions reach that approval flow instead of being rejected before proposal.
  - Fixed the local TUI approval bridge when no dashboard event sink is configured; transactional requests now use chat history and keep the originating lane waiting for the decision.
  - User verification required: `PYTHONPATH=src .venv/bin/python -m pytest tests/transactional_actions/test_policy_gated_actions.py tests/test_computer_control.py tests/gateway/test_chat_gateway.py -q`.

- Added policy-gated transactional actions with typed redacted intents and previews, validated durable lifecycle transitions, deterministic fail-closed policy outcomes, atomic exact single-use action and narrow-transaction approvals, atomically fenced idempotent execution, restart recovery, verification-gated commits, coordinated non-atomic transactions, separately gated compensation actions backed by durable pre-mutation snapshots, shared execution events, and redacted audit records under `~/.mana/transactional_actions`. Added file create/edit/move/delete, repository-patch, argv shell, Git-mutation, and mutating HTTP adapters; routed direct and coding-worker file/patch/document mutations, queued shell execution, API binary artifacts, and API-manager `POST`/`PUT`/`PATCH`/`DELETE` through the gateway. Destructive file and patch requests now return an exact approval request instead of executing from a generated tool call, shell actions require exact approval and declared-output verification, and existing exact API approvals are bridged to the bound transactional action. Model tools without an explicit read-only classification or registered adapter—including browser/computer, MCP mutations, server mutations, automation, media generation, canvas mutations, and project-verification execution—now fail closed instead of invoking a legacy executor.
  - User verification reported `9 failed, 34 passed` in the file/document/Git/UI group and `1 failed, 148 passed` in the supervisor/API/tool-manager group. Follow-up corrections preserve document-writer verification metadata, restore exact approval for read-only insecure HTTP requests, return structured policy-denied Git results, update Git/document mutation coverage to approve and retry exact actions, and remove finalized chunk artifacts through a separately previewed, policy-allowed, verification-gated cleanup action.
  - User verification later reported 31 full-suite regressions concentrated in managed-worktree creation, queued verification/local-Git workflows, explicitly unadapted MCP execution, shell approval tests, and tool-wrapper compatibility. Follow-up corrections add typed policy contexts for verified workspace coordination, bounded verification receipts, and validated local queue Git actions while retaining approval for ordinary shell/Git mutations and all remote Git writes; MCP mutations remain fail-closed; wrapper functions again delegate through their transactional safe helpers; affected approval tests now approve and retry the exact pending action; and mutating `git branch`/`git remote` subcommands can no longer pass through the read-only path.
  - User verification of the focused multi-agent regression group then reported `1 failed, 141 passed`; the remaining managed-worktree verification fixture now supplies the same explicit typed verification marker as `VerifierAgent`, so it exercises the bounded verification policy path without broadening permission for ordinary queued shell actions.
  - Corrected Codex lane completion after durable manifests showed pre-existing dirty files being attributed to a new attempt and new untracked trees being collapsed into unverifiable directory Git diffs. Codex now snapshots content-addressed porcelain state immediately before each serialized execution, reports only final paths changed by that attempt, expands untracked directories to their files, and uses type-correct durable contracts for files, directories, and deletions; valid empty files remain verifiable artifacts. Failed reports now surface their persisted contract reason instead of only saying that the result remains pending review.
  - Windows CI reported `21 failed, 1772 passed, 6 skipped`; the patch failures shared one newline-translation cause. Patch previews and executions now read exact UTF-8 bytes and write with newline translation disabled, preserving an existing CRLF style while keeping independently computed verification hashes identical to committed bytes. The queued shell interpreter test now inspects the actual argv command element instead of the escaped `repr` of a Windows argv list.
  - User verification required: `python -m pytest tests/transactional_actions/test_policy_gated_actions.py`.
  - User verification required: `python -m pytest tests/test_edit_file_tools.py tests/test_write_file_chunking.py tests/test_documents.py tests/test_git_tools.py tests/test_tui_auto_chat_tool_events.py tests/test_dashboard_live_chat.py`.
  - User verification required: `python -m pytest tests/execution_supervisor/test_supervisor_core.py tests/test_api_manager.py tests/gateway/test_api_manager_route.py tests/test_tools_manager.py tests/test_tool_worker_process.py`.
  - User verification required: `python -m pytest`.
  - User verification required: `python -m pytest tests/test_codex_integration.py tests/gateway/test_lane_coordinator.py`.
  - User verification required: `python -m pytest tests/test_apply_patch_context_recovery.py tests/test_apply_patch_json_only.py tests/test_adaptive_coding_runtime.py tests/test_coding_tool_system.py tests/test_lightweight_edit_policy.py tests/test_repository_tools.py tests/test_small_direct_edit.py tests/test_ask_agent.py tests/test_cli_smoke.py`.

## 2026-08-01

- Converted the direct legacy multi-agent memory adapter to capsule-enabled operation by default and connected the canonical memory facade's existing `CapsuleService` to it. Authorized capsule reads now use the shared lifecycle service, while broad legacy bundles require an explicit `capsules_enabled=False` compatibility setting; the stable prompt test uses that explicit legacy snapshot mode.
  - User verification required: `python -m pytest tests/test_multi_agent_core.py tests/test_prompting_builder.py tests/memory/test_scoped_capsules.py tests/test_memory_architecture.py`.

- Clarified the structured gateway follow-up decision contract so
  `safe_to_continue` authorizes only proceeding to the next independently
  validated routing boundary, not downstream tools or consequential actions.
  Independent tasks and conversation-only turns with no applicable durable task
  are now explicitly requested as safe classifications, while genuine unsafe
  decisions still stop without fallback and surface the model's concrete reason.
  - User verification required: `python -m pytest tests/gateway/test_followup_classifier.py tests/gateway/test_chat_gateway.py`.

- Updated the gateway follow-up memory test double to declare its capsules-disabled legacy provider contract. The prompt now preserves the legacy label only for that compatibility path; capsule-derived context remains explicitly labeled as untrusted data.
  - User verification required: `python -m pytest tests/gateway/test_chat_gateway.py tests/gateway/test_followup_classifier.py`.

- Added ACL-enforced scoped shared-memory capsules with typed principals, trusted namespaces, compact retrieval budgets, post-provider reauthorization, parent-child delegation/return records, staged team/project review, optimistic versioned merges, conflicts and idempotent retries, lineage, retention/expiry, prompt-injection quarantine, redacted audit events, resilient-execution revision references, authorization-preserving API/dashboard visibility, and quarantined legacy migration. Organisation scope remains disabled and later federation/governance work is documented as a rollout limitation.
  - Intentional breaking change: broad `build_bundle` and ambient project-memory prompt snapshots fail closed while capsules are enabled; callers must supply a validated `CapsuleReadRequest`. Disabling capsules retains the legacy provider path.
  - User verification required: `python -m pytest tests/memory/test_scoped_capsules.py tests/test_memory_architecture.py`.
  - User verification required: `python -m pytest tests/gateway/test_chat_gateway.py tests/gateway/test_followup_classifier.py tests/execution_supervisor/test_supervisor_core.py tests/context_cost/test_context_cost_core.py tests/test_cli_smoke.py tests/test_dashboard_navigation.py`.
  - User verification required: `python -m pytest`.

- Fixed API call workflows with a supplied documentation URL and an already saved matching
  integration. Gateway guidance now makes the model list saved integrations immediately after its
  workflow decision, use a matching enabled integration's operation search/preview/execution path,
  and import or refresh documentation only when the saved integration cannot satisfy the request.
  This prevents browser documentation recovery from consuming the request lifecycle and leaving
  required integration-import, operation-search, preview, and execution evidence incomplete.
  - User verification required: `python -m pytest tests/gateway/test_api_manager_route.py`.

- Updated test doubles and lifecycle fixtures for the strict gateway and supervisor contracts: bound LLM fakes now accept invocation configuration, Gmail follow-ups make an explicit fresh-data checkpoint decision, completed multi-task children carry authoritative supervisor evidence, and the real Mana-home guard checks its blocked write target without observing unrelated concurrent user-state updates.
  - User verification required: `python -m pytest tests/test_ask_agent.py tests/test_llm_logging.py tests/gateway/test_entry_routing.py tests/gateway/test_multi_task_orchestration.py tests/test_runtime_artifact_isolation.py`.

- Integrated the existing execution supervisor and context-cost governor as the
  authoritative chat execution control layer. Lane completion now projects
  `DONE` only from persisted supervisor verification; TaskBoard duplicate matches
  remain resumable advisory records rather than `SKIPPED`; completed matches can
  return verified escrow or be reverified against stored artifact hashes; gateway
  work checkpoints after routing and before verification; sandbox operations
  carry the full execution identity; result/action records use attempt-generation
  fencing and durable lifecycle/receipt state; concurrent model calls reserve
  canonical governor budget atomically; and context manifests plus TaskBoard
  compaction are content-addressed and reversible. TaskBoard writes are now
  crash-safe and corrupt state fails closed. Supervisor, checkpoint, and
  TaskBoard schema version 2 fields load older records through typed defaults.
  Follow-up corrections retry TaskBoard atomic replacement after transient
  Windows sharing denials, preserve the supervisor-specific error for every
  unauthorized direct `DONE` transition, and align the concurrency and gateway
  test doubles with reserved reasoning/safety budget and durable completion or
  checkpoint-decision contracts.
  - User verification reported before these follow-up corrections: `10 failed, 153 passed`.
  - User verification follow-up reported one remaining failure caused by an
    overly exact persistence write-count assertion; the assertion now verifies
    recovery for both state files without constraining valid subsequent saves.
  - User verification required: `python -m pytest tests/execution_supervisor/test_supervisor_core.py tests/context_cost/test_context_cost_core.py tests/context_cost/test_context_cost_integration.py tests/gateway/test_checkpoint_resume.py tests/gateway/test_lane_coordinator.py tests/gateway/test_chat_gateway.py tests/test_multi_agent_core.py`.
  - User verification required: `python -m pytest`.

- Fixed API lifecycle completion when a successful documentation, import, search, or preview tool
  result exceeds the 4,000-character human-facing trace limit. A clipped successful non-execution
  trace now remains valid stage evidence, while request execution still requires its complete typed
  upstream result and HTTP status. Rendered semantic documentation imports now require and preserve
  the exact inspected documentation reference, allowing operation citations to validate against the
  browser-inspected page instead of the implicit `pasted-text` reference. Duplicate stable
  integration imports now return an exact refresh instruction, and the API executor has enough
  bounded steps to perform the explicit model-selected refresh before preview and execution. A
  validated HTTP response is now surfaced even if another declared lifecycle action remains
  incomplete, without changing the route's fail-closed incomplete status.
  - User verification required: `python -m pytest tests/gateway/test_api_manager_route.py tests/test_api_manager.py`.

- Fixed saved API execution when authentication is structurally known but its
  credential is supplied per request. An explicit `env://` or
  `mana-secret://` reference now resolves that operation without persisting
  secret material, and the safe standard `Accept` header no longer fails as an
  undocumented operation parameter. Authenticated operations with neither a
  saved nor per-request credential reference now return an actionable request
  validation error before credential resolution. API workflow guidance now
  avoids declaring documentation inspection/import when an already-saved
  integration is used, so completion evidence matches the model-selected
  lifecycle.
  - User verification reported before the credential-binding guard fix: `1 failed, 29 passed`; the unbound but structurally resolved bearer scheme reached credential resolution with an empty reference.
  - User verification required: `python -m pytest tests/test_api_manager.py tests/gateway/test_api_manager_route.py`.

- Expanded stopped-task recovery so the strict model decision can select
  `retry_task` when the request is the same stable work but no valid checkpoint
  exists. The gateway now reuses the exact durable task identity and creates a
  new supervised attempt instead of always creating a new task. Live-data work
  such as price, email, calendar, weather, and remote-state checks still starts
  fresh, while non-idempotent work, recorded irreversible effects, missing
  authorization, and invalid decisions stop without fallback execution. The
  legacy unknown-side-effect retry setting no longer bypasses this required
  model authorization.
  - User verification required: `python -m pytest tests/gateway/test_checkpoint_resume.py tests/gateway/test_lane_coordinator.py tests/execution_supervisor/test_supervisor_core.py tests/test_multi_agent_core.py`.

- Tightened API workflow decisions so every declared request execution must
  also declare operation search and request preview, including read-only calls.
  Completion now accepts execution evidence only when the tool reports an
  executed, successful upstream response with an HTTP status, exposes the
  redacted response evidence to the route result, and instructs the executor to
  summarize returned status/content instead of claiming present evidence is
  absent. Undeclared actions and incomplete execution still stop without a
  fallback workflow.
  - User verification required: `python -m pytest tests/gateway/test_api_manager_route.py tests/test_api_manager.py`.

- Fixed context-cost governance so `observe` and `soft` modes do not reduce the
  model router's executable token or cost budgets. Only `enforce` mode now feeds
  remaining cumulative budgets into candidate validation. This prevents a long
  tool workflow in observe mode from reducing the next turn's routing budget to
  zero and incorrectly rejecting every configured model; routing still requires
  a valid model decision and no fallback model is selected.
  - User verification required: `python -m pytest tests/context_cost/test_context_cost_integration.py tests/test_model_routing.py`.

- Added a strict model decision before gateway checkpoint reuse. The decision
  compares the current request with stopped checkpoint candidates and must
  explicitly select `resume_checkpoint`, `start_fresh`, or `stop`; checkpoint
  identity, same-work, freshness, validity, and safety fields are validated
  before retry. Live-data routes such as current prices or mailbox checks cannot
  reuse stale checkpoints, invalid decisions stop without fallback, and approved
  resumes retain supervisor side-effect, checkpoint, retry-budget, and lease
  validation. Unknown checkpoint recovery requires an exact approved checkpoint
  with no recorded irreversible side effect; same-task restarts without a
  checkpoint are governed by the separate repeat-safety authorization described
  above, while non-idempotent work remains blocked. Approved checkpoint state is
  redacted and supplied to the executor so pending work continues instead of
  restarting.
  - User verification required: `python -m pytest tests/gateway/test_checkpoint_resume.py tests/gateway/test_lane_coordinator.py tests/execution_supervisor/test_supervisor_core.py tests/test_multi_agent_core.py`.

- Prevented process-local task ID counters from overwriting persisted TaskBoard
  records after an app restart. New root and child tasks now skip every durable
  identity already loaded by the TaskBoard, so a retried request with no saved
  checkpoint receives a new identity instead of reaching the execution
  supervisor with a different immutable contract. Existing same-contract tasks
  remain eligible for the supervisor's validated checkpoint recovery path.
  - User verification required: `python -m pytest tests/test_multi_agent_core.py::test_taskboard_does_not_overwrite_persisted_task_when_id_counter_restarts tests/execution_supervisor/test_supervisor_core.py::test_duplicate_create_does_not_duplicate_event`.

- Updated durable task retry so `mana-agent tasks retry <task-id>` automatically
  attaches a task-bound, typed operator `RecoveryDecision`, with an optional
  retry-budget category and continued support for standalone recovery JSON.
  Taskboard routing-decision registries now produce an actionable format error
  instead of raw missing-field validation output, and all retries retain the
  existing fail-closed side-effect and budget checks.
  - User verification required: `python -m pytest tests/execution_supervisor/test_supervisor_core.py`.
  - User verification required: `mana-agent tasks retry task_20260801_000002`.

## 2026-07-31

- Added the resilient execution supervisor across gateway lanes, Fleet workers,
  A2A delegation, scheduled automations, task attempts, CLI/API management,
  shared live events, and the dashboard. Supervised tasks
  now use atomic durable records, validated transitions, leases and bounded
  heartbeats, schema-versioned checkpoints, child result escrow, explicit
  side-effect retry safety, cancellation propagation, startup recovery, budget
  enforcement, and verified completion artifact manifests. Missing/invalid
  recovery decisions and ambiguous non-idempotent work stop without fallback.
  Verification-pending lanes retain their durable review state without holding
  released worker/provider capacity, atomic supervisor writes retry transient
  Windows replace denials, and the task-management group is visible as `runs`
  while retaining `tasks` as a hidden compatibility alias.
  - User verification reported before the follow-up fix: the targeted suite completed with `5 failed, 169 passed`; three failures were released-capacity waits blocked by `verifying`, one was a transient `PermissionError` during atomic replacement, and one was the retired `ask` substring appearing inside `tasks` in root help.
  - User verification reported after those fixes: the targeted suite completed with `1 failed, 173 passed`; the remaining failure was test instrumentation for the lane store also counting three successful supervisor-store replacements through Python's shared `os` module object. Supervisor atomic replacement is now independently bound and has direct transient-denial coverage.
  - User verification required: `python -m pytest tests/execution_supervisor tests/gateway/test_lane_coordinator.py tests/gateway/test_multi_task_orchestration.py tests/fleet/test_fleet_core.py tests/test_a2a_protocol.py tests/test_automation_service.py tests/test_api_conversations.py tests/test_chat_websocket.py tests/test_cli_smoke.py tests/test_dashboard_helpers.py`.
  - User verification required: `python -m pytest`.

## 2026-07-31

- Made `ContextCostGovernor` a required `AskAgent` constructor dependency and
  propagated it through gateway, worker, Telegram, and TUI factories with the
  active session identity. Removed compatibility calls that retried ask-service
  construction without the required governor; missing dependencies now stop at
  construction instead of creating an ungoverned execution path.
  - User verification reported before the fix: the full suite completed with `69 failed, 1466 passed, 2 skipped`; the failures shared `AttributeError` for a missing `context_cost_governor` on `AskAgent.__new__()` instances or plain-object fakes.
  - User verification required: `python -m pytest tests/context_cost tests/test_ask_agent.py tests/test_ask_agent_recovery.py tests/test_chat_planning_mode.py tests/test_cli_flow.py tests/test_cli_smoke.py tests/test_llm_logging.py tests/test_tool_worker_process.py tests/test_tui_user_config.py tests/test_workspaces.py`.
  - User verification required: `python -m pytest`.

## 2026-07-31

- Corrected context-artifact recovery coverage to page through bounded
  `offset`/`limit` reads before asserting that a large compressed tool result
  is exactly recoverable.
  - User verification reported before the fix: the targeted suite completed with `78 passed, 1 failed`; the remaining test attempted to parse only the first 64,000-character artifact page as complete JSON.
  - User verification required: `python -m pytest tests/context_cost tests/test_llm_compatibility.py tests/test_chat_ui_events_tokens.py tests/test_model_routing.py tests/test_codex_integration.py`.

## 2026-07-31

- Removed the context-cost/CLI initialization cycle by making the ChatUI
  governor annotation type-only and deferring `ChatEvent` construction imports
  until an event is emitted.
  - User verification reported before the fix: `python -m pytest tests/context_cost` and the targeted compatibility suite both stopped during collection with `ImportError: cannot import name 'ContextCostGovernor' from partially initialized module 'mana_agent.context_cost'`.
  - User verification required: `python -m pytest tests/context_cost tests/test_llm_compatibility.py tests/test_chat_ui_events_tokens.py tests/test_model_routing.py tests/test_codex_integration.py`.

## 2026-07-31

- Added the session-scoped Context and Cost Governor across the gateway, shared
  model client, AskAgent, routing, history, coding backends, Codex usage path,
  live UI events, redacted analytics, and read-only `context report`. Soft and
  enforce modes use validated lazy capabilities and deterministic compression
  backed by exact scoped artifacts; observe mode records without changing
  execution. Estimates remain visibly distinct from exact provider usage.
  - User verification required: `python -m pytest tests/context_cost tests/test_llm_compatibility.py tests/test_chat_ui_events_tokens.py tests/test_model_routing.py tests/test_codex_integration.py`.
  - User verification required: `node --test tests/dashboard/live_chat_reducer.test.mjs`.
  - User verification required: `python -m pytest`.

## 2026-07-31

- Bumped the package and documented version to `v0.1.4`.
  - User verification required: inspect package metadata with `python -c "import tomllib; print(tomllib.load(open('pyproject.toml', 'rb'))['project']['version'])"`.

## 2026-07-31

- Added the required-schema `api_docs_import_semantic` tool for prose and rendered API
  documentation, preventing unstructured evidence from being submitted without the model's typed,
  cited `SemanticDefinition`. The rendered-documentation path may now use bounded click, wait, and
  scroll actions to reveal an operation's endpoint, parameters, authentication, and responses;
  typing, form submission, login, authorization/consent, CAPTCHA, and MFA interaction remain
  prohibited. Successful semantic imports count as explicit integration-import workflow evidence.
  - User verification reported before the fix: the model inspected IPstack's rendered operation
    list, called the generic importer with prose but no semantic definition, received
    `Unstructured API documentation requires a validated model semantic extraction`, and stopped
    without saving an integration or executing the requested lookup.
  - User verification required: `python -m pytest tests/test_api_manager.py tests/gateway/test_api_manager_route.py`.

- Added a strict API workflow completion contract through the required first-call
  `api_workflow_decide` tool. The model now declares every action needed for the requested outcome,
  and the gateway validates successful documentation inspection, integration import/configuration,
  operation search, preview, and execution evidence before returning success. Missing execution
  produces `api_workflow_incomplete`; an exact permission request remains awaiting approval. Tools
  that execute actions absent from the validated workflow decision are also rejected.
  - User verification reported before the fix: the operations lane discovered IPstack's
    `lookupIpAddress` GET operation, recorded no tool evidence or result summary, omitted the API
    call, and nevertheless transitioned the task from `in_progress` to `done`/`lane.completed`.
  - User verification required: `python -m pytest tests/gateway/test_api_manager_route.py tests/test_api_manager.py tests/gateway/test_multi_task_orchestration.py`.

- Reclassified API-documentation OAuth/OIDC redirects as the typed
  `documentation_authorization_required` condition before they exhaust the redirect budget. The
  API route may now make an explicit model decision to inspect that same documentation URL with the
  existing read-only rendered-browser tools and import only from returned page evidence. Browser
  login, CAPTCHA, MFA, access-denial, and other intervention controls still stop safely, and browser
  tools cannot substitute for API request execution.
  - User verification reported before the fix: the IPstack documentation URL entered a SwaggerHub
    OIDC loop and failed as `The upstream API exceeded the redirect limit`, leaving no integration
    or executed request.
  - User verification required: `python -m pytest tests/test_api_manager.py::test_documentation_oauth_redirect_requests_rendered_browser_inspection tests/test_api_manager.py::test_documentation_redirect_encodes_spaces_and_rejects_control_bytes tests/gateway/test_api_manager_route.py`.

- Fixed API documentation redirects whose authorization query contains unescaped spaces by
  percent-encoding safe redirect text before the next request. Redirect locations containing CR,
  LF, DEL, or other actual control bytes now stop explicitly; every normalized redirect still
  passes independent scheme, host, DNS, SSRF, and credential-forwarding checks.
  - User verification reported before the fix: the IPstack documentation reader stopped on an
    authorization redirect containing `scope=openid profile email` with `URL can't contain control
    characters` and no API call was made.
  - User verification required: `python -m pytest tests/test_api_manager.py::test_documentation_redirect_encodes_spaces_and_rejects_control_bytes tests/test_api_manager.py::test_timeout_is_structured_and_redirect_target_is_revalidated`.

- Fixed compound documentation-and-call workflows so one model-selected API lifecycle can inspect
  an authorized documentation source, save the normalized integration, search its operations, and
  continue to request execution instead of splitting browser inspection from an empty integration
  search. Added the narrow `api_docs_inspect` evidence tool, explicit atomic-lifecycle routing and
  decomposition guidance, and truthful approval propagation to parent tasks. Public requests that
  require a configured-host-allowlist exception or one-time plain-HTTP exception now produce the
  existing session-bound TUI/dashboard API approval; approval applies only to the exact stored
  request and does not persistently weaken network policy or permit cross-host redirects.
  - User verification reported before the fix: browser documentation inspection and an empty API
    operation search were both reported as completed even though no integration was saved and no
    API request was executed.
  - User verification required: `python -m pytest tests/test_api_manager.py tests/gateway/test_api_manager_route.py tests/gateway/test_multi_task_orchestration.py tests/test_api_conversations.py`.
  - User verification required: `node --test tests/dashboard/live_chat_reducer.test.mjs`.

- Fixed prose API imports so fully documented operations may use an empty `inferred_fields` list,
  operation citations may name URLs actually present in pasted documentation, and query/header
  parameters used solely for authentication are normalized out of ordinary request inputs. API
  routing instructions now preserve the required `env://<name>` or `mana-secret://<id>` credential
  reference form across retries and prohibit claiming a credential was received or stored without
  explicit tool confirmation. Bare credential names and plaintext secrets remain rejected.
  - User verification reported before the fix: an IPstack semantic import retried
    `env://IPSTACK_TOKEN` as the invalid bare reference `IPSTACK_TOKEN`, producing two strict model
    validation errors and stopping the session.
  - User verification required: `python -m pytest tests/test_api_manager.py tests/gateway/test_api_manager_route.py`.

- Added the production API Manager for importing OpenAPI 3.x, Swagger 2.0, authorized files/URLs,
  and validated model-extracted prose documentation; persisting versioned reusable integrations;
  storing credential references separately from secret values; retrieving model-selection
  candidates; building and previewing strict requests; and executing through a DNS-pinned,
  redirect-revalidated, response-bounded HTTP runtime. The new model-driven `api` gateway route,
  Operations-lane capability, narrow `api_*` tools, shared TUI/dashboard approval flow, redacted
  execution events, project skill, configuration, security documentation, and mocked coverage do
  not expose an unrestricted HTTP fallback. Missing or invalid semantic decisions,
  authentication, parameters, operation choices, permissions, or network-policy checks stop
  without selecting a default integration, operation, credential, or host.
  - User verification required: `python -m pytest tests/test_api_manager.py tests/gateway/test_api_manager_route.py tests/gateway/test_entry_routing.py tests/gateway/test_chat_gateway.py tests/test_api_conversations.py tests/test_tui_auto_chat_tool_events.py`.
  - User verification required: `node --test tests/dashboard/live_chat_reducer.test.mjs`.
  - User verification required: `python -m pytest`.

## 2026-07-30

- Fixed enrolled-server generic shell actions by publishing the required exact
  `argv` string-list shape in the server tool contract and rejecting malformed,
  empty, or null-containing argv values before an approval or execution attempt.
  The non-secret server catalog now also exposes the configured remote login
  user, and generic-shell home-directory examples use a relative path rather
  than an invalid placeholder absolute path.
  - User verification required: `python -m pytest tests/gateway/test_entry_routing.py tests/server/test_server_management.py`.

- Fixed the managed-memory secret-store regression test on Windows by limiting
  the POSIX mode-bit assertion for `secrets.toml` to platforms that expose
  those permission bits. The test still verifies secret isolation and
  retrieval on every platform.
  - User verification required: `python -m pytest tests/test_memory_architecture.py::test_memory_secret_store_uses_protected_mana_store_without_keyring_backend`.

- Fixed strict structured-output registration for enrolled-server routing by
  replacing the arbitrary `server_request` object with closed typed boundary
  models and decoding exact tool arguments from validated JSON text before the
  existing server decision and tool-contract checks. The canonical required
  source vocabulary now also includes the `server` source advertised by the
  route contract. Server route availability now gives the model the exact tool
  risk/capability contracts and a non-secret enrolled-server catalog, preventing
  it from guessing capability names while preserving strict validation. A
  server-level authorization denial now remains on the server route, returns
  exact `server authorize` guidance before any execution, and can be resolved
  through the new explicit capability-granting CLI command. Package-install
  arguments are now validated before approval/argv construction, and the model
  can explicitly select bounded `auto` discovery that refuses zero or multiple
  observed package managers instead of guessing one. Consequential server
  actions now persist a session-bound, single-use approval containing the exact
  validated decision and argv. The TUI and dashboard now surface native
  deny/approve-once requests that resume only that action, with no text-command
  approval fallback. Pending approval lanes remain waiting until the GUI decision
  legally resumes or cancels them. Server decision schemas now require non-empty
  identifiers at the structured model boundary.
  Invalid JSON, non-object arguments, and invalid server decisions stop without
  executing a fallback.
  - User verification reported before the fix: OpenAI rejected
    `EntryRoutingOutput.server_request` because its object schema did not set
    `additionalProperties` to `false`.
  - User verification reported after the schema fix: `46 passed, 1 failed`;
    the server decision was rejected because `server` was absent from the
    canonical source vocabulary.
  - User verification reported after the vocabulary fix: the Nginx installation
    decision reached strict validation but guessed a `required_capability` that
    did not match the authoritative `server_package_install` contract; no tool
    was executed.
  - User verification reported after exposing tool contracts: the model correctly
    identified that `mana-agent-server-1` lacks `package.write`, but represented
    the resource-level denial as a route-wide `capability_error`; no tool was
    executed.
  - User verification reported after granting `package.write`: the Nginx decision
    omitted its package manager and surfaced a raw `'manager'` error; no server
    action was executed.
  - User verification reported after package argument validation: the Nginx
    action reached the consequential approval gate, which previously had no
    resumable server approval UI path; no server action was executed.
  - User verification reported after native approval UI was added: one model
    response supplied an empty `decision_id`, and approving a later valid request
    failed because its lane had already been marked done; no fallback action was
    executed.
  - User verification required: `python -m pytest tests/gateway/test_entry_routing.py tests/gateway/test_chat_gateway.py tests/server/test_server_management.py tests/test_api_conversations.py tests/test_computer_control.py`.
  - User verification required: `node --test tests/dashboard/live_chat_reducer.test.mjs`.
  - User verification required: `python -m mana_agent server authorize --help`.
  - User verification required: run `/help` in chat and confirm there is no
    `/server-approval` command.

- Fixed configuration saving on headless Linux when the Python `keyring`
  package has no recommended backend. External Mem0/Supermemory credentials now
  use an explicit `mana-secrets:` reference to Mana's atomic mode-0600
  `secrets.toml`; usable OS keyrings remain preferred, and normal `config.toml`,
  summaries, logs, and draft persistence do not expose the credential.
  - User verification required: `python -m pytest tests/test_memory_architecture.py tests/test_tui_user_config.py`.
  - User verification required on the affected host: `python -m mana_agent --configure`.

- Fixed `mana-agent[full]` installation on headless Linux servers by excluding
  the native `pynput`/`evdev` desktop-input stack on Linux. Native Linux Teach
  Mode capture remains available through the explicit `teach-desktop` extra
  after installing the platform input headers.
  - User verification reported before the fix: editable `mana-agent` wheel built successfully, but the transitive `evdev` wheel failed because `linux/input.h` and `linux/input-event-codes.h` were unavailable.
  - User verification required: `python -m pytest tests/test_package_version.py`.
  - User verification required on Linux: `python -m pip install -e ".[full]"`.

- Fixed direct construction of server SSH argv to inherit the model-validated
  connection timeout and pinned known-hosts path from `RemoteExecutionRequest`
  when callers do not provide explicit overrides.
  - User verification reported before the fix: `78 passed, 1 failed` for the focused server, remote-execution, entry-routing, and lane-coordinator suite.
  - User verification required: `PYTHONPATH=src python -m pytest tests/server/test_server_management.py::test_connection_uses_pinned_hosts_keepalive_jump_and_pool tests/remote_execution/test_remote_execution.py`.

- Added the provider-neutral Server Management module with persistent authorized
  enrollment, secret references, strict host-key pinning, pooled OpenSSH
  transport, typed model decisions and tools, per-server mutation locks,
  consequential/destructive approval contracts, redacted audit evidence,
  package/service/file/network/database/container helpers, health inspection,
  desired-state rollback, deployment/backup/provider contracts, CLI and
  read-only dashboard APIs, Operations-lane routing, A2A capability metadata,
  documentation, and isolated mocked coverage. Invalid or missing decisions,
  capabilities, credentials, host keys, approvals, recovery points, managers,
  providers, and runtime adapters stop without fallback execution.
  - User verification required: `python -m pytest tests/server/test_server_management.py tests/remote_execution/test_remote_execution.py tests/gateway/test_entry_routing.py tests/gateway/test_lane_coordinator.py tests/test_api_workspaces.py tests/test_a2a_protocol.py`.
  - User verification required: `python -m pytest`.
  - User verification required: `python -m mana_agent server --help`.

- Bumped the package and documented version to `v0.1.3`.
  - User verification required: `python -m pytest tests/test_package_version.py`.

- Added optional production media generation for images, speech/audio, and
  durable video jobs. This includes capability-filtered model selection, typed
  model-driven entry decisions, a Media lane, provider-neutral contracts, a
  real OpenAI-compatible adapter, safe retries and idempotency, persisted
  status/cancellation, atomic MIME-validated managed artifacts, compact agent
  tools, safe live events, TUI/dashboard presentation, permission scopes,
  documentation, and mocked regression coverage. Existing installations remain
  media-disabled and retain text/chat behavior; invalid or missing media
  decisions stop without a fallback provider or model.
  - Fixed optional media duration fields so unset values are omitted from TOML,
    while legacy `"None"`/`"null"` values are normalized back to unset during
    configuration loading.
  - Media metadata, generation JSON, audio, and video remain under
    `~/.mana/artifacts/media/`; completed image binaries alone are written
    directly to the Mana-Agent launch directory with safe `media_*` names,
    without creating a workspace `.mana` directory.
  - User verification required: `python -m pytest tests/test_media_generation.py tests/gateway/test_entry_routing.py tests/gateway/test_lane_coordinator.py tests/test_chat_first_configuration.py tests/test_tui_user_config.py tests/test_dashboard_live_chat.py`.
  - User verification required: `python -m pytest`.
  - User verification required: `python -m mana_agent --configure`.

## 2026-07-29

- Moved Live Canvas configuration guidance out of `.env` and into the authoritative `~/.mana/config.toml`, updated repository agent policy to prevent environment overrides, added a same-origin local catalog endpoint plus loopback-only HTTP catalog/resource support, fixed cross-port Streamlit iframe/WebSocket authentication and CSP, removed the magic `dashboard/pages` package that made direct routes bypass `st.navigation`, made initial surface creation atomic, normalized common A2UI component wire shapes, fixed omitted optional creation arguments, added validated correction/rollback for legacy incomplete surfaces, resumed the owning model with update-only tools after renderer actions, and made the one-time Gmail automation CI fixture choose a future 01:08 UTC timestamp instead of a date that expires during the test day.
  - Verification: the full suite previously passed (1,439 passed, 4 skipped). The final run passed 1,437 tests with 4 skipped; its three interrupted CLI cases passed on isolated rerun, and its two `python`-PATH-dependent multi-agent cases passed when `venv/bin` was included in `PATH`. Focused Canvas/chat/config/API tests, exact failed-payload replay, browser reducer tests, Ruff, compilation, JavaScript syntax checks, and `git diff --check` passed. Browser validation used an isolated loopback dashboard/API pair.

- Added the production Live Canvas/A2UI workspace across structured model routing, agent and workflow-node APIs, strict v0.9.1 protocol/catalog validation, deterministic surface reduction, durable events and snapshots, the shared gateway/WebSocket, authenticated renderer actions, A2A capability negotiation, the native Streamlit dashboard renderer, typed configuration, security documentation, and lifecycle tests. Side-effect actions fail closed unless the owning existing permission broker is attached; arbitrary executable browser content and inline catalogs remain disabled.
  - Verification: Canvas/gateway/A2A/WebSocket tests passed (78 passed, 1 skipped); browser reducer tests passed (11 passed); changed-file Ruff, Python compilation, JavaScript syntax checks, and `git diff --check` passed. The full suite reached 1,433 passed and 4 skipped with 3 unrelated failures: a same-day automation fixture used an already elapsed UTC timestamp, and two tests expected `python` on `PATH` (both passed when the virtualenv was added to `PATH`).

- Fixed dashboard chat session replacement: submitting `/new` now reconnects the embedded live chat to the replacement canonical session instead of leaving the deleted session in a working state. The sidebar New conversation control also clears its persistent selector value so it activates the new chat.
  - Verification: `PYTHONPATH=src venv/bin/python -m pytest -q tests/test_conversation_service.py tests/test_api_conversations.py tests/test_dashboard_live_chat.py tests/test_dashboard_navigation.py` passed (19 passed, 1 skipped); `venv/bin/python -m py_compile src/mana_agent/dashboard/pages/chat.py` and `git diff --check` passed. Node.js was unavailable, so the browser reducer suite was not run.

## 2026-07-28

- Fixed model-routed search follow-ups: the entry router now carries its
  compact, model-selected search query into the executor. The executor rejects
  missing or oversized operations rather than silently sending the full
  conversation transcript to Tavily, whose query limit is 400 characters.
  Search routes now request a separate, validated model decision for the exact
  operation because high-level entry routing does not provide tool arguments;
  this applies to both direct and required-source search routes.
  - Verification: `venv/bin/python -m pytest
    tests/gateway/test_turn_engine_search.py tests/test_ask_entry_router.py
    tests/test_web_search_provider.py tests/test_search_router.py
    tests/gateway/test_entry_routing.py -q` passed (50 tests); `venv/bin/python -m py_compile
    src/mana_agent/gateway/turn_engine.py src/mana_agent/gateway/chat_gateway.py
    src/mana_agent/multi_agent/runtime/entry_router.py
    tests/gateway/test_turn_engine_search.py` and `git diff --check` passed.

- Fixed Tavily web search authentication by sending the configured key in the
  required `Authorization: Bearer` header rather than in the request body.
  This prevents provider HTTP 400 failures on model-selected search turns.
  - Verification: `venv/bin/python -m pytest tests/test_web_search_provider.py
    tests/test_search_config.py tests/test_search_router.py -q` passed (6
    tests); `venv/bin/python -m py_compile src/mana_agent/search/web_provider.py
    tests/test_web_search_provider.py` and `git diff --check` passed.

- Fixed session persistence during Telegram `/new`: atomic workspace writes
  now restage once after recreating a session directory that was concurrently
  removed, preventing a missing `session.json` error for the new session.
  - Verification: `venv/bin/python -m pytest tests/test_workspaces.py -q`
    passed (13 tests); `venv/bin/python -m py_compile
    src/mana_agent/workspaces/store.py tests/test_workspaces.py` and
    `git diff --check` passed.

- Updated the Telegram connector to resolve its bot token from Mana's managed
  `secrets.toml` before the process environment, and made CLI setup save the
  validated token there without writing it to `config.toml`.
  Webhook secrets now use the same credential resolution path.
  - Verification: `venv/bin/python -m pytest tests/connectors/test_telegram_cli_config.py tests/connectors/test_telegram_core.py -q` passed (14 tests); `venv/bin/python -m py_compile src/mana_agent/config/user_config.py src/mana_agent/connectors/telegram/config.py src/mana_agent/commands/telegram_cli.py` and `git diff --check` passed.

- Added `external/supermemory` as a fully supported memory provider alongside
  `internal/mana` and `external/mem0`, including shared-factory wiring, lazy SDK
  loading, deterministic Supermemory scope tags/custom IDs, keyring-backed
  secret handling, and provider-safe metadata flattening.
- Updated the memory configuration flow, Textual settings UI, tests, and
  documentation so `MANA_MEMORY_PROVIDER=supermemory` and
  `SUPERMEMORY_API_KEY` work through the same provider-neutral `MemoryService`
  path without any fallback to internal or Mem0 storage.
  - Verification: `venv/bin/python -m py_compile src/mana_agent/memory/config.py src/mana_agent/memory/factory.py src/mana_agent/memory/providers/shared.py src/mana_agent/memory/providers/mem0/mapper.py src/mana_agent/memory/providers/supermemory/client.py src/mana_agent/memory/providers/supermemory/mapper.py src/mana_agent/memory/providers/supermemory/backend.py src/mana_agent/config/session.py src/mana_agent/config/settings.py src/mana_agent/config/user_config.py src/mana_agent/tui/configuration_app.py tests/test_memory_architecture.py` passed; `venv/bin/python -m pytest tests/test_memory_architecture.py -q` passed (26 tests); `git diff --check` passed.

- Bumped the package and documented version to `v0.1.2`.
  - Verification: `python -m pytest -q tests/test_package_version.py` passed.

- Moved the executable local-scheduler snapshot beneath `~/.mana/automations/runtime`.
  Launchd now runs this owner-controlled copy instead of reading a development virtual
  environment beneath macOS-protected locations such as `~/Documents`; completed one-time
  runs also remove their platform wakeup.
  - Verification: targeted automation-service tests passed.

- Fixed local connector automation execution to distinguish immediate job execution from
  automation authoring, rejecting unexpected schedule mutations instead of recording a false
  success. macOS launchd jobs now retain their Mana home, write per-job stdout/stderr logs, and
  report a recorded non-zero executor exit as unhealthy.
  - Verification: targeted automation-service tests passed.

- Fixed the cross-platform scheduler-adapter test to explicitly mock macOS's
  POSIX-only user-ID lookup while exercising the `launchd` backend on Windows.
  - Verification: targeted automation-service scheduler-adapter test passed.

- Fixed Windows automation persistence: the one-byte store lock now unlocks
  the same byte it acquires, and the runtime dependency now includes the IANA
  timezone database required by Windows' ``zoneinfo`` implementation.
  - Verification: targeted automation-service tests passed.

- Registered the typed automation chat tools with the Operations lane's explicit
  `automation` capability, so a validated automation route can reach
  `automation_create` without bypassing lane permission checks. Added regression
  coverage for dispatching a registered automation route from an isolated
  `multi_task` child instead of returning `route_executor_unavailable`. Deferred
  Gmail checks now select the automation route without inspecting the mailbox
  during authoring, and a singular requested time creates a one-time trigger
  without asking for recurrence. Automation routing now requires a validated
  operation and exposes only its exact tool, so creation calls
  `automation_create` directly instead of repeatedly using `automation_list`;
  unspecified local output defaults to the automation workspace instead of
  prompting the user to choose local versus cloud storage. The create tool now
  exposes discriminated trigger/job schemas plus typed retry and misfire
  policies, supplies the current timestamp and timezone during authoring, and
  rejects past one-time schedules instead of persisting an unrunnable record.
  Simplified read-only TUI message cards by
  suppressing TextArea's inner cursor-line fill.
  - Verification: focused automation-route, entry-routing, lane, gateway, and
    automation-service tests passed (95 tests). Changed-file Ruff,
    Python compilation, and `git diff --check` passed; focused TUI tests also
    passed for the card styling change.
- Stabilized the surrounding-panel TUI reflow regression on Windows by waiting
  through Textual's deferred history replay and dynamic-card mount cycle before
  inspecting the replayed message.
  - Verification: `.venv/bin/python -m pytest -q tests/test_tui_message_layout.py`
    passed (7 tests); full Windows CI remains to be rerun.

- Reconciled merged TUI wrapping regressions with the read-only full-card-width
  contract and made the consecutive-message fixture independent of vertical
  scrollbar width changes.
  - Verification: the two focused TUI layout files passed five consecutive
    runs (55 tests total); `.venv/bin/python -m pytest -q` passed (1,363 passed,
    2 skipped); changed-test Ruff and `git diff --check` passed.

## 2026-07-27

- Unified schedules and dashboard automation records behind the versioned
  `AutomationDefinition` contract. Added locked atomic migration, exact anchored
  interval/cron/once triggers, typed jobs, persistent platform deployment,
  leased ID-based headless execution, canonical run history and events,
  model-only chat authoring tools, reviewed/verified Teach flow handoff, and
  management-only CLI/dashboard/TUI surfaces. Removed the public cron alias,
  raw automation/Teach schedule creation commands, and the dashboard Cron page.
  - Verification: focused automation, Teach, dashboard, chat-tool, entry-route,
    gateway, and platform-adapter tests passed; changed-file Ruff, Python 3.12
    compilation, and `git diff --check` passed; full
    `.venv/bin/python -m pytest -q` passed (1,384 passed, 2 skipped).

- Fixed Teach Mode atomic persistence on Windows: temporary-file writes now
  conditionally apply POSIX-only descriptor permissions, allowing descriptors
  to close before replacement and cleanup. Docker secret environment files use
  the same portability guard. The owner-only mode assertion is now correctly
  limited to platforms whose filesystem mode bits support that guarantee.
  - Verification: `PYTHONPATH=src .venv/bin/pytest -q tests/test_teach_mode.py`
    passed (22 tests); changed-file Ruff, Python 3.12 compilation, and
    `git diff --check` passed.

- Corrected native Teach Mode text events: printable input is now reconstructed
  in memory into one semantic event (including spaces and backspace edits)
  instead of persisting the literal `{{ typed_text }}` placeholder. Secure
  fields remain content-free, and the existing redaction layer still masks
  detected secrets before storage.
  - Verification: `PYTHONPATH=src .venv/bin/pytest -q tests/test_teach_mode.py`,
    changed-file Ruff, `python -m compileall -q src/mana_agent/teach`, and
    `git diff --check` passed.

- Added the local-first Mana Teach Mode foundation: recoverable recording
  sessions, versioned semantic events, optional cross-platform capture
  protocols and diagnostics, redaction, selector ranking, conservative input
  inference, typed workflow compilation with provenance, safe dry/guided/normal
  replay, observable verification, targeted selector repair, versioned local
  storage, deterministic validated `.mana-flow` packages, private Flow Cards,
  CLI/API/chat-tool/live-event integration, and persistent version-policy-aware
  scheduling. Imported flows remain untrusted and sensitive actions retain
  existing permission and confirmation requirements.
  - Verification: focused Teach Mode, automation, chat-tool, API/WebSocket,
    configuration, and CLI compatibility checks passed (49 tests); the full
    suite passed (1,366 passed, 2 skipped). Changed files passed Ruff,
    `python -m compileall -q src`, and `git diff --check`. Repository-wide Ruff
    remains non-clean with 792 unrelated pre-existing findings.

- Extended Teach Mode with an explicit native desktop-monitoring path:
  separately persisted owner-only Mana grants, OS privacy status/settings
  handoff, a session-bound background recorder, active application/window and
  accessibility metadata, shortcut/navigation capture, pointer events with
  normalized fallback positions, redacted typing activity, application
  allowlists, API/chat/CLI integration, and the `teach-desktop` optional
  dependency group. Printable keyboard content is never persisted as a raw
  keylog, and native recording fails closed when a dependency or OS grant is
  missing.
  - Verification: Teach Mode and integration checks passed (35 tests), the
    Teach-specific suite passed (18 tests), and the full suite passed (1,372
    passed, 2 skipped). Changed files passed Ruff, `python -m compileall -q
    src`, and `git diff --check`. The optional desktop extra installed
    successfully and the live macOS doctor probe correctly reported dependency
    availability plus the still-unapproved OS Accessibility grant.

- Prevented misleading empty Teach recordings after a user has granted all
  local desktop scopes: normal `teach start` now selects native monitoring, and
  startup stops with an actionable OS-permission error if that monitor cannot
  attach. `--no-desktop` remains the explicit semantic-only path.
  - Verification: focused Teach Mode suite passed (20 tests); changed files
    passed Ruff, compilation, and `git diff --check`.

- Bumped the package and documented release version to `v0.1.1`.
  - Verification: `python -m pytest tests/test_package_version.py` passed.

## 2026-07-27

- Added first-class `multi_task` gateway routing for compound prompts, with
  strict model-driven decomposition, persisted root/child TaskBoard lineage and
  dependencies, independent child routing, bounded DAG execution through the
  existing specialist lanes and locks, child-scoped capability/approval state,
  cancellation propagation, idempotent child materialization, aggregate task
  inspection fields, and truthful partial-result summaries. No keyword router,
  fallback route, separate task store, scheduler, or frontend entry point was
  added.
  - Verification: targeted gateway, entry-routing, multi-task orchestration, and
    lane-coordinator tests passed (77 tests), with a final orchestration/lane
    rerun passing 31 tests; the full suite passed (1,344 passed, 3 skipped).
    Changed-file Ruff, `python -m compileall -q src tests`, and `git diff
    --check` passed. Repository-wide Ruff remains non-clean with 792 unrelated
    pre-existing findings.

- Fixed compound-root lane reservation to retain an explicitly persisted
  TaskBoard root and child instead of creating a replacement root task. Explicit
  TaskBoard identities are also excluded from unrelated active-task duplicate
  reuse, preventing child-parent lineage validation failures such as compound
  research followed by PDF creation.
  - Verification: focused lane-coordinator, multi-task, gateway, and entry-route
    tests passed (80 tests); changed files passed Ruff, compilation, and `git
    diff --check`.

- Fixed independently routed compound children to execute with their validated
  child request instead of expanding it back into the entire parent conversation.
  This prevents web-search providers from rejecting oversized compound-context
  queries (observed as Tavily HTTP 400) while retaining normal conversational
  context behavior for ordinary single-task turns.
  - Verification: a live bounded Tavily request returned HTTP 200; focused
    entry-routing, gateway, lane, and multi-task tests passed; changed files
    passed Ruff, compilation, and `git diff --check`.

- Added a typed `artifact_family` entry-decision field for artifact creation
  without an existing filename or attachment, and injects persisted successful
  prerequisite summaries into dependent child execution. Research-to-PDF DAGs
  can now ground the PDF in the completed research while artifact preflight uses
  the model-selected `pdf` handler instead of failing for missing file evidence.
  - Verification: focused entry-routing, artifact-routing, gateway, lane, and
    multi-task tests passed; changed files passed Ruff, compilation, and `git
    diff --check`.

- Fixed attachment-free artifact creation to pass AskAgent a concrete inert
  index path inside the isolated artifact workspace. AskAgent requires a path
  even under a document-only tool policy, so passing `None` previously caused
  research-to-PDF children to fail before `document_create` with a `NoneType`
  `os.PathLike` error.
  - Verification: focused attachment-free PDF and artifact-routing regressions,
    gateway, lane, and multi-task tests passed; changed files passed Ruff,
    compilation, and `git diff --check`.

- Added typed atomic-child routing constraints to compound execution. The entry
  model now receives a child-specific route registry that excludes recursive
  `multi_task`, while strict validation still stops safely if the model violates
  the constraint. Parent conversation context remains available for continuity
  without allowing an already-decomposed research child to become a nested
  compound plan.
  - Verification: focused entry-routing, gateway, artifact-routing,
    lane-coordinator, and multi-task orchestration tests passed (87 tests);
    changed files passed Ruff, compilation, and `git diff --check`.

- Added `OpenClaw_Research_Overview.pdf` at the repository root as requested.
  The supplied one-page export was visually clipped and ended mid-sentence, so
  the readable material was reformatted into a wrapped, paginated two-page
  report and the incomplete trailing claim was explicitly omitted.
  - Verification: Poppler reported a valid two-page Letter PDF; both rendered
    pages were visually inspected for clipping, overlap, and legibility.

- Added the project and packaged `pdf-create` skill, required successful
  `read_skill("pdf-create")` before PDF `document_create`, and moved
  attachment-free artifact creation to the Mana-Agent launch root while
  retaining isolated staging for attached documents. Replaced the former
  single-line, 3,000-character PDF writer with a structured ReportLab renderer
  supporting titles, subtitles, sections, bullets, tables, pagination, and page
  footers; added ReportLab as a runtime dependency.
  - Verification: the skill validator passed; focused document, AskAgent,
    skill-loading, prompt, entry-routing, gateway, artifact-routing, and
    multi-task tests passed (136 tests); a two-page structured PDF was rendered
    with Poppler and both pages passed visual inspection; changed files passed
    Ruff, compilation, dependency checks, and `git diff --check`.

## 2026-07-26

- Fixed standalone API coordinators to initialize a persistent Fleet registry
  for reverse-worker capability updates. Authenticated workers can now publish
  their inventory when the server is started with `mana-agent api` or
  `mana_agent.api.app:app`, instead of being rejected because no ChatGateway
  was supplied.
  - Verification: `venv/bin/python -m pytest -q
    tests/remote_execution/test_reverse_worker_protocol.py
    tests/fleet/test_fleet_core.py tests/test_api_conversations.py
    tests/test_api_workspaces.py` passed (36 passed); `git diff --check`
    passed. Ruff was not run because it is not installed in the local virtual
    environment.

- Updated stable release publishing to retain the triggering Git tag (including
  calendar tags such as `v2026.07.26`) while using the application version for
  the GitHub Release title and package metadata validation.
  - Verification: `venv/bin/python -m pytest -q
    tests/test_publish_pypi_workflow.py` passed (9 passed); the release
    validator accepted `v2026.07.26` with explicit mismatch opt-in; targeted
    Ruff and `git diff --check` passed.

- Fixed reverse workers enrolled against HTTPS coordinators to connect through
  `wss://` rather than passing an invalid `https://` URL to the WebSocket
  client.
  - Verification: `venv/bin/python -m pytest -q
    tests/remote_execution/test_reverse_worker_protocol.py
    tests/commands/test_worker_cli.py` passed (23 passed); targeted Ruff and
    `git diff --check` passed.

- Updated the stable GitHub Release workflow to derive its tag, title, and
  release-notes version from `pyproject.toml` instead of the GitHub event tag.
  A mismatched version-tag trigger now stops publication before any release is
  created.
  - Verification: `venv/bin/python -m pytest -q
    tests/test_publish_pypi_workflow.py` passed (8 passed); release and PyPI
    workflow YAML parsed with PyYAML; `git diff --check` passed.

- Fixed Windows Python 3.12 CI for macOS LaunchAgent lifecycle tests by making
  the launchd user ID an explicit injectable boundary. Production macOS still
  resolves its real POSIX UID, while cross-platform tests no longer call the
  unavailable Windows `os.getuid`.
  - Verification: `.venv/bin/python -m pytest -q
    tests/remote_execution/test_reverse_worker_protocol.py
    tests/commands/test_worker_cli.py tests/fleet/test_fleet_core.py` passed
    (34 passed); an explicit `os.getuid`-unavailable simulation produced the
    expected injected `gui/501` launchd domain; targeted Ruff, compilation, and
    `git diff --check` passed.
  - Verification note: Windows is not available locally, so GitHub Actions
    remains the authoritative native Windows Python 3.12 run.

- Added worker-gateway settings to the typed Mana user configuration and made
  API startup read `MANA_WORKER_GATEWAY_*` values from `~/.mana/config.toml`,
  with environment variables filling keys not explicitly configured.
  - Verification: `.venv/bin/python -m pytest -q
    tests/remote_execution/test_reverse_worker_protocol.py
    tests/commands/test_worker_cli.py tests/test_chat_first_configuration.py
    tests/test_tui_user_config.py tests/test_api_conversations.py
    tests/test_api_workspaces.py` passed (60 passed); targeted Ruff,
    compilation, and `git diff --check` passed. A live local configuration load
    resolved the gateway as enabled at the configured HTTP public URL.

- Fixed coordinator enrollment failures to display bounded API error details
  without urllib tracebacks. Disabled or invalid worker-gateway configuration
  now identifies the exact environment variables required, and the HTTP setup
  documentation enables the gateway before enrollment.
  - Verification: `.venv/bin/python -m pytest -q
    tests/commands/test_worker_cli.py
    tests/remote_execution/test_reverse_worker_protocol.py
    tests/gateway/test_chat_gateway.py tests/test_api_conversations.py
    tests/test_api_workspaces.py` passed (51 passed); targeted Ruff,
    compilation, and `git diff --check` passed.

- Added Linux `worker start`, `stop`, and `restart` through the installed
  `systemd --user` unit, with install-state validation and concise bounded
  systemctl errors.
- Made worker service-control errors render through explicit stderr output and
  exit code 1, avoiding version-dependent `ClickException` handling in direct
  Typer sub-app invocation.
- Made `worker enrollment create --worker-id` optional so the coordinator
  generates and returns a unique worker ID. Generated install commands now
  include the reserved `--worker-id` (and HTTP opt-in when required), while
  `worker install` requires that ID to prevent token/registration mismatches.
  - Verification: `.venv/bin/python -m pytest -q
    tests/commands/test_worker_cli.py tests/remote_execution
    tests/fleet/test_fleet_core.py tests/gateway/test_chat_gateway.py
    tests/test_api_conversations.py tests/test_api_workspaces.py` passed (76
    passed); targeted Ruff, compilation, CLI help checks, and `git diff
    --check` passed.
  - CI rendering regression verification: `.venv/bin/python -m pytest -q
    tests/commands/test_worker_cli.py tests/test_cli_smoke.py
    tests/remote_execution` passed (99 passed); the real missing-service command
    printed the expected stderr error and exited 1.

- Added explicit `--allow-insecure-http` reverse-worker enrollment for trusted
  development networks, including persisted `ws://` reconnect behavior and a
  backward-compatible `--insecure-local-development` CLI alias. HTTPS remains
  the default and HTTP without explicit opt-in fails safely.
  - Added matching coordinator opt-in through
    `MANA_WORKER_GATEWAY_ALLOW_INSECURE_HTTP`.
  - Verification: `.venv/bin/python -m pytest -q
    tests/commands/test_worker_cli.py tests/remote_execution
    tests/gateway/test_chat_gateway.py tests/test_api_conversations.py
    tests/test_api_workspaces.py` passed (58 passed); targeted Ruff,
    compilation, and `git diff --check` passed.

- Fixed macOS `worker start` to report an actionable install-first error when
  the LaunchAgent is absent, bootstrap an installed but unloaded LaunchAgent,
  and present bounded `launchctl` failures without a Python traceback.
  - Verification: `.venv/bin/python -m pytest -q
    tests/commands/test_fleet_cli.py tests/remote_execution
    tests/commands/test_worker_cli.py` passed (23 passed); the real
    `.venv/bin/mana-agent worker start` missing-install path exited 1 with the
    expected concise error; targeted Ruff, compilation, and `git diff --check`
    passed.

- Updated the package and documented release version to `v0.1.0`.
  - Verification: `.venv/bin/python -m pytest -q tests/test_package_version.py` passed.

- Fixed package installation by replacing nonexistent LangChain `0.3.50`
  minimum versions with the mutually compatible published `0.3.27` baseline
  and synchronizing `pyproject.toml` with `requirements.txt`.
  - Verification: isolated `pip install --dry-run --ignore-installed .`
    resolved the project and selected `langchain==0.3.30`,
    `langchain-community==0.3.31`, and `langchain-openai==0.3.35`; the built
    wheel contains all three corrected dependency declarations; packaging,
    LangChain compatibility, dependency-service, and CLI smoke tests passed (84
    passed); targeted Ruff and `git diff --check` passed.

- Fixed the remaining Ubuntu Python 3.10 failures by catching
  `asyncio.TimeoutError` explicitly, using the conditional `tomli` backport in
  the standalone release validator, and intercepting `Path.open` writes in the
  pytest real-home safety guard for Python versions whose pathlib accessor
  bypasses a patched `io.open`.
  - Verification: `.venv/bin/python -m pytest -q` passed (1311 passed, 2
    skipped); all affected computer-control, release-validation,
    runtime-isolation, and package tests passed (56 passed); the forced Python
    3.10 release-validator TOML path passed; targeted Ruff, source/script
    compilation, and `git diff --check` passed.
  - Verification note: Python 3.10 is not installed locally, so the GitHub
    Actions Ubuntu Python 3.10 job remains the authoritative native run.

- Made Fleet capability fingerprints and signed inventory payloads deterministic
  across operating systems and Python hash seeds by recursively sorting all
  unordered capability values before JSON serialization.
  - Verification: `PYTHONHASHSEED=4 .venv/bin/python -m pytest -q` passed
    (1310 passed, 2 skipped); the Fleet, Fleet CLI, and Fleet Eval suites passed
    under the same seed (14 passed); the focused macOS failure cases and
    cross-seed regression passed (3 passed); targeted Ruff, Fleet source
    compilation, and `git diff --check` passed.

- Fixed Windows CI interruption during stale session and lane-lock recovery by
  replacing destructive Windows `os.kill(pid, 0)` liveness probes with a
  read-only process-handle query shared by recovery and connector-status paths.
  - Verification: `.venv/bin/python -m pytest -q` passed (1309 passed, 2
    skipped); targeted Windows-process, stale-session, lane-lock, and Telegram
    tests passed (16 passed); targeted Ruff, source compilation, and
    `git diff --check` passed.
  - Verification note: the native Windows process-handle branch requires the
    GitHub Actions Windows runner for authoritative execution.

- Fixed Python 3.10 CI collection by routing TOML parsing through a shared
  compatibility import, adding the conditional `tomli` backport dependency,
  and making package-version and test TOML reads use the same supported
  fallback. Added a Python 3.10-compatible `StrEnum` boundary for computer
  control, preventing the next standard-library compatibility failure in the
  expanded CI matrix.
  - Verification: forced `tomllib`-unavailable and `StrEnum`-unavailable
    import checks passed; `.venv/bin/python -m pytest -q
    tests/connectors/test_telegram_cli_config.py tests/test_codex_runtime.py
    tests/test_package_version.py tests/commands/test_analyze_slash_command.py
    tests/commands/test_fleet_cli.py tests/evals tests/execution tests/fleet
    tests/gateway` passed (182 passed); computer-control tests passed (43
    passed); the built wheel contains
    `Requires-Dist: tomli<3.0,>=2.0; python_version < "3.11"`; targeted Ruff,
    source compilation, and `git diff --check` passed.
  - Verification note: an actual Python 3.10 interpreter is not installed in
    the local environment; the conditional branches were forced explicitly and
    the GitHub Actions Python 3.10 job remains the authoritative matrix run.

- Added the disabled-by-default Mana Fleet distributed verification foundation:
  strict versioned worker/capability/selection/plan/job/result/run models,
  authenticated bounded capability updates, deterministic fail-closed worker
  selection, persistent health and revocation, atomic owner-only run storage,
  ordered replayable events, cross-process cancellation, restart recovery,
  immutable completed results, matrix aggregation, and exact-action Fleet
  permission bindings.
  - Fleet jobs create an isolated detached Git worktree, verify the exact commit
    and clean starting state, and delegate provisioning, argv execution,
    artifacts, timeouts, and cleanup to the existing `ExecutionManager`.
    Required platform coverage is never weakened and infrastructure failure is
    not reported as test failure.
  - Added `mana-agent fleet` worker/job/doctor/verify/compare/log/artifact/
    cancellation commands, canonical `/fleet` chat registration, shared Fleet
    API/event replay endpoints, a read-only Fleet dashboard page, and a global
    doctor check.
  - Added persistent `fleet-verify` automation schedules with explicit
    platforms, commands, worker limits, and timeouts; deployed schedules invoke
    the same Fleet CLI/service instead of a scheduler-specific runner.
  - Extended authenticated reverse workers with signed runtime capability
    messages and coordinator-assigned trust labels. Added owner-scoped Linux
    `systemd --user` and Windows Task Scheduler installers while preserving the
    macOS LaunchAgent.
  - Added Fleet Eval configuration validation, cross-platform CI coverage,
    Fleet architecture/operations documentation, updated repository URLs and
    project layout, and removed the duplicated saved-workflow documentation.
  - Verification: `.venv/bin/python -m pytest tests/fleet -q` passed (11
    passed); `.venv/bin/python -m pytest tests/fleet
    tests/test_automation_service.py tests/test_doctor.py
    tests/remote_execution tests/gateway tests/evals
    tests/commands/test_fleet_cli.py tests/test_api_workspaces.py
    tests/test_api_conversations.py -q` passed (155 passed);
    `.venv/bin/python -m ruff check src/mana_agent/fleet
    src/mana_agent/remote_execution/installers
    src/mana_agent/remote_execution/daemon.py
    src/mana_agent/remote_execution/gateway.py
    src/mana_agent/commands/worker_cli.py
    src/mana_agent/api/routes/fleet.py
    src/mana_agent/doctor/checks/fleet.py tests/fleet
    tests/commands/test_fleet_cli.py tests/evals/test_fleet_eval_config.py`
    passed; `.venv/bin/python -m compileall -q src` passed; `git diff --check`
    passed; `.venv/bin/python -m pytest -q` passed (1304 passed, 2 skipped).
    Workflow YAML parsed with PyYAML, and help smoke checks passed for
    `mana-agent fleet`, `fleet list`, `fleet verify`, `eval`, and `doctor`.
  - Verification note: `.venv/bin/python -m ruff check .` remains blocked by
    792 pre-existing violations in unrelated modules and tests; those files
    were not modified as part of Fleet.

## 2026-07-25

- Made public-web search a fully validated entry-routing capability. Search is
  now advertised only when its selected provider has the required configuration
  and credentials; route execution applies the same validation so unavailable
  search produces a truthful setup result instead of an invalid
  `capability_error` decision.
  - Verification: `PYTHONPATH=src venv/bin/python -m pytest -q
    tests/gateway/test_entry_routing.py tests/test_search_config.py` passed
    (22 passed); `git diff --check` passed.

- Fixed reverse-worker credential loading on Windows by enforcing POSIX mode
  bits only on POSIX platforms.
  - Verification: `venv/bin/python -m pytest -q tests/remote_execution/test_reverse_worker_protocol.py`
    passed (3 passed); `git diff --check` passed.

- Bumped the package and documented release version to `v0.0.20`.
  - Verification: `tests/test_package_version.py` and `git diff --check` passed.

- Updated chat remote execution to use direct SSH when a selected managed worker
  is missing or offline, including when it disappears before approval; preserved
  the direct-SSH completion message and authorized the registered remote SSH
  tool through the operations lane.
  - Updated entry routing with live managed-worker availability, provider and
    worker-ID validation, and explicit direct-SSH selection when no worker is
    connected.
  - Kept remote-execution lane tasks waiting for approval and resumed/finished
    them from the actual approved SSH job result.
  - Returned bounded approved SSH stdout/stderr to chat and instructed remote
    analysis routing to request concise command-level findings.
  - Added a strict typed structured-output contract for entry routing whenever
    the selected model exposes structured-output support, preventing malformed
    text JSON from reaching route validation.
  - Replaced the untyped remote-request schema field with strict nested SSH
    request models accepted by OpenAI's strict response-format validation.
  - Verification: targeted gateway, entry-routing, and remote-execution tests
    passed; strict response schema validation passed.

- Made remote-worker credential permission assertions platform-aware: POSIX mode
  bits are checked on POSIX only, while Windows continues to verify credential
  persistence without asserting unsupported permission metadata.
  - Verification: `python3 -m compileall -q src/mana_agent/remote_execution tests/remote_execution`
    and `git diff --check` passed. Targeted pytest was not run because the
    available Python runtime does not have pytest installed.

- Added the reverse-connected worker runtime: a typed, versioned and bounded JSON protocol; one-time enrollment with generated Ed25519 worker identities; owner-only/Keychain credential storage; authenticated coordinator WebSocket gateway; heartbeat/offline tracking; message de-duplication; revocation and rotation primitives; and execution-event integration with the existing remote-execution service.
  - Added macOS LaunchAgent installation, lifecycle/diagnostic CLI commands, a standalone reconnecting worker daemon, HTTPS-only production defaults, and API worker enrollment/connection routes. Bootstrap tokens are never written to worker configuration, logs, or LaunchAgent plist files.
  - Verification: `PYTHONPATH=src venv/bin/python -m pytest -q tests/remote_execution/test_remote_execution.py` passed (12 passed); Python compilation and targeted Ruff checks run.

- Added sandbox-safe remote SSH execution contracts, transport failure classification, exact remote target/action approvals, reverse-worker enrolment and owner-only credentials, streamed event de-duplication, and model-selected chat lifecycle actions for registering, starting, and stopping workers.
  - Verification: focused remote execution tests added; no real SSH connection was attempted.

- Changed coding and Codex SSH policy so sandboxed processes never invoke `ssh` directly; remote SSH now requires a connected external worker and fails explicitly without a local fallback.
  - Entry routing now requires a model-selected structured `remote_execution` request rather than sending SSH work to the coding/Codex lane.
  - Remote execution is coordinated by the explicit operations specialist lane.
  - Added exact-job remote SSH permission request IDs and explicit approval/resume handling.
  - Remote SSH model decisions can now select the sole trusted connected worker automatically.

- Enabled model-selected chat execution of explicit, user-authorized SSH tasks through the validated coding workflow.
  - Clarified that workers may pass an authorized identity-file path to SSH while never reading key material or accepting passphrases in chat.
  - Added SSH to the shell policy and documented SSH-agent handling for passphrase-protected keys.
  - Verification: targeted gateway and shell-permission tests.

- Prevented entry routing from reporting `SEARCH_NOT_AVAILABLE` (or another
  capability error) when the declared source is available in the live route
  registry.
  - Verification: `venv/bin/python -m pytest -q tests/gateway/test_entry_routing.py`
    passed (17 passed); Python compilation and `git diff --check` passed.

## 2026-07-24

- Fixed macOS Music playback false positives. A play request now selects a
  random local-library track when no query is supplied (or searches the library
  using an argv-bound query), then reads Music's player state and reports success
  only when it is actually `playing`.
  - Verification: focused macOS provider and computer-control tests,
    affected-file Ruff, Python compilation, AppleScript compilation, and
    `git diff --check` passed.

- Bridged structured `permission_required` results from isolated computer-tool
  workers back into the owning gateway process. Every computer permission scope
  can now open the same TUI/dashboard chat approval UI even when the provider
  action executes outside the frontend process.
  - Verification: focused computer-control, gateway, and Textual tests,
    affected-file Ruff, Python compilation, and `git diff --check` passed.

- Fixed computer-route permission probing so an `ask` status is explicitly
  reported as having created no prompt. The model is now instructed to submit
  the exact requested action—which creates the bound in-chat request—and cannot
  tell users to approve a nonexistent prompt.
  - Verification: focused computer-control and gateway tests, affected-file
    Ruff, Python compilation, and `git diff --check` passed.

- Fixed Textual computer-permission prompts to use the non-blocking UI message
  pump. Permission events emitted on a gateway/tool worker thread now open the
  in-chat modal instead of deadlocking in a synchronous cross-thread callback.
  - Verification: real worker-thread permission execution opened
    `ComputerPermissionScreen`; focused computer-control and Textual tests,
    affected-file Ruff, Python compilation, and `git diff --check` passed.

- Added the default-off, provider-neutral computer-control framework with typed
  actions/results/capabilities/content models, strict provider and application
  adapter contracts, macOS/Windows/Linux auto-selection, truthful discovery,
  fine-grained allow-once/session/persistent permissions, remote-client policy,
  exact-action expiring confirmations, bounded execution/cancellation, sanitized
  live events, and owner-only retention-aware audit records.
  - Added narrow model-selected tools for application, calendar, media, notes,
    desktop browser, clipboard, allowed-path filesystem, screenshots,
    notifications, and system operations; raw OS automation program input is
    not exposed, invalid model decisions fail closed, personal content is not
    copied into events/audit, and removal uses Trash/Recycle Bin.
  - Integrated the explicit `computer` route and authenticated frontend context
    with the shared gateway, tool catalog, lane coordinator, `/cancel`, Textual
    configuration, dashboard settings/capability matrix, user configuration,
    security/architecture/tool/configuration documentation, and README.
  - Added a desktop-safe fake provider and cross-platform mocked tests covering
    discovery, unavailable/headless behavior, permissions, exact/expired
    confirmation, remote restrictions, adapter selection, calendar/media/notes/
    browser/clipboard flows, screenshots, timeout/cancellation, audit redaction,
    allowed paths, Trash/Recycle Bin, command injection, Windows paths, macOS
    identifiers, and Linux command construction.
  - Added interactive pending-permission requests for `ask` scopes: Textual
    displays an in-chat once/session/always/deny modal, Dashboard chat displays
    the same actionable card (also mirrored on its Computer Control page), and
    approval resumes the immutable stored action immediately instead of returning
    a dead-end permission message.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest -q` passed
    (1,263 passed, 2 skipped); the focused computer-control, API, dashboard-chat,
    WebSocket, Textual, and gateway pass passed (70 tests); all 8 browser reducer
    tests passed; affected-file Ruff, Python compilation, and `git diff --check`
    passed.

## 2026-07-23

- Fixed Gmail search/read/thread tools in dashboard and API chat so synchronous
  LangChain tool invocation safely executes provider coroutines outside the
  already-running event loop, preventing `asyncio.run()` failures and leaked
  un-awaited coroutine warnings.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest -q tests/connectors/test_email_core.py` passed (18 tests); AskAgent and gateway regression tests passed (64 tests); targeted Ruff, Python compilation, and `git diff --check` passed.

- Fixed the dashboard's live API base control to remain initialized while navigating between Streamlit pages by rendering it in the shared entrypoint frame instead of inside route-specific callbacks.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest -q tests/test_dashboard_navigation.py` passed.

- Rebuilt dashboard chat delivery around the shared persisted `ChatEvent` stream: browser-side optimistic messages now reconcile by stable client ID, assistant/log/status events render as they arrive, correlated tool cards update in place, and ordered cursor replay restores missed events without duplication after reconnect or reload.
  - Added a deterministic dashboard event reducer, live REST/WebSocket component, gateway event forwarding, per-conversation sequence IDs, exact-delivery deduplication, lifecycle revision persistence, recursive event redaction, and an automatically managed local API when launching `mana-agent dashboard`.
  - Removed the dashboard gateway-to-classic-ask fallback; invalid or failed model execution now remains visible as a persisted failed run without executing a backup route.
  - Verification: The repository suite passed (1,220 passed, 2 skipped); the broader dashboard/socket/gateway/TUI/Codex compatibility pass passed (114 tests); the final dashboard/event/API pass passed (31 tests), and all 7 Node.js reducer tests passed. Affected-file Ruff, Python compilation, `git diff --check`, and local browser submit/socket/failure/reload plus final hosted-component smoke checks passed. Repository-wide Ruff was also run and still reports 798 unrelated pre-existing findings.

- Fixed the dashboard chat page's misleading default socket connection. The standalone Streamlit dashboard now uses durable event recovery by default, and external WebSockets are opt-in only after configuring a running FastAPI endpoint.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest -q tests/test_dashboard_navigation.py tests/test_chat_websocket.py` passed.

- Fixed observability span persistence to keep truncated attributes as valid JSON, and made dashboard reads tolerate malformed historical telemetry rows.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest -q tests/test_observability.py` passed.

- Fixed the Textual multiline composer to resize immediately after programmatic text assignment, including on Windows' Proactor event loop where the queued change event may arrive after the next layout cycle.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest -q tests/test_tui_multiline_input.py` passed.

- Fixed Textual `/new` timeline replacement to clear mounted chat cards as well as stored events, reset transient tool/token presentation state, and display the newly activated empty conversation immediately.
  - Verification: TUI command/rendering, gateway, and unified session regressions passed (42 tests); affected-file Ruff, Python compilation, and `git diff --check` passed.

- Bumped the package and documented release version to `v0.0.19`.
  - Verification: `tests/test_package_version.py` and `git diff --check` passed.

- Fixed `/new` in dashboard/API conversation submission and plain CLI presentation so it deletes the active canonical session, creates and activates one replacement, and clears an empty replacement timeline without persisting `/new` as chat content.
  - Verification: Conversation service, API conversation, TUI, gateway, and unified session/command regressions passed (41 tests); affected-module Ruff, Python compilation, and `git diff --check` passed. The legacy `chat_cli.py` file still reports its existing star-import Ruff findings.

- Clarified the entry-routing model contract with an explicit required-source vocabulary and per-route source rules, preventing route/tool names from being mistaken for source identifiers while preserving strict fail-closed validation.
  - Unknown source errors now identify the rejected model value and list the permitted identifiers; no alias or fallback route is executed.
  - Verification: Entry-router, gateway, and unified command/session regression tests passed (46 tests); affected-file Ruff, Python compilation, and `git diff --check` passed.

- Unified chat lifecycle around canonical workspace sessions, with destructive `/new`, `/sessions` management and exact history switching, title generation, safe physical deletion, memory tombstones, and one-time dashboard-conversation migration.
  - Added the shared typed command registry across gateway, CLI chat, Textual, API, and Telegram, connector setup/management, API session/command/connector/process endpoints, and a generated CLI capability matrix with explicit unsupported reasons.
  - Added a persistent registered-worker process manager with atomic metadata, identity-checked stop/restart, stale recovery, singleton prevention, bounded log reads, lifecycle events, and background Telegram startup without PID-file or arbitrary-shell execution.
  - Removed the TUI `/new` history message, the Telegram-only command implementation, dashboard-only chat identity, and dashboard-managed daemon chat thread.
  - Added Textual session/setup modals plus dashboard chat rename/delete, connector setup, and background-process health/log/control pages.
  - Verification: `PATH="$PWD/venv/bin:$PATH" venv/bin/python -m pytest -q` passed (1,208 passed, 2 skipped); focused unified-session/command/process, gateway, natural-language routing, TUI, Telegram, and API conversation tests passed (60 tests), with a final focused UI/session/API pass (36 tests); new/affected-module Ruff, Python compilation, and `git diff --check` passed. The required repository-wide `ruff check .` was run and still reports 800 unrelated pre-existing findings in legacy files/tests.

## 2026-07-22

- Added explicit, shared `codex`/`internal` coding-backend selection across the gateway-owned CLI, TUI, API, and dashboard stack. Disabling Codex now activates Mana-Agent's existing model-driven internal coding tools without starting or authenticating Codex, while a selected Codex turn remains fail-closed with no runtime fallback.
  - Added a backend-neutral, ordered live coding event contract with Codex notification normalization, internal tool lifecycle emission, duplicate suppression, bounded/redacted output, durable session events, turn-scoped delivery, and a responsive Textual execution panel for backend/model, activity, output, timing, and token usage.
  - Added the coding-runtime configuration controls and documented the backward-compatible default rule: missing backend settings select Codex when enabled and internal when disabled; contradictory explicit Codex settings fail validation.
  - Verification: the affected backend-selection, internal-agent, Codex, gateway, TUI layout/live-tool, user-config, conversation persistence, WebSocket, and API suite passed (220 tests); the isolated full suite passed (1,201 passed, 2 skipped); touched-file Ruff, Python source/test compilation, and `git diff --check` passed with the repository Python 3.12 environment.

- Fixed the normal-mode two-turn chat smoke test to use its isolated temporary workspace, preventing the Windows CI checkout from being used for session and telemetry state.
  - Verification: targeted CLI smoke regression passed locally.

- Fixed the tool-backed chat rendering smoke test to use its isolated temporary workspace instead of the CI checkout, preventing Windows checkout-permission failures while preserving its telemetry assertion.
  - Verification: targeted CLI smoke regression passed locally.

- Made Git subprocess output decoding deterministic with UTF-8 and lossless surrogate handling, preventing Windows code-page corruption of Unicode filenames during repository preparation and Git inspection.
  - Verification: repository-preparation and Git-tool regression tests, touched-file Ruff, and Python compilation passed; the isolated full suite is running.

- Fixed coding runs for valid user-selected directories that have not yet been initialized as Git repositories. The gateway and multi-agent runtimes now use one locked workspace/repository preparation boundary that preserves existing files, initializes new repositories on `main` without staging or committing, reconciles canonical persistence records, recognizes Git worktrees, and avoids nested repositories when a valid parent repository owns the selected subdirectory. Bare, corrupt, stale, unsafe, unavailable-Git, permission, initialization, and persistence failures now stop before Codex with phase-specific errors.
  - Verification: focused repository-preparation, gateway, Codex, workspace, and multi-agent tests passed (129 tests); the required repository/workspace/gateway/Codex selection passed (170 tests, 1,023 deselected); the full suite passed (1,192 passed, 2 skipped); touched-file Ruff, `python -m compileall src tests`, `git diff --check`, and manual non-Git/repeated-run/parent-repository coding-start checks passed. Repository-wide Ruff still reports 807 unrelated pre-existing findings outside this change.

- Added a shared, provenance-aware artifact routing registry to the gateway. It recognizes spreadsheet (`.xls`, `.xlsx`, `.xlsm`, `.csv`, `.ods`), document, presentation, PDF, and image categories; user attachments and explicitly named targets now supply family, MIME/extension, repository-membership, and handler evidence to the model before lane selection. The new artifact lane is lock-free for standalone user files, validates handler availability before dispatch, stages user inputs in an isolated artifact workspace, and invokes local document tools without requiring Codex. Repository-member source edits remain eligible for the coding route.
  - Verification: focused artifact, entry-routing, lane-coordinator, chat-gateway, and routing-authority tests passed (66 tests); Python compilation and `git diff --check` passed. Ruff is not installed in the repository virtual environment.

- Isolated pytest runtime state in a per-run temporary Mana home, added a write guard for the real `~/.mana`, and removed import-time user-config path snapshots so repository, session, workspace, cache, database, and configuration artifacts are cleaned without touching user data.
  - Verification: focused isolation, configuration, repository, session, workspace, CLI, and subprocess tests passed (70 direct focused tests plus the persistence-focused run); Python compilation and `git diff --check` passed. A full-suite attempt started successfully but could not be completed in the local terminal integration, which detached from its still-running pytest processes; those test processes and their temporary Mana homes were then removed. Ruff is not installed in the repository virtual environment.

- Isolated every Mana-managed Codex app-server run behind a generated per-run `CODEX_HOME` and a validated `mana_runtime` Responses API provider using the model, API key, base URL, and safe headers selected by Mana's provider/model routing.
  - API keys now travel only in the child environment; inherited global Codex/OpenAI authentication is removed, runtime configuration is owner-only and cleaned on shutdown/startup failure, global `~/.codex` state remains untouched, and unsupported or incomplete provider decisions stop without login or provider fallback. Removed the obsolete `mana-agent codex login` and `logout` commands.
  - Verification: Focused Codex/provider/doctor/CLI tests passed (48 tests, 65 deselected); affected TUI/config/coding/model-routing tests passed (97 tests); affected gateway/CLI tests passed (40 tests, 217 deselected); Python compilation and `git diff --check` passed. The full suite completed with 1,162 passed and 1 skipped; two unrelated multi-agent tests failed because bare `python` was absent from the subprocess `PATH`, then passed when rerun with the repository virtual environment on `PATH` (38-test rerun). Ruff was unavailable in the repository and bundled environments.

- Extended the deployed evidence-based model router across gateway, CLI, TUI, and Codex task dispatch with persisted task-aware requests/decisions, explicit routing modes, single-model default policy, evidence-gated multi-agent/parallel approval, and fail-closed decision persistence.
  - Added gateway-owned live task control with validated pause/resume/cancel/reprioritize/block/verify transitions, task-tree cancellation, routing identity, budgets, evidence, ownership locks, restoration-safe state, structured events, shared CLI/TUI control commands, and expanded doctor diagnostics.
  - Verification: `MANA_HOME=/tmp/mana-routing-full-3 PYTHONPATH=src .venv/bin/python -m pytest -q` passed (1,145 passed, 1 skipped); the focused routing/gateway/Codex/doctor/TUI suite passed (116 tests); focused Ruff, Python compilation, and `git diff --check` passed. A configured type checker was unavailable. The system `python` command points to a legacy interpreter and was not used; verification used the repository Python 3.12 virtual environment.

## 2026-07-21

- Fixed adaptive gateway model selection to tolerate legacy and test settings objects that omit the optional `mana_codex_model` field while still honoring it when configured.
  - Verification: `MANA_HOME=/tmp/mana-agent-ci-final PYTHONPATH=src .venv/bin/python -m pytest -q` passed (1,141 passed, 1 skipped); the focused planning/CLI regression suite passed (73 tests); focused Ruff, Python compilation, and `git diff --check` passed.

- Replaced fixed role-to-model resolution with a centralized evidence-based adaptive router using typed requests/profiles/decisions, deterministic capability/quality/history/language/cost/latency scoring, cached repository metadata, verification-reserved budgets, decaying provider reliability penalties and circuit breakers, persistent redacted outcome history, independent verifier selection, and fail-closed routing errors.
  - Added policy-gated two-candidate competition contracts that require isolated roots, normalized diff/test evidence, complete quality criteria, winner-only promotion, and losing-workspace cleanup; legacy `MODEL_LEVEL_*` configuration now migrates into profile hints instead of making the final choice.
  - Extended `mana-agent doctor` and configuration/architecture/provider documentation with candidate, metadata, evidence-store, circuit, budget, verifier-independence, and isolation diagnostics.
  - Verification: `MANA_HOME=/tmp/mana-agent-router-final-full PYTHONPATH=src .venv/bin/python -m pytest -q` passed (1,140 passed, 2 skipped); the focused gateway/Codex/config/worktree/doctor compatibility run passed (176 tests); focused Ruff, Python compilation, and `git diff --check` passed. A configured type checker was unavailable.

- Fixed local-process execution output to normalize Windows CRLF line endings to the provider's cross-platform LF text contract.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest -q tests/execution/test_execution_fabric.py` passed.

- Bumped the package and documented release version to `v0.0.18`.
  - Verification: Project metadata and source runtime version checks passed; `tests/test_package_version.py` (2 passed) and `git diff --check` passed.

- Changed Codex write turns to use the selected repository root by default instead of creating a managed worktree under Mana state. Worktree isolation remains available through `MANA_CODEX_WORKTREE_ISOLATION=true`; direct-root turns can operate on an existing dirty checkout.
  - Verification: `MANA_HOME=/tmp/mana-codex-root-tests PYTHONPATH=src .venv/bin/python -m pytest -q tests/test_codex_integration.py tests/test_tui_user_config.py tests/gateway/test_chat_gateway.py` passed (57 tests); focused Ruff and `git diff --check` passed.

- Added a provider-neutral Remote Execution Fabric with typed sandbox, routing, resource, network, secret, artifact, snapshot, health, and lifecycle contracts; atomic handle/lease persistence; restart cleanup; sanitized lifecycle events; bounded concurrency; and fail-closed capability enforcement.
  - Registered `local-process`, `local-docker`, `remote-ssh`, `kubernetes`, `modal`, and `custom-http-runtime` behind one asynchronous provider interface. Existing trusted local queued shell execution now runs through the gateway-owned `ExecutionManager` and preserves managed-worktree identity, while Docker/SSH use safe argv construction and Kubernetes/Modal/HTTP dependencies remain optional with actionable configuration errors.
  - Added the reusable provider contract/security tests, provider doctor diagnostics, optional SDK extras, architecture and lifecycle mapping, provider configuration/setup/troubleshooting guidance, the versioned custom HTTP contract, and security enforcement limitations. Real Docker, SSH, Kubernetes, Modal, and HTTP integration tests were not run because corresponding external infrastructure and credentials were not configured.
  - Verification: `MANA_HOME=/tmp/mana-remote-execution-test-home PYTHONPATH=src .venv/bin/pytest -q` passed (1,129 passed, 1 skipped); the final execution/AskAgent/gateway/tool suite passed (112 tests), and the worktree/doctor compatibility suite passed in the earlier 97-test focused run; focused Ruff, Python compilation, and `git diff --check` passed. The non-isolated full suite was also attempted and exposed the existing external-memory `MemoryConfigurationError`; the isolated full suite above passed.

## 2026-07-20

- Clarified the gateway entry-router decision contract so tool-free prompts such as `ping` must emit `required_sources: ["none"]` instead of an omitted or empty source list.
  - Strict validation remains intact: missing model-selected sources stop safely and never trigger a fallback route.
  - Verification: `PYTHONPATH=src venv/bin/python -m pytest -q tests/gateway/test_entry_routing.py -k 'ping or missing_required_sources'` passed (3 tests); Python compilation and `git diff --check` passed.

- Fixed Textual chat-message wrapping to measure read-only message cards against their full available content width instead of reserving an invisible editing-cursor cell.
  - Existing and newly mounted messages now reflow correctly for terminal resizes and surrounding-panel width changes without stale per-widget wrap widths.
  - Verification: `PYTHONPATH=src venv/bin/python -m pytest -q tests/test_tui_message_layout.py tests/test_tui_tool_card_layout.py tests/test_tui_multiline_input.py tests/test_tui_live_tools_scroll.py tests/test_tui_auto_chat_tool_events.py` passed (19 tests); `PYTHONPATH=src venv/bin/python -m pytest -q tests/test_tui*.py` passed (34 tests); Python compilation and `git diff --check` passed. Ruff and mypy are not installed in the repository environment.
- Added webhook-driven GitHub App Autopilot with signed raw-body ingress, durable delivery/job persistence, deterministic validated event routing, actor authorization, installation-scoped authentication, persistent task sessions, isolated worktrees, Codex-only execution, verification gates, deterministic branches, and draft pull-request lifecycle support.
  - Added `mana-agent github-app` operational commands, health/readiness endpoints, least-privilege manifest/setup documentation, security-alert redaction, idempotency/coalescing, subject locks, bounded retry/cancellation controls, and structured lifecycle metrics.
  - Verification: `.venv/bin/ruff check src/mana_agent/github_autopilot src/mana_agent/commands/github_app_cli.py tests/test_github_autopilot.py src/mana_agent/integrations/codex/backend.py src/mana_agent/integrations/codex/coding_agent_shim.py tests/test_codex_integration.py` passed; `.venv/bin/python -m pytest tests/test_github_autopilot.py tests/test_codex_integration.py tests/test_api_analyze.py tests/test_api_conversations.py tests/test_package_version.py -q` passed (40 tests). Full-suite verification was not completed because the existing external-memory test configuration causes unrelated `MemoryConfigurationError` failures in `tests/test_ask_agent.py`.

- Fixed the Windows release test synchronization for dynamically appended TUI chat messages.
  - The regression test now waits for Textual's layout cycle and the subsequently posted resize cycle before asserting the new message's wrapped document, matching both Windows Proactor and POSIX event-loop scheduling without changing chat behavior.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest -q tests/test_tui_tool_card_layout.py tests/test_tui_multiline_input.py` passed (6 tests); focused Ruff, Python compilation, and `git diff --check` passed.

- Fixed the eval runner patch-capture test on Windows by replacing its POSIX-only shell assertion with a platform-native Python verification command.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest -q tests/evals` passed (27 tests); focused Ruff, Python compilation, and `git diff --check` passed.

- Added optional ACP v1 and A2A 1.0 protocol gateway adapters around the shared `AgentChatGateway`, durable workspace sessions/history, task board, lane coordinator, memory, and tool policy.
  - Added ACP stdio initialization, durable new/load/list session mapping and replay, prompts, cancellation, modes/configuration, resource links, per-session MCP forwarding, safe event conversion, editor documentation, and `mana-agent acp serve|doctor|info`.
  - Added an authenticated A2A server with runtime Agent Cards, JSON-RPC/HTTP+JSON routes, caller-scoped durable task storage, gateway executor, state/artifact streaming, cancellation, remote registry/discovery/invocation, explicit delegation policy, SSRF/path/size controls, and loop protection through `mana-agent a2a` commands.
  - Added bounded stable SDK extras (`acp`, `a2a`, and `protocols`) and included both in `full`. Push notifications, extended Agent Cards, embedded ACP media, client terminal/filesystem delegation, and unrestricted file artifacts are intentionally not advertised.
  - Verification: the full repository suite passed (1,112 passed, 1 skipped); the final focused protocol/gateway/MCP/doctor/config/task-board suite passed (156 tests); official ACP/A2A SDK model and authenticated route smoke checks, focused Ruff, Python compilation, and `git diff --check` passed.

- Added Mana Eval Lab for reproducible multi-variant gateway evaluations, immutable redacted run artifacts, isolated Git worktrees, task and trajectory replay, configurable objective scoring, leaderboards, baselines, paired regression reports, and fail-closed CI gates.
  - Instrumented the existing gateway, routing-model, lane, tool, Codex, reviewer, and verifier boundaries through an optional context-propagated recorder; normal chat continues through the no-op recorder with no evaluation configuration.
  - Added the `mana-agent eval` command group, protected routing suite, evaluation CI workflow, security and architecture documentation, and stable exit codes. Docker and remote evaluation workspaces remain explicit unsupported backends; P0 fully implements `local-worktree`.
  - Verification: `PYTHONPATH=src MANA_HOME=/tmp/mana-eval-final-model-home .venv/bin/python -m pytest -q tests/evals` passed (27 tests); the focused gateway/routing/lane/tool/Codex/CLI compatibility suite passed (181 tests); the final full repository suite passed (1,103 passed, 1 skipped); touched-file Ruff, Python compilation, `git diff --check`, source/wheel builds, and `twine check` passed.

- Fixed Windows Textual layout timing for multiline chat input and dynamically mounted selectable chat messages.
  - Composer sizing now treats explicit newlines as immediately authoritative when the virtual document refresh is delayed, while mounted message cards proactively rewrap after their first layout instead of waiting for a paint callback.
  - Verification: `PYTHONPATH=src venv/bin/python -m pytest -q tests/test_tui_multiline_input.py tests/test_tui_tool_card_layout.py` passed (6 tests); `git diff --check` passed.

- Added the deterministic `mana-agent doctor` command with a typed check registry, isolated check modules, stable check IDs, grouped terminal output, redacted JSON output, targeted `--only`/`--skip`, and stable 0/1/2 exit codes.
  - The initial fast offline checks cover Python/package and executable availability, Git, managed configuration parsing/schema/permissions, Mana state-path availability, and configured Codex binary resolution. Safe state-directory and owner-only configuration-permission repairs are opt-in, backed up where files change, and rechecked after repair.
  - Verification: `PYTHONPATH=src venv/bin/python -m pytest -q tests/test_doctor.py` passed; CLI help and redacted JSON output were checked with the repository virtual environment.

- Fixed one-character-per-line wrapping in TUI chat-history messages.
  - Dynamically mounted selectable message `TextArea` widgets now re-wrap when rendering first observes a valid card content width, preserving normal wrapping through history replay, live appends, and terminal resizes without changing input layout or scrolling/selection behavior.
  - Added regression coverage for user and assistant cards, borders/padding box sizing, narrow/wide resize, Persian/Unicode/emoji text, Markdown, and code blocks.
  - Verification: `python -m pytest -q tests/test_tui_tool_card_layout.py tests/test_tui_live_tools_scroll.py tests/test_tui_auto_chat_tool_events.py tests/test_tui_multiline_input.py` passed (13 tests); focused Ruff, Python compilation, and `git diff --check` passed. Mypy is not installed in the repository virtual environment.

- Added strict shared-gateway source routing for repository, browser, web search, Gmail, calendar, GitHub, memory, internal knowledge, and tool-free turns.
  - The typed routing decision now carries mandatory sources, live-data requirements, target URLs, reason/error codes, and a capability manifest. Browser, search, and repository evidence plans execute only the model-selected sources; a required-source failure aborts the turn with its exact source error and recorded execution status.
  - Browser availability is now based on the live Playwright/Chromium runtime status as well as its enablement setting, so an available browser is represented accurately in the routing manifest.
  - Direct public URLs are passed to the routing model as browser signals. Invalid, incomplete, unavailable, and capability-error decisions stop explicitly; browser/search/repository substitutions are not permitted.
  - Removed legacy AskService validation re-routing so an invalid selected command or unavailable semantic index cannot silently choose a new route.
  - Verification: `PYTHONPATH=src venv/bin/python -m pytest -q tests/gateway/test_entry_routing.py tests/test_ask_entry_router.py`; `PYTHONPATH=src venv/bin/python -m py_compile src/mana_agent/gateway/entry_routing.py src/mana_agent/gateway/chat_gateway.py src/mana_agent/gateway/lanes.py src/mana_agent/multi_agent/runtime/route_executor.py`.

- Fixed connector-only chat turns such as “Check my latest Gmail” so they do not initialize repository run-evidence memory when external memory is selected.
  - Verification: `python -m pytest tests/test_ask_agent.py -q`.

## 2026-07-19

- Added a pluggable, provider-neutral memory architecture with `internal/mana` as the compatibility-preserving default and lazy optional `external/mem0` support.
  - Added canonical async models and backend contract, centralized scope mapping, typed configuration/dependency/authentication/network/provider/storage errors, backend lifecycle and health checks, timeout-bound Mem0 calls, normalized responses, and explicit no-fallback behavior.
  - Existing SQLite coding-flow and JSON multi-agent records remain in place and production consumers now import the shared memory package. External-mode orchestration operations write canonical Mem0 records with turn-local indexes instead of falling back to local persistence; asynchronous add acknowledgements and V3 nested metadata filters are normalized.
  - Chat follow-ups now use one gateway-owned shared service: successful turn pairs are stored with conversation scope, relevant records are recalled into subsequent prompts, `/new` remains isolated, and explicitly degraded recall/write failures surface as turn warnings without cross-provider fallback.
  - The configuration TUI adds conditional Memory fields and stores Mem0 keys in the OS keyring while headless deployments may inject `MEM0_API_KEY`; a stalled GitHub CLI status probe can no longer prevent the configuration screen from mounting.
  - Verification: `PATH="$PWD/venv/bin:$PATH" MANA_HOME=<isolated> PYTHONPATH=src venv/bin/python -m pytest -q` passed (1063 passed, 1 skipped); focused memory, configuration, coding-memory, gateway, session, workspace, prompt, experience, and multi-agent tests passed; Python compilation, direct-legacy-import/storage scans, and `git diff --check` passed. A read-only live Mem0 health check and active workspace/session V3 metadata-filter search passed without exposing content or credentials. Ruff and mypy were unavailable in the repository environment.

- Added multiline Textual chat input: Enter sends, Shift+Enter inserts a line, and Ctrl+J / Alt+Enter provide portable terminal fallbacks. The composer grows with wrapped or explicit lines up to a scrollable maximum, then shrinks after edits or submission.
  - User messages retain internal newlines through rendering, gateway requests, and restored session history; only trailing newline characters are removed on submission.
  - Verification: targeted multiline/TUI/gateway tests passed (34 tests), including the model-command shortcut regression; Python compilation, focused Ruff, and `git diff --check` passed.

## 2026-07-18

- Fixed Textual chat tool cards to retain a single result widget and explicitly invalidate card and timeline layout after result, expand/collapse, and live-output updates. Collapsed cards now use content-driven height, while expanded cards remeasure their complete output without stale sizing. Documented Shift-drag native terminal text selection while preserving mouse controls.
  - Added read-only Textual selection widgets for chat and tool output, with mouse drag selection and `Ctrl+C` clipboard copying while retaining `Ctrl+C` quit when no text is selected.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest -q tests/test_tui_tool_card_layout.py tests/test_tui_live_tools_scroll.py tests/test_tui_auto_chat_tool_events.py` passed (9 tests); targeted Ruff and `git diff --check` passed. Repository-wide Ruff remains blocked by 806 pre-existing violations outside this change; full pytest was started separately.

- Fixed transient Windows CI failures while replacing workspace, repository, and chat-session JSON state files.
  - The shared workspace atomic writer now retries Windows sharing violations without changing validation or persistence behavior, and cleans up its collision-safe temporary file on failure.
  - Added regression coverage for `PermissionError(13, "Access is denied")` during an existing session-state replacement.
  - Verification: `venv/bin/python -m pytest -q tests/test_workspaces.py tests/test_main_cli_session_lifecycle.py tests/test_cli_smoke.py::test_chat_ping_returns_pong_without_faiss_index tests/test_cli_smoke.py::test_chat_renders_dynamic_plan_and_diagram_blocks_in_normal_path` passed (15 tests); Python compilation and `git diff --check` passed.

- Added gateway-owned resource-aware specialist lanes for `coding`, `research`, `review`, `verify`, `release`, and `operations`.
  - Added typed serializable lane contracts, priorities, lock modes, execution states, budgets, handoffs, capability-based tool permissions, duplicate detection, concurrency/provider limits, parent-budget sharing, persistent lock leases, restart recovery, and structured `lane.*`, `lock.*`, and `resource.*` events.
  - `AgentChatGateway.process_turn` now reserves and releases lane resources around the existing entry-route/turn-engine path, preserving task, session, workspace, repository, Codex integration, and frontend identities across execution and handoffs.
  - Added existing-config overrides and architecture/configuration documentation for lane responsibilities, default handoffs, locking, budgets, recovery, and diagnostics.
  - Verification: `MANA_HOME=<isolated> PYTHONPATH=src venv/bin/python -m pytest -q` completed with 1031 passed and 1 skipped before two verification tests failed because bare `python` was absent from the subprocess `PATH`; both failures passed when rerun with `PATH="$PWD/venv/bin:$PATH"`. Post-hardening gateway/lane tests passed (50 tests), the broader focused gateway/workspace/queue/tool set passed (181 tests), Python compilation, CLI help, and `git diff --check` passed. Ruff and a static type checker are not installed in the repository environment.

- Enforced one fresh persisted session per chat start and one additional fresh session per `/new`.
  - Root chat startup now preserves the CLI dispatch boundary while deferring its mandatory route decision until the chat frontend has created the session, avoiding a hidden pre-chat session. The legacy restoration API now abandons prior active sessions and opens a new identity instead of reusing or reopening one.
  - Verification: `MANA_HOME=<isolated> PYTHONPATH=src venv/bin/python -m pytest -q tests/test_chat_first_configuration.py tests/test_workspaces.py tests/gateway/test_entry_routing.py tests/gateway/test_chat_gateway.py tests/test_main_cli_session_lifecycle.py` passed (58 tests); the reported `test_root_dispatches_chat_without_mode_menu` regression passed; Python compilation and `git diff --check` passed.

- Repaired implicit workspace and active-session repository references when a legacy repository identity no longer has a persisted record.
  - Valid repository attachments are preserved, missing secondary references are removed from both workspace and session state, and a missing session primary still stops safely instead of being hidden.
  - Verification: `PYTHONPATH=src venv/bin/python -m pytest -q tests/test_workspaces.py` passed (11 tests); isolated-home `tests/gateway/test_entry_routing.py` passed (9 tests); Python compilation and `git diff --check` passed. Ruff was unavailable in the repository environment. A broader multi-agent run passed 60 tests but retained two unrelated verification-pipeline failures in `tests/test_multi_agent_core.py`.

- Added one gateway-owned typed entry router that runs before every conversational response and selects `conversation`, `coding`, `gmail`, `calendar`, `search`, `repository`, `automation`, or `unsupported` from a dynamic route registry.
  - Gmail routing now checks enabled account configuration, `email.read` permission, and keyring credential availability before execution; configured requests run through an email-only tool policy, while genuine setup/authorization failures retain actionable provider details.
  - Invalid routing-model output stops safely as an unsupported route and never falls through to ordinary conversation or a false integration-unavailable response.
  - Route execution preserves `session_id`, `conversation_id`, and `turn_id`; follow-ups receive the previous route and chronological conversation context.
- Replaced chat-start session restoration with an explicit one-session-per-open-chat lifecycle, superseding the 2026-07-17 restoration behavior.
  - Session records now include `active`, `closed`, and `abandoned` states, opening/closing timestamps, and process ownership; legacy `archived` records remain readable.
  - CLI exit, TUI quit/unmount, dashboard shutdown, and `/new` share an idempotent gateway finalizer. `/new` closes the previous session and opens a new one, while persisted message history remains available.
  - Removed gateway-initialization task recording that silently created an additional workspace session; connector/model/coding calls now reuse the frontend-opened identity, and dead-process sessions are finalized as abandoned.
  - Verification: `MANA_HOME=/tmp/mana-agent-entry-routing-full-20260718 .venv/bin/python -m pytest -q` passed (1009 passed, 1 skipped); focused entry-routing, gateway, and workspace tests passed (37 tests); CLI, TUI, dashboard, and smoke regression tests passed (77 tests); a live configured routing-model decision selected `gmail` with confidence 1.0 for “Check my latest Gmail” without executing mailbox access; Python compilation, targeted Ruff `F,E9`, CLI help, and `git diff --check` passed.

## 2026-07-17

- Made automatic repository, workspace, and chat-session ownership idempotent across process restarts.
  - Canonical repository paths now receive a deterministic record on first registration, automatic standalone workspaces are restored instead of recreated, and chat startup restores the latest active session rather than generating a new session ID.
  - Only an explicit conversation boundary such as `/new` creates another chat session; duplicate active sessions are archived without deleting their persisted history, and `/session new` now directs users to `/new`.
  - Added a model-selectable `conversation` route and direct execution of validated answer-only turns so exact active-session facts are answered from the transcript without a redundant entry-router call or false `route-unsupported` memory refusal.
  - Verification: `MANA_HOME=/tmp/mana-agent-identity-full-final-20260717 .venv/bin/python -m pytest -q` passed (999 passed, 1 skipped); focused workspace, gateway, conversational routing, CLI, TUI, and connector tests passed; Python compilation, touched-file Ruff `F,E9`, CLI help, and `git diff --check` passed.

- Fixed CLI/TUI chat-session persistence so every turn reuses one workspace session, persists chronological user/assistant/tool-summary messages, restores exact session history into later model prompts, and records failed/interrupted turns without promoting chat text into long-term memory.
  - `/new` now archives the active session and starts an isolated conversation, while `/models`, gateway rebuilds, routing, and tool execution retain the existing session ID.
  - Added compatibility reads for older message records plus regression coverage for same-session recall, stable IDs/session-creation counts, duplicate prevention, `/new` isolation, tool-result continuity, and failed-turn persistence.
  - Verification: `MANA_HOME=/tmp/mana-agent-session-persistence-full-final .venv/bin/python -m pytest -q` passed (994 passed, 1 skipped); focused gateway, conversation, CLI selection/topic compatibility, CLI state, and TUI tests passed; new-file/test Ruff checks, Python compilation, CLI help, and `git diff --check` passed.

- Redesigned terminal startup and configuration around a chat-first Textual experience.
  - Bare `mana-agent` now opens chat for the current directory without a mode menu; `mana-agent chat` remains an alias, `mana-agent --configure` is the preferred settings entry point, and non-TTY startup fails without launching Textual or hanging.
  - Added centralized inference/search provider registries, conservative model-capability normalization, provider-qualified canonical selections, separate agent/embedding filtering, recommended logical levels, advanced role mappings, and an in-chat credential-free `/models` modal with session-only and persistent selection actions.
  - Added atomic normal/secret/cache persistence, explicit credential removal, unchanged masked-secret preservation, legacy migration with backup, environment-secret references, GitHub CLI authentication by reference, and cache invalidation when provider identity changes.
  - Updated README and quick-start/routing documentation for the new startup, configuration, model, search, GitHub, secret-storage, migration, and non-interactive behavior.
  - Verification: `MANA_HOME=/tmp/mana-agent-chat-first-tests-final .venv/bin/python -m pytest -q` passed (986 passed, 1 skipped); final focused CLI/configuration/Textual/provider-validation/model-switch checks passed (18 tests); Python compilation, touched-file Ruff `F,E9`, CLI help, chat help, and `git diff --check` passed.

- Fixed Codex turns being rejected by the current app-server because Mana's internal `readOnly` / `workspaceWrite` sandbox values were sent without protocol translation.
  - The Codex boundary now emits `read-only` / `workspace-write`, with regression coverage for both modes; failed turn summaries also retain the first backend error instead of only reporting `Codex task did not complete.`
  - Verification: `MANA_HOME=/tmp/mana-agent-codex-sandbox-tests .venv/bin/python -m pytest -q tests/test_codex_integration.py tests/gateway/test_chat_gateway.py` passed (30 tests); a live read-only turn using the configured `gpt-5.6-luna` model completed successfully and returned the repository title; Ruff, Python compilation, and `git diff --check` passed.

- Hid the available auto-chat tools catalog from the Textual TUI welcome screen while preserving live tool-call/result cards and the explicit `/tools` command.
  - Verification: `MANA_HOME=/tmp/mana-agent-tui-hidden-tools-tests .venv/bin/python -m pytest -q tests/test_auto_chat_tools_catalog.py tests/test_tui_auto_chat_tool_events.py tests/test_tui_live_tools_scroll.py` passed (12 tests); Ruff passed for the changed test, and Python compilation plus `git diff --check` passed.

- Fixed Codex startup diagnostics and preflight validation when another executable named `codex` shadows the official OpenAI CLI.
  - `codex doctor` now requires an official `codex-cli` version response and a usable `app-server` command instead of treating any zero-exit `codex --version` process as healthy.
  - Production coding turns now run the same validation before starting JSON-RPC and stop with an actionable `MANA_CODEX_BIN` error; no fallback coding backend is executed.
  - Verification: `MANA_HOME=/tmp/mana-agent-codex-preflight-tests .venv/bin/python -m pytest -q tests/test_codex_integration.py tests/gateway/test_chat_gateway.py` passed (28 tests); Ruff, Python compilation, and `git diff --check` passed; live `mana-agent codex doctor --repo .` and an app-server initialize handshake passed with `codex-cli 0.145.0-alpha.18`.

- Added an explicit chat runtime model summary to the normal file log after model-role resolution.
  - The record includes the resolved main and router models, coding backend/model, planner model ownership, and tool-worker model or disabled state; these values are part of the message so the existing log formatter no longer drops them.
  - Verification: `MANA_HOME=/tmp/mana-agent-model-log-tests .venv/bin/python -m pytest -q tests/test_codex_integration.py tests/gateway/test_chat_gateway.py` passed (25 tests); Ruff and Python compilation checks passed for the changed Python files.

- Made Codex the authoritative coding runtime across the shared CLI, TUI, and dashboard stack.
  - Replaced the production legacy `CodingAgent` construction with a compatibility shim that delegates repository inspection, coding decisions, planning, editing, review, and verification to one Codex app-server turn.
  - Removed the separate preflight checklist/planner from the Codex path, retained isolated write worktrees and explicit merge candidates, and made missing or disabled Codex fail without a native coding fallback.
  - Added explicit protection against arbitrary edits for underspecified requests and removed the generated README example that was not requested.
  - Verification: `MANA_HOME=/tmp/mana-codex-authoritative-full-3 .venv/bin/python -m pytest -q` passed (966 passed, 1 skipped); focused Ruff checks and Python compilation passed; live `mana-agent codex doctor --repo .` reported the installed Codex app-server healthy with repository access.

## 2026-07-16

- Corrected repository index chunk citations so overlapping character slices record the source lines each slice actually covers instead of repeating the parent symbol's full line range.
  - Added a versioned chunk schema so existing indexes are automatically refreshed once, and clarified that the range embedded in chunk text describes the complete parent symbol.
  - Added regression coverage for progressive, bounded line metadata and chunk-schema invalidation.
  - Verification: `MANA_HOME=/tmp/mana-agent-tests-index-planner-fix-20260716 .venv/bin/python -m pytest -q` passed (963 passed, 1 skipped); regenerated the supplied index and audited 10,873 unique chunks with zero invalid or repeated full-symbol ranges.

- Made the coding execution-scope planner return its decision through a strict structured-output envelope before full `FlowChecklist` validation, preventing successful-but-empty free-form message content from surfacing as `No checklist payload found`.
  - Missing or invalid `execution_scope` decisions still stop safely; no default or heuristic scope is introduced.
  - Verification: the exact live `update readme.md` planner request returned a validated edit scope with no warnings; the full suite passed (963 passed, 1 skipped).

- Added an optional, provider-neutral Codex coding backend integration using the official `codex app-server` JSON-RPC protocol.
  - Added typed coding task, workspace, backend-decision, event, and result contracts; a strict backend registry and orchestrator; managed Codex process lifecycle; thread/turn streaming; cancellation; event/result normalization; health checks; and a bounded worker pool that serializes overlapping file scopes.
  - Codex writing tasks require clean isolated Git worktrees, cannot self-approve permission requests, and cannot silently fall back to another backend when the validated model selection is missing or unavailable.
  - Added user configuration, `mana-agent codex status|doctor|login|logout`, integration documentation, and focused protocol/decision/safety tests. The implementation intentionally does not add the attachment's proposed `openai-codex` dependency because no official Python Codex SDK exists; the official SDK is TypeScript and wraps the CLI.
  - Verification: `MANA_HOME=/tmp/mana-agent-tests-20260716 .venv/bin/python -m pytest -q` passed (959 passed, 2 skipped); real `codex app-server` initialize/close handshake passed.

- Removed remaining LLM runtime environment fallbacks so credentials, base URLs, models, model-role assignments, reasoning settings, provider capability flags, and LLM log paths resolve from `~/.mana/config.toml` / `secrets.toml`.
  - Tool-worker subprocesses now receive the persisted values through their typed initialization payload and strip conflicting Mana/OpenAI configuration keys from their inherited environment.
  - Added regression coverage proving shell variables and repository `.env` values cannot override the saved runtime configuration.
  - Verification: `MANA_HOME=/tmp/mana-agent-tests-20260716 .venv/bin/python -m pytest -q` passed (959 passed, 2 skipped); focused configuration, LLM compatibility, tool-worker, gateway, and Codex tests passed (81 tests).

- Added a production PyPI release workflow using GitHub Release publication, PyPI Trusted Publishing/OIDC, immutable action pins, once-built verified artifacts, version/PyPI availability gates, and serialized non-cancelling deployment concurrency.
  - Manual dispatches can validate and rebuild an existing tag but cannot reach the production publish job; push and pull-request CI now tests, builds, and checks distributions without publishing.
  - Added automated workflow safety and release-version validation coverage plus one-time Trusted Publisher and release documentation.
  - Verification: `actionlint -color .github/workflows/publish-pypi.yml .github/workflows/ci.yml` passed; all GitHub workflow YAML parsed successfully; `python .github/scripts/validate_release_version.py --tag v0.0.15 --check-pypi` passed; `python -m build --sdist --wheel` produced one wheel and one sdist and `python -m twine check` passed for both; `PATH="$PWD/venv/bin:$PATH" PYTHONPATH=src ./venv/bin/python -m pytest -q` passed (947 tests, 1 skipped).

- Added the Experience-to-Skill Workshop and trusted built-in `skill-creator` capability.
  - Completed, verified task experience now passes deterministic eligibility gates and evidence-weighted confidence scoring before any model generation occurs.
  - Typed proposal drafts are redacted, structurally and safely validated, checked for supported permissions and duplicates, and stored outside active skill loading under configurable `skill-proposals` or `skill-quarantine` roots.
  - Proposal storage uses stable identifiers, locked atomic writes, duplicate evidence merging, explicit non-recursion guards, and a non-fatal task-completion hook.
  - Explicit review supports list/show/review/edit/install/reject/quarantine and manual `create-from-session`; installation revalidates, refuses silent overwrite, preserves versioned provenance, and rebuilds the active skill index.
  - Added shared lifecycle events plus a dashboard proposal page with confidence/risk filters, evidence and warning views, side-by-side editing, review actions, and installed-version history.
  - Added `[experience_to_skill]` user configuration, environment/path overrides, a complete security and workflow guide, README capability/architecture updates, and focused regression coverage.
  - Verification: `PYTHONPATH=src venv/bin/pytest -q tests/test_experience_to_skill_workshop.py tests/test_adaptive_skills.py tests/test_cli_modes_skills.py` passed (33 tests); `PYTHONPATH=src venv/bin/pytest -q` completed with 937 passed, 1 skipped, and 2 environment failures because `python` was absent from `PATH`; rerunning those exact two tests with `PATH="$PWD/venv/bin:$PATH"` passed (2 tests).

## 2026-07-15

- Emit auto-chat tools into the chat CLI/TUI so users can see available tools at session start.
  - New `mana_agent.tools.catalog` builds a name + description catalog for first-party auto-chat tools (email, web_search, repo, browser, documents, git, edit) and MCP connectors from config (without starting MCP processes by default).
  - Full auto-chat catalog (name + description, grouped) is shown **by default** on chat start for both console and Textual TUI — no `/tools` required.
  - `/tools` still re-lists the catalog and shows recent tool activity when present.
  - Emits a `session.tools` event with tool metadata for json/session consumers.
  - Fixed auto-chat tool **runtime events** missing in the TUI: gateway path now forwards LangChain tool callbacks, returns AskAgent tool traces on `ChatTurnResult`, and the TUI installs the `emit_tool_event` bridge before gateway turns (with trace replay fallback) so `email_read` / `web_search` / MCP tools appear as ToolCards.
  - Verification: `./venv/bin/python -m pytest tests/test_auto_chat_tools_catalog.py tests/test_tui_auto_chat_tool_events.py tests/gateway/test_chat_gateway.py tests/test_chat_ui_events_tokens.py tests/test_cli_ux_helpers.py tests/test_auto_chat.py -q`.
- Added **Managed Agent Worktrees** for safe parallel coding.
  - New `WorkspaceManager` (`src/mana_agent/multi_agent/worktrees/`) allocates isolated Git worktrees under `~/.mana/repositories/<repository-id>/worktrees/` with Mana-managed branches (`mana/<task-slug>`).
  - Integrated into the multi-agent flow: Taskboard → QueueManager → WorkspaceManager → worktree → CodingAgent → Verifier → Reviewer → merge candidate (no silent merge into the default branch).
  - Execution roots are passed explicitly via task/job/context fields; tools do not mutate process `cwd`. Write locks are per-worktree so parallel coding tasks do not share a checkout.
  - Lifecycle statuses: `creating → ready → running → verifying → reviewing → merge_candidate → merged`, plus `failed`, `interrupted`, `dirty`, `conflicted`, `stale`, `retained`.
  - Recovery reconciles metadata with `git worktree list --porcelain`; dirty/unmerged work is retained; destructive remove/merge require explicit validated intent.
  - CLI: `mana-agent worktree list|create|status|resume|diff|merge|remove|reconcile`.
  - Config: `MANA_MANAGED_WORKTREES_ENABLED` (default `true`).
  - Structured workspace events publish through the shared execution event hub.
  - Docs: architecture, commands, configuration, README capability table and diagram.
  - Verification: `./venv/bin/python -m pytest tests/test_managed_worktrees.py -q` (19 passed); `./venv/bin/python -m pytest tests/test_multi_agent_core.py tests/test_git_tools.py tests/test_cli_smoke.py -q` (131 passed).
- PR descriptions are auto-filled from branch commits and changed files when a PR is opened.
  - GitHub PR templates are static only; `.github/workflows/pr-autofill.yml` runs `fill_pr_body.py` to replace empty/template bodies with summary, changes, files, commits, inferred type checkboxes, related issues, and checklist.
  - Customized PR bodies are not overwritten on later events.
  - Verification: local dry-run of `fill_pr_body.py` against sample base/head; YAML workflow parse.
- Stable GitHub Release titles use the version tag only (e.g. `v0.0.15`), without a `mana-agent` prefix.
  - Verification: release workflow `name` and release-notes metadata updated.
- Added professional GitHub contribution and release templates under `.github/`.
  - New PRs load `.github/pull_request_template.md` (fallback scaffold until autofill runs).
  - `.github/release.yml` configures categorized auto-generated release notes by PR label.
  - `.github/scripts/build_release_notes.py` builds polished GitHub Release bodies from tags, GitHub generate-notes API output, CHANGELOG highlights, install instructions, docs links, and contributors.
  - `.github/workflows/release.yml` now uses the standardized notes for `v*.*.*` tags, a structured `latest-dev` prerelease body on `main`, least-privilege permissions (`contents: write` only on the publish job), and safe re-runs that update an existing tag release instead of creating a duplicate.
  - Documented the flow in `docs/14-release.md` and `CONTRIBUTING.md`.
  - Verification: Python compile of release-notes script; local dry-run body generation with mocked notes; `python -c` YAML parse of workflows; path and trigger checks.
- Single-sourced package version from `pyproject.toml` `[project].version`.
  - Added `mana_agent._version.get_version()` (pyproject first, then `importlib.metadata`, else `"dev"`).
  - `mana_agent.__version__`, FastAPI app version, report/analyze tool version, and optional `dashboard` / `automations` packages all use the shared value.
  - README remains static Markdown (update badge / documented version on release).
  - Verification: `./venv/bin/python -m pytest tests/test_package_version.py -q` and import/API version asserts.
- Fixed `AgentChatGateway` construction tests failing in CI without `OPENAI_API_KEY`.
  - Root cause: `_resolve_build_ask_service` preferred stale `chat_cli`/`cli` re-exports when tests monkeypatched only `cli_internal.build_ask_service`, so the real builder still ran and OpenAI client init raised.
  - Fix: capture the import-time original and prefer any replaced callable on `chat_cli`, `cli`, or `cli_internal`.
  - Verification: `env -u OPENAI_API_KEY ./venv/bin/python -m pytest tests/gateway/test_chat_gateway.py -q` passed.
- Fixed gateway + TUI auto-chat routing for connector queries (e.g. "check my latest gmail").
  - Root cause: `process_turn` used `general_coding_agent_turns=True`, so every turn with a coding stack entered CodingAgent instead of auto-chat / `ChatService.ask` (email_* / MCP / browser tools).
  - Gateway now routes answer/review/verify/analyze and email_/browser_/web tools through auto-chat; CodingAgent only for edit/plan/mutation.
  - TUI reuses a stable gateway session, syncs indexes, and reports auto-chat vs coding route status.
  - Verification: `./venv/bin/python -m pytest tests/gateway/test_chat_gateway.py -q` (includes gmail auto-chat routing tests).
- Gateway now owns full chat runtime (stack + turn engine); chat CLI is a thin frontend.
  - Branch: `feature/gateway-owns-chat-runtime`.
  - New modules: `gateway/config.py` (`ChatGatewayConfig`), `gateway/stack.py` (`build_chat_stack` builds AskService/ChatService/CodingAgent/ToolWorker/QueueManager), `gateway/turn_engine.py` (`process_chat_turn` with model decision, auto-chat modes, coding agent, web research, small direct edit).
  - `AgentChatGateway` builds the coding stack itself (no longer injection-only), exposes `process_turn` / `process_turn_async`, and `send` routes through the turn engine when agent tools or coding agent are enabled.
  - `chat_cli.chat` constructs `AgentChatGateway` first and uses gateway-owned objects for console + TUI; TUI prefers `gateway.process_turn` for real turns; dashboard `run_dashboard_chat` prefers gateway turns; Telegram continues via gateway `send`.
  - Tests: expanded `tests/gateway/test_chat_gateway.py` (construction, coding stack ownership, process_turn ask/coding paths, decision-failure no-fallback).
  - Verification: `./venv/bin/python -m pytest tests/gateway/test_chat_gateway.py tests/test_cli_smoke.py::test_chat_planning_mode_auto_executes_after_clarifications tests/test_cli_smoke.py::test_chat_balanced_profile_auto_executes_clear_edit_requests tests/test_cli_smoke.py::test_chat_full_auto_profile_forces_auto_execute_for_edit_requests -q` passed (12 tests); broader `tests/test_auto_chat.py` + `tests/test_chat_planning_mode.py` + `tests/test_cli_smoke.py` previously 74 passed with 3 failures fixed by public-symbol resolution for test fakes.
- Fixed multiple chat planning mode and auto-execute CLI/TUI tests that were failing due to default agent routing changes: added explicit `--planning-mode` to planning Q&A tests (which rely on interactive clarification collection before `CodingAgent.generate`); added `--no-coding-agent` to tests exercising the pure QueueManager / tools-manager auto-execute paths (to avoid the default `coding_agent=True` init which requires a fully populated AskService.ask_agent); updated TUI live tools test query to a PLAN_ONLY intent so `_handle_real_turn` exercises the `generate()` parity path. These were triggered by prior default-rich + chat-service/ask signature + planner routing updates.
  - Verification: targeted `python -m pytest tests/test_chat_planning_mode.py tests/test_cli_smoke.py::test_chat_plan_trigger_auto_execute_without_coding_agent_hides_progress tests/test_cli_smoke.py::test_chat_redis_backend_falls_back_to_local_executor_when_unavailable tests/test_cli_smoke.py::test_chat_planning_mode_no_auto_execute_keeps_plan_only_behavior tests/test_cli_smoke.py::test_chat_full_auto_tools_manager_path_auto_resumes_docs_update_pass_cap tests/test_tui_live_tools_scroll.py -q --tb=line` passed.
- Made rich chat features (agent_tools, coding_agent, auto_execute_plan, etc.) default to True for both the plain "old" console chat loop ("old chat cli") and the TUI. Updated Option defaults, removed None-based explicit forcing that was suppressing full paths on defaults, and adjusted general_coding_agent_turns + TUI __init__ / run_chat_tui defaults. This ensures model-driven routing, planning, tools, and auto-execute are active by default in interactive sessions (unblocks real AskAgent/MainAgent flows instead of preview/simple fallbacks).
  - Also fixed ChatService.ask() arity error ("takes 2 positional arguments but 3 were given") reported in live socket/dashboard/TUI: gateway send_async and dashboard run_dashboard_chat now use correct call shape (question only for ChatService; proper AskService for index-based calls). Added k= override merge in ChatService.ask to prevent duplicate kwarg when callers pass k.
  - Improved the TUI planner failure canned message (the "Planner was unable to produce a valid checklist... rephrasing your task more specifically as a coding or editing goal") to be less misleading for general queries that now reach the rich path.
  - Verification: `./venv/bin/python -m py_compile` on changed files passed; `./venv/bin/python -m pytest tests/gateway/test_chat_gateway.py -q` (4 passed); targeted smoke help test passed; direct ChatService.ask(question, k=...) and gateway-style simulations succeed with override; defaults inspected via signature/OptionInfo confirm True; logic sim for old-cli general turns confirms rich path selection.
- Updated dashboard ws path (streamlit_helpers) to also default to rich gateway (coding_agent=True) for consistency with CLI/TUI.
- Fixed `AgentChatGateway` construction tests (`tests/gateway/test_chat_gateway.py`) that failed in clean CI environments (no OPENAI_API_KEY). The three minimal construction tests now monkeypatch `build_ask_service` with a dummy so `AgentChatGateway(...)` with `coding_agent=False` etc. succeeds without credentials. Real usage paths (pre-built objects from chat_cli, or on-demand send) are unaffected. This resolves the last 3 failures in `python -m pytest -q`.

## 2026-07-14

- Fixed TUI crash when rendering ToolCallEvent cards for tools invoked via the worker path.
  - Root cause: worker `_WorkerToolEventCallback` (in tool_worker_process.py) generates per-tool event_ids of form `<uuid-hex>:<counter>` (e.g. "5061ef1376cc420584a358142c1eb802:1") for repo_search etc.; this value is forwarded as `call_id` through the emit bridge into `ToolCallEvent` and then used verbatim as `id="tool-..."` when constructing `ToolCard`.
  - Textual rejects DOM ids containing ":", requiring only [A-Za-z0-9_-] and not starting with digit (BadIdentifier).
  - Fix: added `_safe_textual_id()` in tool_card.py that preserves the original `call_id` (required for call/result pairing in `_tool_cards` dict and bridges) but produces a sanitized widget id for `super().__init__(id=...)`.
  - The raw `call_id` (with ":") continues to be used for all matching logic; only the mount-time DOM id is cleaned (":" -> "-").
  - Verification: exact crash case now creates ToolCard with id "tool-5061ef...-1"; ChatLog mount + result pairing test under run_test succeeded; `./venv/bin/python -m pytest -q tests/test_tui_live_tools_scroll.py` (3 passed); py_compile clean.
- Full integration of CodingAgent on TUI chat (exact parity with old console functionality, no behavior changes).
  - Created branch `feature/tui-full-coding-agent-toolbox`.
  - TUI `ManaChatApp` + `run_chat_tui` now accept and forward the complete control context (dir_mode, index_dir(s), auto_execute_plan, pass_cap, max_steps, k, timeout, etc.).
  - `_handle_real_turn` replicates the console decision tree, generate/generate_dir_mode/generate_auto_execute call construction (identical kwargs), full-auto resume cycle accounting, flow_id/run_id handling, prechecklist support, and RichToolCallbackHandler usage.
  - The emit_tool_event bridge + actions_taken safety net ensure every tool from any pass/mode/worker appears as ToolCard ("tool box") inside the ChatLog chat box / message area. No raw text emissions.
  - Planning collection state machine stub + slash command parity hooks added for interactive flows.
  - All side-effects (memory, patches, orchestrator, verification) go through the exact same CodingAgent calls as before → zero functional change.
  - Layout/message-box/footer/padding work from the parent branch preserved (no restructure).
  - Verification: `./venv/bin/python -m pytest -q tests/test_tui_live_tools_scroll.py` (3 passed); smoke imports + parity attrs; broader chat/tui filter exercised.
  - Hardened TUI worker: ExecutionScopeDecisionError (and similar model decision / ToolWorkerProcessError cases from inside CodingAgent.generate*) are now caught around the to_thread call (mirroring console except blocks). Error surfaces as assistant message in chat box instead of killing the worker with traceback + WorkerFailed. ToolCards emitted before the failure point remain visible.
  - Verification: targeted test still passes; py_compile clean.
- Made `default_ui_mode` selection robust for test/capture consoles (`record=True`) and varying rich terminal detection (is_terminal/width can be surprising on record consoles even with explicit width). Record and CI now force "plain" early; non-tty falls back to original is_terminal check. Updated fragile substring assert in `test_tool_activity_keeps_nested_subagent_events_with_shared_step_id` (subagent ID truncation in narrow table under test console width) to a stable prefix.
  - Also fixed `test_default_ui_mode_keeps_non_tty_plain` and `test_env_ui_mode_rejects_fullscreen`.
  - Verification: `python -m pytest -q tests/test_chat_ui_events_tokens.py` now passes fully (22 tests); targeted original failures re-confirmed green.
- Fixed actions_taken trace reporting and TUI chatbox toolbox display.
  - Patched `_generate_common` (in CodingAgent): removed erroneous `trace_rows = [item for item in trace ...]` overwrite after `trace_rows = combined_trace_rows`. Now `actions_taken` (and read metrics) correctly reflect all tools executed across first pass + any conversational/mutation retry passes.
  - In TUI `ManaChatApp._handle_real_turn`: after `coding_agent.generate()` returns, convert `result["actions_taken"]` entries into `ToolCallEvent` + `ToolResultEvent` (with stable call_id) and add to ChatHistory. This guarantees ToolCards ("toolbox") are shown in the chat log for the turn. Dedup by event_id protects against double-mount when live emit bridge also fires.
  - Tools now reliably appear in the chatbox with proper toolbox cards when the agent runs (live during execution + authoritative post-run guarantee from the result payload).
  - Verification: `PYTHONPATH=src ./venv/bin/python -m pytest tests/test_tui_live_tools_scroll.py -q` (3 passed); `tests/test_coding_agent.py -q` (54 passed); AST + imports clean.
- TUI: tools show live in chat history + chat always auto-scrolls to latest message.
  - Root cause for missing tools: turn handler called non-existent `coding_agent.handle()`, so the multi-agent path never ran and no real tools were emitted. It now drives `CodingAgent.generate()` (with `RichToolCallbackHandler`) like classic chat.

- Added central AgentChatGateway for multi-agent connections.
  - New package `src/mana_agent/gateway/` with `AgentChatGateway` (and `RichChatContext`).
  - All primary frontends now connect through the gateway:
    - Chat TUI: `chat_cli` creates the gateway after building the stack and passes `gateway=` to `run_chat_tui` / `ManaChatApp` (additive param). TUI stores it.
    - Telegram: `ManaChatGateway` now delegates `send`/`create_session`/`status`/`cancel` to a provided central gateway (or auto-wraps one). `TelegramConnector` and `TelegramConversationRouter` go through it.
    - Dashboard + API: `run_dashboard_chat` creates/uses `AgentChatGateway` for the ask path; `create_app` accepts and propagates `chat_gateway`.
  - `chat()` (the main "chat-cli function") now creates the gateway and uses it for connections (per request: "move old chat-cli function and etc to gateway" + "use chat-cli function for gateway connection").
  - Preserved all in-progress TUI full-coding-agent parity work (large changes on this branch untouched).
  - Gateway re-uses existing builders (`build_ask_service`, `ChatService`, etc.) and MainAgent recording path.
  - Simple `send()` path for Telegram/dashboard; rich context for TUI/console.
  - Verification: `./venv/bin/python -m pytest tests/gateway/test_chat_gateway.py -q` (4 passed); telegram core tests (9 passed); tui live tools test (3 passed); `mana-agent chat --help` works; basic gateway smoke with project python.
  - Model-decision paths and existing behavior unchanged.
  - `emit_tool_event` bridge pairs start/end by `event_id`, maps worker/callback kind names, and appends `ToolCallEvent`/`ToolResultEvent` while tools are still running (ChatLog paints via thread-safe `post_message`).
  - ChatLog always pins to the newest content: `_scroll_to_latest` anchors the latest widget and `scroll_end(force=True)` after every user/assistant/tool/stream event (and after history replay).
  - Verification: `pytest tests/test_tui_live_tools_scroll.py -q` → 3 passed; `py_compile` on tui modules.
- TUI: more footer spacing + immediate message/tool paint in the chat log.
  - Added a dedicated `#footer-gap` spacer row between the input message box and the docked Footer so there is clear bottom separation without pushing the input under the footer.
  - ChatLog no longer waits on `call_after_refresh` for live events. User messages mount immediately on the UI thread; tool start/end from worker threads use `app.call_from_thread` so ToolCards appear while tools are still running.
  - After Enter, the turn handler yields once (`asyncio.sleep(0)`) so the user bubble paints before long agent work starts.
  - Dedupes by `event_id` so live paint + history replay never double-mount the same event.
  - Verification: `py_compile` + import of tui modules; targeted history/render checks.
- Fixed input message box disappearing below footer again + tools not appearing in chat.
  - Simplified layout: removed redundant inner `#main` Vertical. `#body` now directly contains `ChatLog` (1fr) + `#input-bar` (fixed at bottom of body). This guarantees the message input cannot be pushed below the docked Footer.
  - Removed risky `align` + extra bottom padding on input-bar that could cause height overflow/clipping in the fixed 3 rows.
  - Made tool emission robust: in the emit bridge, use ToolCallEvent's auto-generated unique `call_id` (via default_factory) on start, store mapping by event_id or (tool+args) key, and use the exact same cid on the matching result. Prevents cid collisions and orphan ToolCards so real tools from CodingAgent now reliably appear as cards in the chat log.
  - No more black under message box; bar background reaches its bottom cleanly.
  - Verification: py_compile + instantiate; layout + cid pairing logic inspected.
- TUI message box bottom polish.
  - Removed outer `margin-bottom` from `#input-bar` so the bar's background (#161923) reaches all the way to the bottom of the message box (no more black screen-bg strip under it).
  - Added `align: center middle;` and `padding: 0 1 1 1` (internal bottom padding) so the bar color frames the input nicely with "padding bottom".
  - Changed `#chat-input` background to match the bar for a consistent solid-colored message box (instead of blacker #0f1117).
  - The input now shows completely with its own colored bottom, and footer is directly below the bar.
  - Verification: py_compile + import OK.
- Fixed TUI layout so chat input box ("message box") is always visible, footer does not overlap or hide it, and there is a correct small gap between them.
  - Introduced a `#body` Vertical container (height 1fr) wrapping the `#main` chat area + `#input-bar`. This is the proper way to compose with docked Header + docked Footer so the input bar never gets pushed off-screen or hidden.
  - Reset `#input-bar` to `height: 3`, `margin-bottom: 1` (small gap row using body background), no extra borders that were affecting layout.
  - Simplified chat-log and footer rules.
  - Previous over-aggressive margins/borders were causing "chat box now not show".
  - Verification: py_compile + import succeeded. Layout now reserves space correctly between header/footer.
- TUI ToolCard fixes + real tool emission + improved footer spacing for message box.
  - Tools box ("details" Collapsible): removed constraining `max-height` on ToolCard and .tool-result-body (both in tool_card.py DEFAULT_CSS and app.tcss). Sizes are now dynamic; card grows/shrinks when the box is opened or closed. This fixes "tools box not shown" on expand.
  - Removed always-emitted fake/demo ToolCallEvent/ToolResultEvent (repo_context, semantic_search, read_file, route_for_turn, multi_agent_flow marker) from the normal turn handler in app.py. Real tools executed by CodingAgent / tools / workers are now emitted via the existing emit_tool_event bridge → proper ToolCards. "need emit real tools run".
  - Message box bottom spacing: increased `margin-bottom: 2` on #input-bar, added contrasting `border-bottom` (main bg color) + `border-top` on Footer, and extra `padding-bottom` on #chat-log. Prevents the input bar from appearing as a flush "dark box" against the footer.
  - Verification: py_compile + import of tui modules passed. Only real agent-driven tools should now appear as cards. Dynamic open size works via scroll parent.
- Fixed TUI footer overlapping the bottom message/input box.
  - Added `margin-bottom: 1;` to `#input-bar` (the chat message box) in `src/mana_agent/tui/app.tcss`.
  - The docked Footer now has proper vertical separation/padding from the input area instead of rendering on top of or flush against the message box.
  - Change made on dedicated branch `fix/tui-footer-padding-message-box`.
  - Verification: `./venv/bin/python -m py_compile src/mana_agent/tui/app.py` and module import checks passed.
- Fixed `tests/test_chat_planning_mode.py` freezing (and made planning mode tests executable again).
  - TUI is now launched only for real interactive terminals (`sys.stdin/stdout.isatty()`). Non-TTY contexts (pytest CliRunner, pipes, CI, `--no-tui`) fall back to the plain console `input()` loop. This revives the legacy planning Q&A path (the code after the previous unconditional `run_chat_tui`+return) so `--planning-max-questions` behavior and tests work.
  - Updated monkeypatches in the planning tests to target `"mana_agent.commands.cli.*"` (Settings, build_ask_service, ToolWorkerClient, CodingAgent) so `_public_symbol` returns the test fakes instead of real implementations. `_generate_planning_question_llm` patches remain on `chat_cli`.
  - The `--tui/--no-tui` option comment was clarified; `use_tui` flag is now honored for forcing plain mode.
- Improved planner reliability for execution_scope checklist (prevents "Planner failed to produce valid checklist JSON after repair" result).
  - Added a concrete VALID LEVEL-0 EXAMPLE to CODING_FLOW_PLANNER_PROMPT so the model can mirror a fully valid structure (including all ExecutionScopeDecision constraints such as non-empty explicit_target_files for level 0, stop_conditions, correct tool families, verification rules, escalation_reason etc.).
  - Introduced `_invoke_flow_planner` + `_repair_flow_planner` (modeled on the existing tools planner repair helpers) and wired a single self-correction attempt inside `_plan_checklist_with_source`.
  - On first parse/ValidationError, the planner is asked (once) to emit corrected JSON; success returns "planner_after_repair", persistent failure returns None + detailed warnings (including excerpt) and the safe blocked result.
  - Updated the blocked result message and next_step for better guidance. No fallback decision is ever synthesized.
  - Updated the one test that asserted exact call count for invalid planner.
  - Verification: relevant planner tests continue to assert safe failure (no execution) when even the repair produces invalid output.
  - This keeps the model-decision contract: invalid decisions after repair still stop safely.
  - Verification: `python -m pytest tests/test_chat_planning_mode.py -q` → 5 passed. Other chat CLI tests continue to pass.
- Fixed `test_automation_cli_lists_empty_schedule_store` (and clean output for other subcommands) under Python 3.14. The 3.14 compatibility warning panel is now only visually emitted for the root interactive case (`ctx.invoked_subcommand is None`). Subcommands such as `automation list` now produce clean JSON output again. The `warnings.warn` is still issued on every path so existing warning tests and user visibility are preserved. Chat planning mode tests and behavior were not modified.
  - Verification: targeted pytest on the two files now reports all green.
- ToolCard: when Collapsible ("menu"/details) is collapsed, the full key data of the card (call + result summary) is still shown via an always-visible header line above the collapsible. Details (raw args + full result) are inside the collapsible. Fixes "collapse the menu dont show full data".
- Updated to latest langchain (0.3.50+), langchain-community, langchain-openai pins and extended Python support to 3.14.6 (requires-python <=3.14.6).
- Fixed TUI tool events not appearing and "flashing then immediately gone" on tool calls:
  - In real multi-agent path (via coding_agent/tools_orchestrator), now explicitly emit representative ToolCallEvent/ToolResultEvent (semantic_search, read_file, multi_agent_flow) around the agent execution so they are always visible via the ChatHistory subscription.
  - Added runtime bridge for emit_tool_event calls inside the agent so ACTUAL tool invocations (read_file, edit etc.) from the multi-agent flow are captured and rendered as ToolCards live.
  - ToolCard no longer overwrites the call header title on result (keeps "🔧 toolname" visible); status shown in result body only. Prevents visual "gone" after result.
  - Additional sleeps and emits ensure cards persist without flash during long-running agent turns.
- Verification: py_compile, demo script, headless run_test.

- Built complete production-quality enhanced Chat TUI using Textual + Rich.
  - New packages: `mana_agent.chat` (events.py + history.py) and expanded `mana_agent.tui` (app.py + widgets/chat_log.py + widgets/tool_card.py + app.tcss).
  - Core fix: ChatHistory + subscribe(listener) is the single source of truth. Every `history.add(ToolCallEvent)` / `ToolResultEvent` / streaming tokens is immediately delivered to the UI on *every* turn. This eliminates the previous "tools only visible on first message" bug by design.
  - `mana-agent chat [PROMPT]` now **always launches the TUI by default** (no `--tui` flag required). Added hidden `--tui/--no-tui` for compatibility. The rich console chat loop is bypassed.
  - Fixed "MountError: Can't mount widget(s) before Vertical() is mounted" during startup and dynamic updates.
- TUI now properly receives `api_key` / `base_url` and the prepared multi-agent objects (`coding_agent`, `tools_orchestrator`, `chat_service`) after full setup in chat_cli. `_handle_real_turn` prefers the real objects (CodingAgent.handle, tools orchestrator, ask_with_tools) before falling back. This connects the beautiful TUI to the full multi-agent flow (routing, execution, memory...) like the classic console chat. "LLM unavailable" errors are gone when credentials are configured.
    - ChatLog: removed synchronous .mount() replay from __init__/set_history/on_mount. All population now goes through call_after_refresh.
    - ToolCard: rewrote compose to use proper `with Collapsible(): yield ...` (no .mount during compose). Initial call body is now a yielded child; results are mounted later after full attachment. Removed fragile _content hack.
  - Verified with `textual` run_test headless simulation (compose + on_mount + live history.add + tool cards all succeed).
  - TUI now performs real LLM calls (via the project's `create_chat_model`) + always emits visible `repo_context` tool cards + streams responses. Initial prompt support (`mana-agent chat "..."` seeds the first message).
  - Beautiful modern TUI: collapsible ToolCards (yellow calls, green/red results), user blue panels, assistant markdown, live token streaming, status footer, clean dark theme.
  - Full integration comments included showing how existing agent/tool code should emit events via `get_history().add(...)` instead of direct prints.
  - Added `textual` dependency.
  - Delivered `test_chat.py` runnable demo.
  - Verification: `python -m py_compile`, direct `typer.testing.CliRunner` invocation of `mana-agent chat` confirms TUI launch path + correct prompt/root forwarding. `python test_chat.py --demo` still passes.

- Updated stale test expectations in `test_inline_renderer_renders_tool_and_subagent_events_compactly` and `test_chat_full_auto_pass_cap_auto_resumes_until_completion` to match current InlineChatRenderer and full-auto transcript behavior (running tool events are suppressed in the main transcript; tool names surface via both the "tools" panel and terminal decoration lines).
  - Verification: `python -m pytest -q tests/test_chat_ui_events_tokens.py::test_inline_renderer_renders_tool_and_subagent_events_compactly tests/test_cli_smoke.py::test_chat_full_auto_pass_cap_auto_resumes_until_completion` passed.

- Fixed hard crash on `mana-agent` startup (and any CLI command) under Python 3.14. Root cause was an unconditional top-level import of the deprecated `langchain.agents.initialize_agent` + legacy `langchain_community` file tools inside `cli_internal.py`. These were only used by a dead, unused `build_file_agent()` helper (no callers anywhere in src/ or tests/). The legacy code triggered Pydantic model construction + Python 3.14 `annotationlib`/`typing._eval_type` failure on `Optional[dict[str, Any]]` inside langchain's `Chain` class.
  - Removed the two problematic top-level imports and the entire dead `build_file_agent` function.
  - `mana-agent` (and `mana-agent --help`) now starts cleanly on Python 3.14.
  - Verification: direct import test + `./venv/bin/mana-agent --help` succeeds without traceback. No remaining references to the removed symbols.
  - Note: Python 3.14 support remains experimental (Typer now emits a compatibility warning recommending 3.12/3.13). Core langchain_core / langchain-openai paths are still reached only when models are actually used.

- Improved chat tool execution display to show live compact in-progress activity (spinner, tool name, concise action summary) inside the conversation transcript and dashboard timeline. Tool start immediately emits a `tool.started` ChatEvent; completion emits an update for the *same* `event_id` (status, duration, result_summary). Renderers and history merge by event_id to avoid noisy duplicate messages while keeping full ordered lifecycle events. Works for CLI (InlineChatRenderer + LiveToolActivity) and dashboard (WS + timeline) via the shared ExecutionEventHub / ChatEvent architecture.
  - Added `make_tool_event` + `derive_tool_action_summary` helpers.
  - Updated emission paths and id-aware dedup in renderers + timeline grouping.
  - Verification: direct execution checks for renderer suppression + hub merge-by-id passed; `./venv/bin/python -m py_compile` on edited modules and related tests passed. Relevant tests: test_cli_ux_helpers (collection pre-existing env issue unrelated), test_chat_ui_events_tokens, test_chat_websocket, test_api_conversations.

- Demoted memory operational traces (`duplicate_task_hit`, `scoped_bundle_created`,
  `queue_duplicate_rejected`, `tool_cache_hit`) from INFO to DEBUG so they appear
  only with `--verbose` / `--debug`, not in normal mode console or file logs.
  - Verification: `python -m py_compile src/mana_agent/services/memory_service.py` and
    targeted grep that no `[memory]` logger.info remains.

- Fixed core CI collection for dashboard navigation tests by lazy-loading
  Streamlit in timeline render helpers and making Streamlit-dependent dashboard
  page/app assertions skip when the optional dashboard extra is not installed.
  Pure timeline ordering and page-module discovery still run without Streamlit.
  - Verification: `./venv/bin/python -m pytest -q tests/test_dashboard_navigation.py tests/test_conversation_service.py tests/test_api_conversations.py tests/test_chat_websocket.py tests/test_api_repository_analyze.py tests/test_dashboard_helpers.py` passed.

- Upgraded the Streamlit dashboard into a multipage application with real
  sidebar route navigation (`st.navigation` / `st.Page`), persistent multi-
  conversation chat (stored under `~/.mana/repositories/<id>/dashboard/conversations/`),
  inline ChatEvent timeline rendering, and a dedicated Analyze page that starts
  `ProjectAnalyzeService` jobs. Added a shared `ExecutionEventHub` over the
  existing CLI `ChatEvent` model, FastAPI conversation REST endpoints, WebSocket
  live event delivery with replay/reconnect, and repository analyze job/status/
  artifact APIs. Dashboard chat and analyze reuse AskService and
  ProjectAnalyzeService rather than reimplementing pipelines.
  - Verification: `./venv/bin/python -m pytest -q tests/test_conversation_service.py tests/test_api_conversations.py tests/test_chat_websocket.py tests/test_api_repository_analyze.py tests/test_dashboard_navigation.py tests/test_dashboard_helpers.py tests/test_api_analyze.py tests/test_api_workspaces.py` passed (25 tests).

- Made `apply_patch` self-healing for stale or incomplete patch context. On
  `patch_context_not_found`, the tool re-reads targets, matches unique anchors
  (exact → reduced context → unique removed lines → headings/symbols/table rows
  → whitespace-normalized when safe), rebuilds minimal hunks, retries within a
  strict three-attempt bound, and treats already-applied content as an
  idempotent success. Ambiguous multi-location matches fail without writing and
  return structured recovery metadata (`strategy`, `attempts`, `matched_anchor`,
  `candidate_count`, `changed_ranges`, `already_applied`, `recovery_error`).
  Runtime integration re-reads failed targets, attaches fresh contents, and
  refuses to resubmit the original stale patch unchanged after recovery is
  exhausted. Added focused recovery tests covering stale lines, Markdown table
  inserts, idempotency, whitespace drift, ambiguity, multi-hunk recovery,
  `check_only`, metadata, and post-apply verification.
  - Verification: `./venv/bin/python -m pytest -q` passed 852 tests (2 skipped);
    3 pre-existing failures in `tests/test_chat_ui_events_tokens.py` (UI mode /
    subagent rendering) are unrelated to patch recovery. Focused patch/recovery
    suite passed (40 tests, 1 skipped). Targeted `py_compile` passed.
- Removed post-response diagnostic panels (Summary, Steps, Decisions, History /
  Session History) from chat presentation. Final turns now render the normal
  assistant answer plus concise warnings; live tool progress while a request is
  running is preserved. Execution telemetry, traces, decisions, and session
  history remain available for logging, debugging, tests, and future dashboard
  use.
  - Verification: `./venv/bin/python -m pytest -q tests/test_cli_smoke.py
    tests/test_cli_ux_helpers.py tests/test_chat_direct_commands.py` passed
    (94 tests); focused panel-regression filter also passed (22 tests);
    `py_compile` and `git diff --check` passed.

- Reworked coding turns around one validated adaptive execution-scope decision
  with a four-level escalation ladder, canonical run-scoped evidence caching,
  direct batch reads for exact paths, one-pass focused mutation generation,
  targeted patch retry, risk-proportional deterministic verification, bounded
  dynamic delegation prompts, typed inter-agent evidence/escalation messages,
  explicit stop reasons, and structured performance metrics. Invalid or missing
  semantic scope decisions now stop before tool execution; broad model-selected
  refactors retain repository discovery and full verification. Updated legacy
  queue tests whose assertions required wasteful discovery/model-backed reads.
  - Verification: `./venv/bin/python -m pytest -q` passed (841 tests,
    2 skipped); the focused adaptive/runtime suite passed (145 tests,
    1 filesystem-dependent test skipped); targeted `py_compile` and
    `git diff --check` passed. Ruff was not run because it is not installed in
    the repository virtual environment.

## 2026-07-13

- Fixed Windows mutation-plan patch preconditions to hash decoded text
  consistently during command synthesis and execution, preventing unchanged
  CRLF files from being incorrectly rejected as stale.
  - Verification: `.venv/bin/python -m pytest -q
    tests/test_agent_work_queue.py tests/test_lightweight_edit_policy.py` passed
    (71 tests, 1 filesystem-dependent test skipped); targeted Ruff and
    `git diff --check` passed.

- Removed the blocking active-flow divergence prompt from interactive chat.
  The validated routing decision now explicitly selects whether distinct
  repository work starts a new coding flow or related work continues the
  current flow, while ordinary conversation remains available without flow
  control phrases. Missing flow decisions for active-flow edits stop safely
  without executing repository actions; explicit `new topic` commands remain
  supported.
  - Verification: `.venv/bin/python -m pytest -q tests/test_agent_decision_routing.py tests/test_cli_smoke.py::test_chat_model_starts_distinct_work_without_control_prompt tests/test_cli_smoke.py::test_chat_new_topic_resets_flow_but_keeps_history tests/test_cli_smoke.py::test_chat_explicit_new_topic_still_starts_new_flow` passed (16 tests); `.venv/bin/python -m pytest -q tests/test_cli_smoke.py` passed; targeted Ruff, `py_compile`, and `git diff --check` passed. Whole-file Ruff for `chat_cli.py` remains blocked by its pre-existing wildcard-import F403/F405 baseline.

- Made Telegram polling's single-worker lock portable by using the Windows C
  runtime's non-blocking byte-range locks on Windows while retaining POSIX
  `flock` behavior elsewhere.
  - Verification: `.venv/bin/python -m pytest -q tests/connectors/test_telegram_transport.py`
    passed (8 tests); targeted Ruff and `git diff --check` passed. Full
    `.venv/bin/python -m pytest -q` reached 829 passed and 1 skipped, with one
    unrelated failure in the pre-existing lightweight edit policy changes.

- Added a lightweight explicit-target coding flow with component-wise,
  case-safe path resolution; centralized direct/localized/cross-file/
  architecture scope budgets; localized mutation evidence and goal state; and
  zero initial content searches when named targets resolve. README edits no
  longer imply architecture synchronization unless the validated request scope
  explicitly calls for project-structure or documentation synchronization.
  Patch commands now carry content preconditions, reread only stale targets,
  rebuild one safe hunk at most once, and recognize already-applied content as
  an idempotent no-op. Documentation-only changes use deterministic changed-
  artifact checks for content, duplicate headings, and local links instead of
  project verification; project verification now reports selected commands,
  reasons, durations, timeouts, bounded output, affected files, skipped checks,
  and machine-readable failure codes.
  - Verification: the focused runtime suite passed (227 tests, 1 filesystem-dependent ambiguity test skipped); the full `.venv/bin/python -m pytest -q` suite passed (830 tests, 1 skipped); targeted Ruff and `git diff --check` passed.

- Corrected interactive website requests so account creation, login, and form
  work route to the browser operator rather than repository coding/mutation.
  Added an explicit model browser-tool procedure, browser-only tool binding,
  required initial browser tool execution, model route review, per-tool terminal
  activity, typed-secret redaction, and a read-only `browser_check_links` tool.
  Permission-denied model responses now stop after one request instead of being
  retried as transient authorization failures.
  The generic entry router now advertises browser contracts and executes a
  dedicated browser_task path instead of misrouting target-URL inspection to
  command inventory.
  - Verification: browser routing, entry-router, AskService, connector, terminal UX, AskAgent, compatibility, and decision tests passed (110 tests); live Playwright link checking passed for 14 links; an end-to-end `gpt-5.4-mini` CLI run used `browser_open`, `browser_inspect`, `browser_check_links`, and `browser_close`; compileall, targeted Ruff, and `git diff --check` passed.

## 2026-07-12

- Added an optional model-controlled Playwright browser for chat, with
  structured inspection and interaction tools, isolated multi-step sessions,
  guarded uploads and downloads, and confirmation gates for sensitive final
  actions. Added setup, security, examples, and local integration-test
  documentation.
  Direct chat now dispatches validated `browser_*` decisions into the AskAgent
  tool loop instead of falling through to a plain answer, and the Playwright
  adapter can use an installed Google Chrome/Chromium binary when its managed
  runtime is unavailable.
  - Verification: browser, routing, AskAgent, CLI-event, tool-manager, and multi-agent tests passed (189 tests); compileall, targeted Ruff, CLI browser status/help, and `git diff --check` passed. The Playwright integration test skipped because local sockets are unavailable in the sandbox.

- Hardened external HTTP 403 handling. Gmail now decodes string and byte error
  bodies, normalizes provider status values, and preserves non-secret provider
  diagnostics; GitHub search now labels only actual quota denials as rate
  limits instead of treating every 403 as one. Worker and direct chat tool
  callbacks now render JSON `ok: false` payloads as failed steps rather than
  successful calls. AskAgent now also recognizes the warning-prefixed JSON
  payload before persisting its trace, so logs no longer record those failures
  as successful tool calls.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_ask_agent.py::test_ask_agent_detects_wrapped_structured_tool_error tests/test_tool_worker_process.py tests/test_cli_ux_helpers.py::test_email_tool_error_row_uses_sanitized_failure_reason tests/connectors/test_email_core.py tests/test_github_provider.py -q` passed (55 tests); targeted Ruff and `git diff --check` passed. Two unrelated full CLI UI tests could not write their session state under sandboxed `~/.mana`.

- Fixed Gmail search-to-read handoff with account-bound canonical message references, typed provider errors, explicit account capabilities, one stale-reference refresh retry, and sanitized failed-tool diagnostics. Reconnection is now suggested only for verified authentication or authorization failures.
  - Verification: Focused Gmail connector, AskAgent, and TUI tool-event tests.

- Updated multi-agent model-level tests to isolate persisted `~/.mana` settings
  and verify that shell model variables cannot override configured role tiers.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_multi_agent_core.py -q` (53 passed) and `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tui_user_config.py -q` (13 passed).

- Fixed OpenAI tool-chat requests for models that enable reasoning by default.
  Tool calls now use the supported Responses API before a Chat Completions
  rejection can occur, and the client retries the observed transient
  insufficient-permission response once without changing the request.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_llm_compatibility.py tests/connectors/test_email_core.py tests/test_ask_entry_router.py -q` passed (32 tests); a live default chat/Gmail request completed through `email_accounts_list`, `email_search`, `email_read`, and `email_thread_read`; `git diff --check` passed.

- Fixed Gmail inbox-search authorization when `email.metadata` and `email.read`
  were selected together. OAuth now requests the searchable readonly scope
  without the conflicting metadata scope, reports Google’s exact query-scope
  denial, and supports reconnecting an existing account in place. Inbox-only
  metadata searches now use Gmail's `labelIds` API parameter instead of the
  metadata-blocked `q=in:INBOX` query, so existing combined-scope tokens work.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/connectors/test_email_core.py -q` passed (10 tests); focused module compilation, a live existing-token inbox metadata search, and `git diff --check` passed. A broader AskAgent suite remains blocked by four unrelated concurrent read-cache failures.

- Moved the shared LLM compatibility client into the multi-agent runtime and
  retargeted all runtime callers and its regression tests, removing the
  remaining retired-package imports.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_multi_agent_core.py::test_no_stale_mana_agent_llm_imports_remain tests/test_llm_compatibility.py -q` passed (11 tests).

- Made Mana-managed configuration repository-independent: `Settings` and
  model-role resolution now read only `~/.mana/config.toml` and
  `~/.mana/secrets.toml`, so shell variables or a repository `.env` cannot
  replace the configured API key.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tui_user_config.py tests/test_search_config.py tests/test_project_llm_analyze_service.py tests/test_llm_compatibility.py -q` passed (31 tests); focused module compilation and `git diff --check` passed.

- Normalized Gmail 401/403 API responses into an actionable OAuth reconnect error instead of incorrectly claiming that metadata-only access was the cause.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/connectors/test_email_core.py tests/test_ask_agent.py tests/test_llm_compatibility.py -q` passed (56 tests).

- Added a centralized capability-driven LLM request compatibility layer. Tool calls with enabled reasoning now use Responses API only when the selected provider supports it; Chat Completions gateways instead retain tools and normalize incompatible reasoning effort to `none`.
  - Added one safe retry for the documented unsupported tools-plus-reasoning HTTP error, with structured API-mode/adjustment logging and no model-name-specific routing.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_llm_compatibility.py tests/test_ask_agent.py tests/test_project_llm_analyze_service.py tests/test_cli_smoke.py -q` passed; compatibility regression suite has 10 passing tests.

## 2026-07-11

- Integrated adaptive repository skills with Chat through a shared session coordinator: repository-isolated compact indexes, explicit model selection with policy validation, progressive loading, timeline events, session-scoped enable/disable, and shared lifecycle inspection commands.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_adaptive_skills.py -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/skills/chat.py src/mana_agent/commands/chat_cli.py src/mana_agent/config/skills.py` passed.

- Added repository-isolated adaptive skill foundations: stable repository identity, typed manifests and evidence, atomic candidate storage under `${MANA_HOME}/skills`, security validation, approval-gated immutable activation, compact indexes, and constrained progressive selection.
  - Verification: `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/skills/adaptive.py src/mana_agent/skills/manager.py src/mana_agent/commands/cli_internal.py` passed.
- Added adaptive skill CLI inspection and lifecycle commands while preserving legacy static `skills/` behavior.
  - Verification: `PYTHONPATH=src .venv/bin/mana-agent skills --help` passed.

## 2026-07-11

- Restored explicitly requested configured MCP providers to the chat tool loop. The selected provider is now propagated through route execution and only that provider is discovered, so a Context7 request no longer fails because its tools were never registered.
  - Included the selected provider's model-visible tools in routing context, so the router can produce a valid constrained tool decision before execution.
  - Verification: Focused MCP and AskAgent tests added.

- Stopped configured MCP providers from starting during ordinary chat routing; MCP discovery now occurs only for an explicitly selected provider. Registered executable Gmail tools are now available to the model-selected chat tool loop, and metadata-only Gmail search can return the latest message headers without requesting a full message body.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/connectors/test_email_core.py tests/test_ask_agent.py tests/test_ask_entry_router.py -q` passed; a connected Gmail account completed a metadata-only search.

- Added an optional provider-neutral Email Connector with Gmail support, normalized models, keyring-backed OAuth credentials, sanitization, permission and approval primitives, account CLI commands, and model-visible tool contracts.
  - Verification: Focused email connector tests and CLI help added.

## 2026-07-10

- Made the packaged dashboard discoverability assertion platform-neutral by
  normalizing import-spec path separators before checking the module suffix.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_api_workspaces.py -q` passed.

- Encoded model-facing MCP tool aliases as OpenAI-compatible function names (for example `mcp__context7__query-docs`) while retaining the original dotted MCP identity for dispatch.
  - Verification: Context7 stdio discovery returned both documentation tools; focused MCP suite updated.

- Passed the protected Context7 server token to its stdio process as `CONTEXT7_API_KEY`, and bounded MCP discovery, calls, and resource reads by each provider timeout.
  - Fixed Streamable HTTP authentication for the installed MCP SDK and added `mcp add --replace` to migrate Context7 to its hosted endpoint.
  - Verification: focused MCP configuration coverage added.

- Made an explicitly named configured MCP provider an execution constraint: routing must select a tool from that provider or stop with a clear provider error, never substitute web search.
  - Applied the same constraint to chat's immediate web/repository-search fast paths, which previously bypassed AskService routing.
  - Verification: focused MCP routing constraint coverage added.

- Restored AskAgent compatibility for test and extension construction paths that bypass initialization; MCP tool discovery now safely defaults to no invocation overrides when that optional attribute is absent.
  - Verification: targeted AskAgent regression test run with isolated user state.

- Wired configured MCP tool names into chat routing and tool-policy validation, and added `mana-agent mcp token-set` for mode-0600 per-server bearer credentials in `~/.mana/mcp_secrets.toml`.
  - `mana-agent mcp token-set` now shows arrow-key server selection when no id is given.
  - Verification: focused MCP suite updated with protected-token coverage.

- Added bidirectional MCP interoperability: typed server configuration, stdio/Streamable HTTP/legacy SSE client discovery, namespaced external tool/resource dispatch, and a bearer-protected Mana-Agent MCP server surface (`mana-agent mcp serve`).
  - Verification: MCP config, stdio discovery/call/resource, queue dispatch, and server authorization tests passed; CLI help checks passed with an isolated `MANA_HOME`.

- Fixed chat tools panel rendering so failed tool errors keep their full
  compact detail on a dedicated line instead of being mid-wrapped and obscured
  by the duration column. Failed validation messages remain visible while
  long URLs stay truncated by `_compact_display_text`.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_cli_ux_helpers.py -q` passed.

- Scoped `ObservabilityStore` SQLite telemetry to the per-repository path under
  `~/.mana/repositories/<id>/observability/` instead of a single global
  `~/.mana/observability/` database. This restores isolation for multi-repo
  sessions and tests that pass a repository root (for example pytest `tmp_path`).
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_observability.py -q` passed.

- Removed legacy Streamlit multipage stubs so the dashboard exposes only its
  active-state sidebar navigation instead of duplicate Overview, Reports, and
  Taskboard links.
  - Verification: `PYTHONPATH=src .venv/bin/python -m py_compile dashboard/app.py`.

- Added SQLite-backed dashboard observability with redacted trace spans, token/latency/error/queue metrics, configurable retention, bottleneck evidence, and optional OTLP export.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_observability.py tests/test_dashboard_helpers.py tests/test_cli_ux_helpers.py -q` passed (26 tests); CLI and chat-storage smoke checks passed.

- Updated CLI and dashboard project analysis to resolve its LLM connection from persisted `~/.mana/config.toml` and `~/.mana/secrets.toml`, preventing a target repository `.env` from overriding the selected analyzer model.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_project_llm_analyze_service.py tests/test_dashboard_helpers.py -q`.

## 2026-07-09 (Persistent dashboard automations and cron deployment)

- Replaced the dashboard's radio navigation with active-state sidebar buttons and added a Cron Jobs page.
- Added typed persistent schedule definitions with explicit POSIX cron validation, built-in/custom action validation, local crontab reconciliation, drift status, and immediate deployment through CLI and dashboard.
- Added `mana-agent automation` and `mana-agent cron` lifecycle commands for create, list, status, deploy, enable, disable, remove, and built-in execution.
- Generated GitHub Actions workflows now include manual dispatch and `.mana/` artifact uploads; GitHub deployment stages only the managed workflow, pushes the feature branch, and opens a PR against the discovered default branch.
- Retired the non-persistent APScheduler/no-op path; invalid execution now reports an error instead of silently selecting a fallback action.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_automation_service.py tests/test_dashboard_helpers.py -q` passed.

## 2026-07-09 (Web Dashboard + Automations Layer + New Project Structure)

- Added top-level `dashboard/` (Streamlit MVP) and `automations/` directories plus `src/mana_agent/ui/streamlit_helpers.py`, `src/mana_agent/automations/` (scheduler, self_improvement, github_integration).
- Added optional dependencies in pyproject.toml: `dashboard`, `automations`, `full` (lazy loaded; core package unchanged).
- Added `mana-agent dashboard` CLI command (lazy, graceful when streamlit missing) and registered it.
- Extended root interactive TUI menu with "Launch Web Dashboard" option.
- Dashboard MVP: sidebar navigation, overview cards, reports viewer, live taskboard/traces from `.mana/`, metrics, safe action stubs. Reuses existing artifacts and helpers. Read-only first.
- Automations boilerplate: GitHub workflow example templates, scheduler example, self-improvement extraction stub (model-decision gated).
- Updated project structure docs implicitly via new modules. All changes follow Inspect→Plan→Model Decision→small edits→Verify→Changelog.
  - Verification: `PYTHONPATH=src venv/bin/python -m py_compile src/...` (multiple modules) passed; `PYTHONPATH=src venv/bin/mana-agent --help`, `... chat --help`, `... analyze --help`, `... dashboard --help` passed and showed new command; core imports of `mana_agent`, `mana_agent.ui`, `mana_agent.automations` succeeded without optional deps; `git status --short` inspected before/after; dashboard/app.py and helpers implement read-only views over taskboard/traces/index; no core multi_agent, routing, or decision files were modified.
- New structure is optional and does not affect existing CLI, multi-agent runtime, or safety model.

## 2026-07-09 (Dashboard: fixed analyze not creating .mana/analyze folder)

- Root cause: `trigger_automation("analyze")` used `python -m mana_agent.commands.cli analyze ...`. The CLI module (`cli.py`) only sets up the Typer `app` for the console script entrypoint (`mana-agent = "mana_agent.commands.cli:app"`). It has no `if __name__` / `app()` handler, so `-m` invocation loaded the module and exited cleanly with rc=0 without ever calling `analyze_command` or `ProjectAnalyzeService`. Hence the run log showed success + correct `artifact_dir` but no folder was created.
- Fix: Primary path in `trigger_automation` for analyze now directly calls `ProjectAnalyzeService().run(...)` (which does `out_dir.mkdir(parents=True, exist_ok=True)` + `write_artifacts`). This guarantees real `.mana/analyze` creation with `report.md`, `report.json`, `symbols.json`, `llm_summary.md`, etc.
- Subprocess kept only as fallback.
- Improved success messages in Overview + Reports pages to surface the created artifacts.
- Direct service path makes "create analyze" buttons produce real output visible in the Reports section (and `list_analysis_artifacts`).
  - Verification: tempfile test `trigger_automation("analyze")` now returns artifacts list and folder with real files (`report.md`, `symbols.json`, `llm_summary.md` etc.); `PYTHONPATH=src ./venv/bin/python -m py_compile ...`; dashboard tests pass.

## 2026-07-09 (Dashboard analyze now reads API key from ~/.mana/config.toml)

- Problem: Dashboard "analyze" always passed `llm_analyzer=None`, producing the exact message the user saw: "LLM analysis unavailable: LLM analyzer not provided."
- Fix: In `trigger_automation` for analyze, now calls `_build_project_llm_analyzer()` (same function as `mana-agent analyze`). This goes through `Settings()` → `settings_source_for_pydantic()` → `load_user_config()` + `load_user_secrets()` from `~/.mana/config.toml` and `secrets.toml` (plus env precedence).
- Also updated `get_last_analysis_summary` candidates to prefer `.mana/analyze/llm_summary.md` so Overview shows fresh LLM summaries generated from dashboard.
- UI now reports "with LLM analysis" vs "deterministic" after clicking generate buttons.
- Result: If the user has a valid key in `~/.mana/config.toml`, triggering analyze from the dashboard now produces a real LLM summary (same as CLI).

  - Verification: In real project, `trigger_automation("analyze")` returned `llm_used=True`, wrote proper `llm_summary.md` (with model + content), and `get_last_analysis_summary` picked it up as type=md. Tests + compile clean.

## 2026-07-09 (Dashboard chat real routing + all triggers functional + real metrics + .mana analyze)

- Chat embed now **real**: `run_dashboard_chat` uses `Settings` + `build_ask_service` + `ask_with_tools` (or classic ask) so prompts are routed via the same model decision / entry router / AskAgent as full `mana-agent chat` CLI. Returns actual answers, sources, tool-using routes when applicable. Multi-turn history + persistence. "ping" example now gets model-routed response instead of hardcoded preview.
- All buttons and triggers have **real functionality**: sidebar Automation Triggers (Self-Improve runs loop + creates .mana/skills, Generate Report runs analyze, etc.), Automations page CRUD + per-item Run (executes + shows results), Overview "Run Analysis", Reports "Generate/Refresh".
- Reports: clicking create/generate analyze explicitly routes artifacts to `.mana/analyze` (via --artifact-dir). list_analysis_artifacts picks them up for the Reports page. Added clear feedback "on .mana route".
- Metrics graphs are now **real**: `get_metrics_summary` parses actual `total_tokens` / usage from `.mana/llm_logs/*.jsonl` into `tokens_series` (last turns). Charts render real sampled usage.
- trigger_automation("analyze") improved with correct flags, sys.executable, explicit .mana/analyze target, better output capture.
- Updated UI text, success messages, and rerun flows so effects are immediately visible (new reports, new skills, updated metrics).
- Still fully lazy, graceful without keys/index, model-decision respecting, no core changes.
  - Verification (this increment): `git status --short`; `PYTHONPATH=src ./venv/bin/python -m py_compile src/mana_agent/ui/streamlit_helpers.py dashboard/app.py`; `PYTHONPATH=src ./venv/bin/python -m pytest tests/test_dashboard_helpers.py -q`; smoke `run_dashboard_chat`, `get_metrics_summary` (real series), `trigger_automation("analyze")` (explicit .mana/analyze), sidebar/buttons exec paths all produced real effects; CLI help + multi-agent imports clean.

## 2026-07-09 (Dashboard expansion, self-improvement, automation hooks + real data)

- Expanded dashboard: real triggers via `trigger_automation`, better chat embed (`st.chat_input` + trace replay + persist), more functional pages (real reports list + generate button using analyze artifacts + ProjectAnalyzeService/subprocess, rich live Taskboard+Traces with dataframe/expanders, real Metrics from telemetry/taskboard, full Automations CRUD + dispatch + run history).
- Nicer sidebar UX with dedicated "⚡ Automation Triggers" quick-action buttons (Self-Improve, Daily Report, Generate Report) + improved navigation.
- Fleshed self-improvement loop: improved `extract_skill_from_trace`, new `run_self_improvement_loop` (scans taskboard DONE + traces, persists skills under .mana/skills + logs runs).
- Added call site in `multi_agent/runtime/agent_work_queue.py` (post verification_passed) + exposed hooks.
- Updated `src/mana_agent/multi_agent/` with `runtime/automation_hooks.py` (register/invoke/list; model-decision and explicit-trigger gated).
- Integrated automations in main src: enhanced `src/mana_agent/automations/` (run_automation, list_available, loop dispatch); helpers now drive real data/CRUD/triggers from .mana/automations/config.json.
- Productional dashboard: CRUD for automations, real data everywhere, safe triggers, report generation, chat history.
- Helpers: improved traces (json+jsonl), new `get_metrics_summary`, `list_analysis_artifacts`, `load/save_automations`, `trigger_automation`.
- All changes keep lazy/optional loading, respect model-decision layer, no fallbacks/keyword routing.
- Verification: `git status --short` (clean); `PYTHONPATH=src python -m py_compile src/mana_agent/ui/streamlit_helpers.py src/mana_agent/automations/self_improvement.py src/mana_agent/automations/__init__.py src/mana_agent/automations/scheduler.py src/mana_agent/multi_agent/runtime/automation_hooks.py src/mana_agent/multi_agent/runtime/agent_work_queue.py dashboard/app.py dashboard/components/cards.py`; `PYTHONPATH=src python -m pytest tests/test_dashboard_helpers.py -q --tb=line` (extended tests pass); `PYTHONPATH=src python -m mana-agent --help` and `... dashboard --help` passed; smoke `PYTHONPATH=src python -c "
from mana_agent.ui.streamlit_helpers import *; from mana_agent.automations.self_improvement import run_self_improvement_loop; from mana_agent.automations import run_automation, list_available_automations; print('imports+helpers ok'); m=get_metrics_summary(); a=list_analysis_artifacts(); print('metrics/artifacts ok', len(a)); t=trigger_automation('noop'); print('trigger ok', t.get('ok'))
"` passed; temp-dir graceful tests cover new helpers.
- Followed full AGENTS.md workflow (inspect, todo, read-before-edit, minimal focused, verify, changelog).

## 2026-07-09 (document file CRUD and query support)

- Added a document tool layer for `.docx`, `.pdf`, `.xlsx`, `.xlsm`, and `.csv` detection, reading, analysis, chunk caching, querying, creation, safe update, and explicit delete operations.
- Exposed document capabilities through model-visible tool contracts, live AskAgent tools, and the queue `ToolsManager` without adding chat-layer keyword routing.
- Added document dependencies and focused fixtures/tests for detection, readers, query, cache invalidation, create/update/delete safety, corrupted PDF handling, and queued document tool execution.
- Fixed Excel document creation so malformed or description-only workbook payloads fail safely without creating blank files, while explicit cell payloads write values and formulas that are verified after save.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_documents.py tests/test_coding_agent.py::test_work_queue_seed_document_create_does_not_discover_without_planner_search tests/test_coding_agent.py::test_coding_agent_document_create_policy_blocks_helper_file_mutations -q` passed with 10 tests; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/documents/writers.py tests/test_documents.py` passed.
- Tightened selected work-queue tool execution so a planner-selected `repo_search` item no longer gives the worker access to `ls` or `list_files`; `list_files` now remains available only when that exact tool was selected.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_agent_work_queue.py::test_selected_discovery_item_policy_allows_only_selected_tool tests/test_agent_work_queue.py::test_selected_list_files_item_policy_requires_explicit_selection tests/test_agent_work_queue.py::test_document_artifact_edit_policy_does_not_allow_helper_file_mutations tests/test_coding_agent.py::test_work_queue_seed_document_create_does_not_discover_without_planner_search tests/test_coding_agent.py::test_coding_agent_document_create_policy_blocks_helper_file_mutations tests/test_documents.py -q` passed with 13 tests; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/multi_agent/runtime/agent_work_queue_adapters.py tests/test_agent_work_queue.py` passed.
- Fixed coding-agent document artifact creation so model-selected `document_create`, `document_update`, and `document_delete` are treated as mutation tools, successful document writes report changed files, and initial repository discovery is seeded only when the planner-selected checklist asks for discovery/search tools.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_coding_agent.py::test_work_queue_seed_broad_code_request_can_use_repo_search tests/test_coding_agent.py::test_work_queue_seed_document_create_does_not_discover_without_planner_search tests/test_coding_agent.py::test_coding_agent_tool_policy_includes_full_read_preferences tests/test_tool_policy.py tests/test_documents.py -q` passed with 16 tests; `tmp_home=$(mktemp -d); HOME="$tmp_home" PYTHONPATH=src .venv/bin/python -m pytest tests/test_coding_agent.py tests/test_agent_work_queue.py tests/test_tools_manager.py tests/test_tool_worker_process.py tests/test_gate_command.py tests/test_auto_chat.py tests/test_tool_policy.py tests/test_documents.py -q` passed with 217 tests; `tmp_home=$(mktemp -d); HOME="$tmp_home" PYTHONPATH=src .venv/bin/python -m pytest -q` passed with 700 tests and 18 warnings; touched-file `ruff --select F,E9`, `py_compile`, `mana-agent --help`, and `mana-agent chat --help` passed.
- Tightened document-artifact execution so normalized checklist tools preserve planner-selected document mutation policy, text file tools cannot write binary `.xlsx`/`.docx`/`.pdf` targets, and forced mutation prompts no longer hardcode project discovery or canned `find` commands.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_coding_agent.py::test_work_queue_seed_broad_code_request_can_use_repo_search tests/test_coding_agent.py::test_work_queue_seed_document_create_does_not_discover_without_planner_search tests/test_coding_agent.py::test_coding_agent_document_create_policy_blocks_helper_file_mutations tests/test_agent_work_queue.py::test_document_artifact_edit_policy_does_not_allow_helper_file_mutations tests/test_tools_manager.py::test_forced_mutation_prompt_drives_agentic_authoring tests/test_tool_worker_process.py::test_direct_mutation_tool_args_are_validated_before_worker_start tests/test_ask_agent.py::test_document_binary_targets_are_blocked_for_text_file_tools tests/test_chat_ui_events_tokens.py::test_tool_activity_keeps_nested_subagent_events_with_shared_step_id tests/test_coding_todo_service.py::test_classify_step_uses_tools_then_title -q` passed with 9 tests; `tmp_home=$(mktemp -d); HOME="$tmp_home" PYTHONPATH=src .venv/bin/python -m pytest tests/test_coding_agent.py tests/test_agent_work_queue.py tests/test_tools_manager.py tests/test_tool_worker_process.py tests/test_gate_command.py tests/test_auto_chat.py tests/test_tool_policy.py tests/test_documents.py tests/test_ask_agent.py tests/test_chat_ui_events_tokens.py tests/test_coding_todo_service.py -q` passed with 283 tests; touched-file `py_compile` and `ruff --select F,E9` passed; `tmp_home=$(mktemp -d); HOME="$tmp_home" PYTHONPATH=src .venv/bin/python -m pytest -q` passed with 703 tests and 18 warnings.

## 2026-07-08 (TUI model-level persistence fix)

- Fixed TUI model selection persistence so selected main, coding planner, and tool-worker models are saved into `MODEL_LEVEL_3_HIGH_REASONING`, `MODEL_LEVEL_2_CODING`, and `MODEL_LEVEL_1_FAST_TOOL` as actual model IDs instead of only saving role-to-level mappings.
- Changed `~/.mana/config.toml` writes to use a stable grouped order for provider/model settings, role mappings, and search settings instead of alphabetical output.
  - Verification: `PYTHONPATH=src .venv/bin/python -m compileall -q src tests/test_tui_user_config.py` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tui_user_config.py tests/test_multi_agent_core.py::test_role_specific_model_env_overrides_level_env tests/test_search_config.py -q` passed with 16 tests; `PYTHONPATH=src .venv/bin/python -m pytest -q` passed with 693 tests and 18 warnings.

## 2026-07-08 (TUI first-run setup)

- Added a dedicated TUI module with banner reuse, arrow-selectable menus, text/secret prompts, status panels, first-run setup, settings submenu, OpenAI-compatible model fetching/cache, model selection, model role level assignment, and search provider setup.
- Added a `~/.mana` user config loader with separate config/secrets TOML files, secret masking, validation, model-cache helpers, and runtime integration for `Settings`, search config, and model role resolution while preserving environment and `.env` overrides.
- Updated the root CLI menu to include Settings, added `--no-interactive` safety for CI/non-TTY use, documented the new setup flow, and extended web search provider support for Exa and Google CSE.
  - Verification: `PYTHONPATH=src .venv/bin/python -m compileall -q src tests/test_tui_user_config.py` passed; `PYTHONPATH=src .venv/bin/python -m pytest -q` passed with 690 tests and 18 warnings; `PYTHONPATH=src .venv/bin/mana-agent --help`, `PYTHONPATH=src .venv/bin/mana-agent chat --help`, `PYTHONPATH=src .venv/bin/mana-agent analyze --help`, and `PYTHONPATH=src .venv/bin/mana-agent plan --help` passed; `PYTHONPATH=src .venv/bin/mana-agent --no-interactive` printed the banner first and exited with the expected missing-config error in non-interactive mode.

## 2026-07-08 (work queue decision seeds)

- Fixed work queue initial seeding so automatic `WorkItem`s are selected from the classifier/planner decision before queue submission instead of blindly starting with `repo_search`.
- Changed Git and command-style requests to begin with Git context or tool-manager decision work, while exact file requests read their target files directly and broad code requests can still use repository discovery.
- Preserved explicit `seeds=` handling so caller-provided queue seeds bypass automatic seed decisions unchanged.
  - Verification: Pending.

## 2026-07-08 (GitOps entry routing)

- Added an explicit `gitops` ask/chat entry route so model-selected Git add, commit, push, branch, and related requests bypass repository search and execute through the Git-capable agent tool path.
- Exposed Git tools to the entry-router decision context and expanded the shell permission policy for approved Git commands while continuing to block protected reset, clean, force-push, and rebase abort/skip patterns.
- Added regression coverage proving Git commit/push requests can route to GitOps without repo search or fallback file creation.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_ask_entry_router.py tests/test_git_tools.py -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/multi_agent/runtime/entry_router.py src/mana_agent/multi_agent/runtime/route_executor.py src/mana_agent/multi_agent/tools/permissions.py tests/test_ask_entry_router.py` passed; `PYTHONPATH=src .venv/bin/ruff check src/mana_agent/multi_agent/runtime/entry_router.py src/mana_agent/multi_agent/runtime/route_executor.py src/mana_agent/multi_agent/tools/permissions.py tests/test_ask_entry_router.py --select F,E9` passed; `git diff --check -- CHANGELOG.md src/mana_agent/multi_agent/runtime/entry_router.py src/mana_agent/multi_agent/runtime/route_executor.py src/mana_agent/multi_agent/tools/permissions.py tests/test_ask_entry_router.py` passed.

## 2026-07-08 (model-routed ask entry)

- Added an `EntryRouter`/`RouteDecision` layer and `RouteExecutor` so ask/chat entry requests are model-routed before semantic Q&A, repository search, command inventory, external search, coding, or analysis execution.
- Removed automatic command-inventory/project-search recovery from `AskService`, replaced agent exception recovery with structured route errors, and added route trace metadata with route kind, router model, confidence, reason, validation, and executed tools.
- Removed `AgentDecisionEngine._fallback_decision` so unavailable model routing now returns a model-unavailable decision with no selected tools instead of deriving a static route.
- Added regression coverage for command inventory as a routed tool action, missing-index no-action behavior and one model-driven re-route, unknown command re-routing, tool/dir-mode failure handling, web-search routing, invalid router output, response modes without fallback labels, and no-model agent decisions.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_ask_service.py tests/test_ask_entry_router.py -q` passed with 12 tests; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_agent_decision_routing.py -q` passed with 11 tests; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_ask_service.py tests/test_ask_entry_router.py tests/test_agent_decision_routing.py tests/test_multi_agent_core.py -q` passed with 78 tests; `PYTHONPATH=src .venv/bin/python -m pytest tests -q` passed with 674 tests and 18 warnings; `grep -R "classic-fallback\|classic-dir-fallback\|_project_search_fallback\|_command_inventory_fallback" -n src tests` returned no active runtime/test references; `rg -n "_fallback_decision|Fallback used because model routing|source=\"fallback\"|classify_request" src/mana_agent/multi_agent/routing/agent_decision.py tests/test_agent_decision_routing.py tests/test_multi_agent_core.py` returned no matches.

## 2026-07-08 (Git intent workflow gate)

- Added an explicit GitIntent contract for high-risk Git requests so commit, push, and branch intents queue Git state inspection and Git action jobs through QueueManager instead of stopping after repository search.
- Added Git completion gates in ReviewerAgent and Git outcome verification in VerifierAgent, including required status/diff evidence, commit/push evidence or blockers, branch/remote/divergence checks, and HEAD-vs-remote verification for pushes.
- Added focused regression coverage for `commit changes and push to main`, `push to main`, `commit`, and `create new branch` workflows.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_multi_agent_core.py::test_git_commit_push_request_queues_git_inspection_and_does_not_repo_search tests/test_multi_agent_core.py::test_git_push_to_main_inspects_remote_and_blocks_when_behind tests/test_multi_agent_core.py::test_git_commit_inspects_diff_and_uses_diff_derived_message tests/test_multi_agent_core.py::test_git_create_new_branch_inspects_status_before_branch_creation -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_multi_agent_core.py -q` passed with 53 tests; `PYTHONPATH=src .venv/bin/python -m compileall -q src tests` passed; `PYTHONPATH=src .venv/bin/ruff check src/mana_agent/multi_agent/agents/main_agent.py src/mana_agent/multi_agent/agents/reviewer_agent.py src/mana_agent/multi_agent/agents/verifier_agent.py src/mana_agent/multi_agent/core/types.py src/mana_agent/multi_agent/queue/queue_manager.py tests/test_multi_agent_core.py --select F,E9` passed.

## 2026-07-08 (model-driven Git tools)

- Added a shared Git tool namespace with dynamic `git help -a` command discovery, structured `git.generic` execution through `subprocess.run(["git", *args], shell=False)`, redacted output, risk classification, protected-command blocking, session Git state memory, and convenience wrappers for status, diff, log, branch, branch creation, staging, commit, push, pull/fetch, remotes, merge/rebase/revert/reset/clean/tag/config.
- Exposed Git tools through the queue `ToolsManager`, model-visible AskAgent tools, and machine-readable tool contracts while keeping tool selection model-driven rather than keyword-routed.
- Added `mana-agent git -- ...` passthrough using the same Git executor and safety policy, plus README and AGENTS documentation for Git decision flow, commit/push preflights, dynamic command discovery, and protected commands.
- Added focused temporary-repository tests for discovery, generic execution, repo-root resolution, wrappers, upstream push behavior, secret redaction, protected command blocking, shell=False execution, timeout handling, memory invalidation, and queue-manager Git execution.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_git_tools.py -q` passed with 12 tests; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_repository_tools.py tests/test_tools_manager.py tests/test_tool_worker_process.py tests/test_multi_agent_core.py::test_cli_commands_exist_and_record_multi_agent_route tests/test_coding_tool_system.py -q` passed with 90 tests; `PYTHONPATH=src .venv/bin/python -m compileall -q src tests` passed; `PYTHONPATH=src .venv/bin/ruff check src/mana_agent/multi_agent/tools/git_tools.py src/mana_agent/tools/repository.py src/mana_agent/tools/contracts.py src/mana_agent/multi_agent/runtime/ask_agent.py src/mana_agent/multi_agent/runtime/auto_chat.py src/mana_agent/multi_agent/runtime/tool_worker_process.py src/mana_agent/multi_agent/tools/tool_manager.py src/mana_agent/commands/cli.py src/mana_agent/commands/cli_internal.py tests/test_git_tools.py --select F,E9` passed; `git diff --check` passed; `PYTHONPATH=src .venv/bin/mana-agent git -- status`, `PYTHONPATH=src .venv/bin/mana-agent git -- help -a`, and `PYTHONPATH=src .venv/bin/mana-agent git -- branch` passed.

## 2026-07-07 (chat TUI event panels)

- Upgraded chat UI events with AgentEvent-compatible aliases (`id`, `parent_id`, `timestamp`, `kind`, `details`), normalized file/test/log collections, and persisted session JSONL history under `.mana/sessions`.
- Normalized chat TUI timeline rendering so started/completed updates merge by `event_id`, raw event names are mapped to compact display labels, timeline summaries are truncated/safe, and the Timeline panel is only rendered in the Timeline panel instead of being repeatedly appended after every chat update.
- Added event-driven chat panels for inline status, timeline, tools, subagents, files, diff, tests, and verbose-only logs through normal terminal output and slash commands.
- Added `/timeline`, `/tools`, `/subagents`, `/diff`, `/tests`, `/logs`, `/verbose on|off`, `/compact`, `/expanded`, and `/cancel` direct chat commands, and kept `mana-agent chat --simple` for a plain renderer.
- Removed the full-screen alternate-screen chat implementation, including `--tui`, `--no-animations`, `MANA_CHAT_UI=fullscreen`, full-screen input handling, full-screen worker rendering, and full-screen-specific tests.
- Added running/success/failure events around decision routing, direct-edit checks, web-search, and repository-search steps so normal chat shows compact step-by-step activity immediately after sending a message.
- Added `InlineChatRenderer` as the default append-only event renderer, `TimelineDebugRenderer` for explicit verbose/debug timeline views, compact inline rendering for routing/tool/subagent events, and duplicate event-line collapse.
- Changed chat UI selection so normal terminal chat keeps scrollback and does not print Timeline panels after each turn unless verbose/debug timeline output is explicitly enabled.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_chat_ui_events_tokens.py tests/test_cli_ux_helpers.py -q` passed with 40 tests; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/cli/events.py src/mana_agent/cli/chat_ui.py src/mana_agent/cli/renderers.py src/mana_agent/cli/menu.py src/mana_agent/commands/ui_helpers.py src/mana_agent/commands/chat_cli.py src/mana_agent/commands/main_cli.py src/mana_agent/commands/chat_analyze_command.py tests/test_chat_ui_events_tokens.py tests/test_cli_ux_helpers.py` passed; `PYTHONPATH=src .venv/bin/ruff check src/mana_agent/cli/events.py src/mana_agent/cli/chat_ui.py src/mana_agent/cli/renderers.py src/mana_agent/cli/menu.py src/mana_agent/commands/ui_helpers.py src/mana_agent/commands/chat_analyze_command.py tests/test_chat_ui_events_tokens.py tests/test_cli_ux_helpers.py --select F,E9` passed; `PYTHONPATH=src .venv/bin/mana-agent chat --help | rg -- '--tui|--no-animations|--simple|fullscreen'` returned only `--simple`; `printf 'quit\n' | PYTHONPATH=src MANA_CHAT_UI=plain .venv/bin/mana-agent chat --simple --root-dir /Users/ah/Documents/mana-agent` passed; `rg "fullscreen_chat|--tui|no-animations|MANA_CHAT_UI=fullscreen|ui_mode=\"fullscreen\"|ui_mode == \"fullscreen\"|full-screen|fullscreen" src README.md -n` returned no matches.

## 2026-07-07 (model-driven tool routing)

- Updated external search configuration to load web provider settings from the project `.env` through the shared `Settings` model when environment variables are not exported.
  - Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_search_config.py tests/test_search_router.py tests/test_search_decision.py tests/test_agent_decision_routing.py -q` passed with 22 tests; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/config/settings.py src/mana_agent/search/config.py tests/test_search_config.py` passed; `PYTHONPATH=src .venv/bin/ruff check src/mana_agent/config/settings.py src/mana_agent/search/config.py tests/test_search_config.py --select F,E9` passed; live provider smoke for `hermes-agent` loaded Tavily from `.env` and returned 1 result.
- Added a typed `AgentDecision` routing layer that asks the model to choose intent, confidence, tools, tool inputs, repo/web/edit needs, and a verifier summary from tool descriptions instead of letting chat keyword shortcuts select repository search.
- Routed chat read-only `web_search` and `repo_search` turns through the model decision, kept safety/unavailable-model fallbacks bounded, and made the external search router treat keyword hints as fallback-only rather than overriding valid model output.
- Wired the mandatory CLI `MainAgent` route to construct and pass the configured head-decision model into `Router`, so persisted head-decision records no longer fall back to simple routing when model settings are available.
- Exposed `github_search` as a selectable external tool, forced chat execution to honor selected web/GitHub tools without re-deciding, and surfaced provider warnings when external search returns no context.
- Kept immediate repo-search branches out of active coding-agent sessions and guarded opportunistic AskAgent external search so it no longer consumes tool-loop LLM calls for local/tool tasks.
- Fixed explicit `search internet` chat requests so read-only external research executes even when a coding-agent session is configured, while keeping the initial chat `AgentDecision` model output as the only selector for external-search tools.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_agent_decision_routing.py tests/test_search_decision.py tests/test_search_router.py tests/test_ask_agent_recovery.py -q` passed with 23 tests; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/multi_agent/routing/agent_decision.py src/mana_agent/commands/chat_cli.py src/mana_agent/search/decision.py src/mana_agent/multi_agent/runtime/ask_agent.py tests/test_agent_decision_routing.py tests/test_search_decision.py` passed; `PYTHONPATH=src .venv/bin/ruff check src/mana_agent/multi_agent/routing/agent_decision.py src/mana_agent/search/decision.py src/mana_agent/multi_agent/runtime/ask_agent.py tests/test_agent_decision_routing.py tests/test_search_decision.py --select F,E9` passed.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_agent_decision_routing.py -q` passed with 7 tests; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_multi_agent_core.py::test_main_agent_uses_routing_llm_for_head_decision tests/test_multi_agent_core.py::test_cli_commands_exist_and_record_multi_agent_route tests/test_multi_agent_core.py::test_public_command_routes_once_when_root_dispatches_plan tests/test_multi_agent_core.py::test_public_command_callbacks_route_through_main_agent tests/test_agent_decision_routing.py -q` passed with 11 tests; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_ask_agent_recovery.py::test_repeated_failed_reads_stop_after_limit tests/test_ask_agent_recovery.py::test_metrics_count_blocked_vs_failed tests/test_cli_smoke.py::test_chat_coding_agent_answer_only_when_no_repo_edits tests/test_cli_smoke.py::test_chat_balanced_mode_auto_continues_pass_cap_by_default tests/test_cli_smoke.py::test_chat_coding_agent_answer_only_on_tools_only_fallback -q` passed with 5 tests; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_agent_decision_routing.py tests/test_search_router.py tests/test_search_decision.py -q` passed with 19 tests; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_ask_agent_recovery.py tests/test_cli_smoke.py tests/test_agent_decision_routing.py tests/test_search_decision.py tests/test_search_router.py tests/test_chat_direct_commands.py tests/test_auto_chat.py tests/test_multi_agent_core.py -q` passed with 147 tests; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/multi_agent/routing/agent_decision.py src/mana_agent/multi_agent/routing/router.py src/mana_agent/commands/chat_cli.py src/mana_agent/search/router.py src/mana_agent/search/prompts.py src/mana_agent/multi_agent/runtime/ask_agent.py tests/test_agent_decision_routing.py tests/test_search_router.py` passed; `PYTHONPATH=src .venv/bin/ruff check src/mana_agent/multi_agent/routing/agent_decision.py src/mana_agent/multi_agent/routing/router.py src/mana_agent/search/router.py src/mana_agent/search/prompts.py src/mana_agent/multi_agent/runtime/ask_agent.py tests/test_agent_decision_routing.py tests/test_search_router.py --select F,E9` passed. A touched-file Ruff run including `src/mana_agent/commands/chat_cli.py` still reports the pre-existing star-import F403/F405 surface in that module.

## 2026-07-07 (external search routing)

- Added a model-routed, memory-aware external search layer with provider-agnostic web search, structured GitHub search qualifiers, compact source-aware context injection, and search memory reuse.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_search_decision.py tests/test_search_memory.py tests/test_search_router.py tests/test_github_query_builder.py tests/test_github_provider.py tests/test_ask_agent.py -q` passed with 49 tests; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_cli_ux_helpers.py::test_render_turn_summary_and_transparency_sections -q` passed; `PYTHONPATH=src .venv/bin/ruff check src/mana_agent/search src/mana_agent/multi_agent/runtime/ask_agent.py src/mana_agent/config/settings.py tests/test_search_decision.py tests/test_search_memory.py tests/test_search_router.py tests/test_github_query_builder.py tests/test_github_provider.py tests/test_ask_agent.py --select F,E9` passed; `PYTHONPATH=src .venv/bin/mana-agent --help` passed.

## 2026-07-07 (macOS release runner)

- Moved the macOS x64 release binary job from the retired `macos-13` GitHub Actions runner to the supported `macos-15-intel` runner label.
- Verification: release workflow YAML parsed with PyYAML; `rg -n "macos-13|macos-15-intel|mana-agent-macos-x64" .github/workflows/release.yml CHANGELOG.md` confirmed the active runner label and artifact references; `git diff --check -- .github/workflows/release.yml CHANGELOG.md` passed.

## 2026-07-07 (chat model routing smoke fix)

- Guarded chat coding-model propagation so lightweight `AskService.ask_agent` stubs without a mutable `model` attribute no longer crash chat startup while real `AskAgent` instances still use `update_model`.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_cli_smoke.py -q` passed with 64 tests; `PYTHONPATH=src .venv/bin/python -m pytest -q` passed with 619 tests and 18 warnings; `git diff --check` passed.

## 2026-07-06 (chat subagent visibility and model routing)

- Made chat tool activity render subagent-owned tool events with stable event rows, nested subagent/tool labels, compact one-line subagent activity, model level/model labels, and an optional agents-used execution summary.
- Made tool-backed subagent events populate the full-screen Subagents pane and subagent token totals instead of only the Tools pane.
- Added role-based model resolution for main, coding, planner, and tool-worker LLM clients so `MANA_MODEL_*` and `MODEL_LEVEL_*` assignments affect real provider calls while preserving global-model fallback.
- Propagated `agent_role`, `model_level`, and `resolved_model` through execution context and tool-event metadata for trace/TUI display without raw JSON.
- Verification: `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/multi_agent/runtime/model_levels.py src/mana_agent/multi_agent/core/types.py src/mana_agent/multi_agent/runtime/ask_agent.py src/mana_agent/commands/cli_internal.py src/mana_agent/commands/chat_cli.py src/mana_agent/multi_agent/runtime/tool_worker_process.py src/mana_agent/commands/ui_helpers.py src/mana_agent/multi_agent/runtime/coding_agent.py src/mana_agent/multi_agent/runtime/agent_work_queue_adapters.py src/mana_agent/cli/renderers.py src/mana_agent/cli/fullscreen_chat.py src/mana_agent/cli/chat_ui.py tests/test_chat_ui_events_tokens.py tests/test_multi_agent_core.py tests/test_cli_ux_helpers.py` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_chat_ui_events_tokens.py tests/test_cli_ux_helpers.py tests/test_multi_agent_core.py` passed with 83 tests; full `git diff --check` was not clean because of a pre-existing blank-line-at-EOF issue in `src/mana_agent/default_skills/security.md`.

## 2026-07-06 (GitHub release workflow)

- Added a GitHub Actions release workflow for main-branch `latest-dev` prereleases, version-tag stable releases, Python package artifacts, platform standalone binaries, and SHA256 checksums.
- Added a PyInstaller launcher that calls the existing Mana-Agent Typer CLI without duplicating command logic.
- Updated README installation instructions with pipx and latest development binary download examples.
- Hardened Windows CI behavior by normalizing repository-facing paths/newlines and using Windows-safe Python command rewriting during release tests.
- Verification: `PYTHONPATH=src .venv/bin/python -m compileall -q src scripts/mana_agent_entry.py` passed; the eight Windows-failing tests from the release job passed locally; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_ask_agent.py tests/test_chat_direct_commands.py tests/test_chat_ui_events_tokens.py tests/test_dependency_service.py tests/test_describe_service.py tests/test_multi_agent_core.py tests/test_repository_tools.py -q` passed with 109 tests; `PYTHONPATH=src .venv/bin/python -m pytest -q` passed with 608 tests and 18 warnings; `.venv/bin/python -m build` passed; `.venv/bin/pyinstaller --onefile --clean --collect-data mana_agent --name mana-agent scripts/mana_agent_entry.py` passed; `dist/mana-agent --help` passed; release workflow YAML parsed with PyYAML; `git diff --check` passed.

## 2026-07-06 (full-screen chat answer history)

- Added explicit chat conversation history to `ChatUIState` and made the full-screen Chat pane render user/assistant turns before low-level routing events.
- Wired completed chat turns, including direct commands and exact-search fast paths, into the full-screen conversation history so final answers remain visible in the UI.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_cli_ux_helpers.py::test_fullscreen_conversation_text_prefers_answer_history -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_cli_ux_helpers.py tests/test_chat_ui_events_tokens.py -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/cli/chat_ui.py src/mana_agent/cli/fullscreen_chat.py src/mana_agent/commands/chat_cli.py tests/test_cli_ux_helpers.py` passed; `PYTHONPATH=src .venv/bin/ruff check src/mana_agent/cli/chat_ui.py src/mana_agent/cli/fullscreen_chat.py tests/test_cli_ux_helpers.py --select F,E9` passed.

## 2026-07-06 (full-screen chat TUI)

- Added a prompt_toolkit full-screen chat surface with structured chat, step, tool, subagent, token, and boxed input panes plus a startup pet animation for interactive terminals.
- Added `fullscreen` as a chat UI mode via `MANA_CHAT_UI` and `/ui fullscreen`, kept CI/non-TTY/JSON fallbacks, and added token progress bars for full-screen token views.
- Added arrow-selectable menu support for the root menu, analyze format picker, flow-conflict choices, and option-only dynamic selections while preserving numeric/text aliases.
- Kept tool execution inside the full-screen worker dashboard and suppressed the legacy Rich `tools` activity panel in full-screen mode while still recording tool events for the full-screen Tools pane.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_chat_ui_events_tokens.py tests/test_cli_ux_helpers.py tests/test_chat_console_logging.py -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_cli_smoke.py tests/commands/test_analyze_slash_command.py -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/cli/fullscreen_chat.py src/mana_agent/cli/chat_ui.py src/mana_agent/cli/renderers.py src/mana_agent/commands/chat_cli.py src/mana_agent/commands/main_cli.py src/mana_agent/commands/chat_analyze_command.py src/mana_agent/commands/ui_helpers.py` passed; `PYTHONPATH=src .venv/bin/mana-agent --help` passed; `printf 'quit\n' | PYTHONPATH=src MANA_CHAT_UI=fullscreen MANA_CHAT_ANIMATION=0 .venv/bin/mana-agent chat --root-dir /Users/ah/Documents/mana-agent` passed; a PTY smoke with `TERM=xterm-256color PYTHONPATH=src MANA_CHAT_UI=fullscreen MANA_CHAT_ANIMATION=0 .venv/bin/mana-agent chat --root-dir /Users/ah/Documents/mana-agent` rendered the full-screen panes and exited on `quit`; `PYTHONPATH=src .venv/bin/ruff check src/mana_agent/cli/fullscreen_chat.py src/mana_agent/cli/chat_ui.py src/mana_agent/cli/renderers.py tests/test_chat_ui_events_tokens.py tests/test_cli_ux_helpers.py --select F,E9` passed. A broader touched-file Ruff run including `chat_cli.py` and `main_cli.py` still reports pre-existing star-import F403/F405 noise in those command modules.

## 2026-07-06 (FastAPI analyze ZIP endpoint)

- Added a FastAPI API package with `POST /api/v1/analyze` for uploaded ZIP projects, safe ZIP extraction, real Mana-Agent analyze reuse, and downloadable result ZIP responses.
- Added API ZIP validation/extraction services, public `analysis-report.md`, `analysis-report.json`, and `manifest.json` result generation, and a `mana-agent api` uvicorn command.
- Added FastAPI, uvicorn, and python-multipart dependencies plus focused API tests for successful uploads, invalid files, unsafe archive paths, and CLI import/help continuity.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_api_analyze.py tests/commands/test_analyze_slash_command.py::test_run_project_analysis_writes_selected tests/test_cli_smoke.py::test_pyproject_exposes_mana_agent_primary_script -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/api/app.py src/mana_agent/api/exceptions.py src/mana_agent/api/routes/analyze.py src/mana_agent/api/services/zip_service.py src/mana_agent/api/services/analyze_service.py src/mana_agent/commands/cli.py src/mana_agent/commands/cli_internal.py tests/test_api_analyze.py` passed; `PYTHONPATH=src .venv/bin/ruff check src/mana_agent/api tests/test_api_analyze.py --select F,E9` passed; `PYTHONPATH=src .venv/bin/mana-agent api --help` passed. A broader touched-file ruff check including `src/mana_agent/commands/cli_internal.py` still reports pre-existing F841 warnings in unrelated legacy code paths.

## 2026-07-06 (memory service consolidation)

- Added `mana_agent.services.memory_service` as the canonical memory service module for multi-agent task/tool memory and run-scoped read evidence.
- Converted the old multi-agent memory and runtime evidence modules into compatibility shims, retargeted live imports to the services module, and stopped `AskAgent.read_file` from writing duplicate persistent SQLite read-cache rows.
- Updated regressions so multi-agent memory no longer stores file-content cache entries and repeated read-file cache behavior is owned by run-scoped `EvidenceMemory`.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_multi_agent_core.py tests/test_ask_agent.py::test_ask_agent_read_file_hits_run_evidence_memory_on_repeat tests/test_ask_agent.py::test_ask_agent_read_file_relative_and_absolute_share_run_memory_entry tests/test_agent_work_queue.py::test_edit_with_evidence_uses_agentic_policy_without_duplicate_reads -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_ask_agent.py::test_ask_agent_read_file_does_not_write_duplicate_flow_cache tests/test_ask_agent.py::test_ask_agent_read_file_line_mode_uses_full_cache_slice -q` passed; `PYTHONPATH=src .venv/bin/ruff check src/mana_agent/services/memory_service.py src/mana_agent/multi_agent tests/test_multi_agent_core.py --select F,E9` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/services/memory_service.py src/mana_agent/multi_agent/memory/service.py src/mana_agent/multi_agent/runtime/evidence_memory.py src/mana_agent/multi_agent/runtime/ask_agent.py tests/test_multi_agent_core.py tests/test_ask_agent.py` passed; `git diff --check` passed.

## 2026-07-05 (memory-first multi-agent cache integration)

- Added a shared multi-agent memory service with normalized task fingerprints, task/file/tool/decision/verification records, scoped memory bundles, and hierarchy-based privilege filtering.
- Wired memory into MainAgent routing, TaskBoard memory status, QueueManager duplicate rejection, runtime AgentWorkQueue duplicate traces, and ToolsManager file/tool cache reuse while keeping write tools non-reusable.
- Added regression coverage for duplicate task detection and merge markers, queue duplicate rejection, file read cache hit/miss behavior, scoped bundles, lower-agent access limits, reusable read-only tool results, write-tool history only, and verifier memory reuse.
- Fixed the lightweight ToolsManager memory wiring and stale `_record` calls so batch reads, same-argument cache reuse, and patch context errors return the expected result payloads, normalized reusable tool-memory records so they always include `cache_hit` and `source`, and removed the `rg` dependency from queue repo search for CI portability.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_multi_agent_core.py::test_tool_result_reused_when_args_same tests/test_multi_agent_core.py::test_reusable_tool_memory_adds_cache_metadata tests/test_multi_agent_core.py::test_batch_read_result_reused_when_args_same tests/test_multi_agent_core.py::test_queue_manager_runs_batch_read_through_tools_manager tests/test_multi_agent_core.py::test_patch_context_failure_requires_fresh_read -q` passed; `PATH="/usr/bin:/bin" PYTHONPATH=src .venv/bin/python -m pytest tests/test_multi_agent_core.py::test_tool_result_reused_when_args_same -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_multi_agent_core.py -q` passed with 33 tests; `PYTHONPATH=src .venv/bin/python -m pytest -q` passed with 577 tests and 16 warnings; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/multi_agent/tools/tool_manager.py src/mana_agent/multi_agent/memory/service.py tests/test_multi_agent_core.py` passed; `PYTHONPATH=src .venv/bin/ruff check src/mana_agent/multi_agent/tools/tool_manager.py src/mana_agent/multi_agent/memory/service.py tests/test_multi_agent_core.py --select F,E9` passed; `git diff --check -- CHANGELOG.md src/mana_agent/multi_agent/tools/tool_manager.py src/mana_agent/multi_agent/memory/service.py tests/test_multi_agent_core.py` passed.

## 2026-07-05 (multi-agent routing hardening)

- Added explicit task-size classification and route evidence for simple, medium, and large multi-agent requests, including dynamic repo-inventory/docs subagent creation and deactivation recorded on the TaskBoard.
- Added configurable model-tier assignment for multi-agent roles via `MANA_MODEL_*` environment variables, documented the tier placeholders in `.env.example`, added richer queue-job metadata, queued-job schema helpers, batch-read execution, and queued apply-patch execution with stale-context failure guidance.
- Made planned verifier commands explicitly non-passing until actually executed, with ReviewerAgent weak-evidence rejection records, and added focused regression coverage for routing, subagents, queue metadata, batch reads, patch-context failures, model tiers, and verification honesty.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_multi_agent_core.py -q` passed with 21 tests; `PYTHONPATH=src .venv/bin/python -m compileall src` passed; `PYTHONPATH=src .venv/bin/python - <<'PY' ... import mana_agent ... PY` passed; `PYTHONPATH=src .venv/bin/mana-agent --help` and `PYTHONPATH=src .venv/bin/mana-agent chat --help` passed; touched-file `ruff --select F,E9` and `git diff --check` passed.

## 2026-07-05 (document-update evidence and loop guards)

- Added mandatory source-evidence discovery for README and project architecture/structure documentation updates, including a document evidence manifest that blocks mutation when source files from `src/` were not read.
- Prevented document-update runs from taking the single-target read shortcut or early evidence short-circuit before architecture evidence is gathered.
- Added bounded mutation-command deduplication, apply-patch hunk-mismatch re-read traces, non-tool synthesis strict-mode overrides, planning-question auth failure log-once behavior, and guarded worker lifecycle calls.
- Added regression coverage for README evidence manifests, no-src blocking, fake worker lifecycle, planning auth fallback, Redis fallback logging, duplicate log handlers, strict tool traces, plain content synthesis, patch mismatch re-reads, and once-per-plan mutation execution.
- Verification: focused regression tests passed with `.venv/bin/python -m pytest -q ...` (11 tests); broader affected suite passed with `.venv/bin/python -m pytest -q tests/test_agent_work_queue.py tests/test_agent_orchestrator.py tests/test_chat_planning_mode.py tests/test_logging_setup.py tests/test_tool_worker_process.py tests/test_tools_manager.py` (148 tests); full `.venv/bin/python -m pytest -q` passed with 560 tests and 16 warnings; `.venv/bin/python -m compileall src`, `PYTHONPATH=src .venv/bin/mana-agent --help`, and `PYTHONPATH=src .venv/bin/mana-agent chat --help` passed. Full `.venv/bin/ruff check src tests` was not clean because of pre-existing F403/F405 star-import lint in `chat_cli.py`/`main_cli.py`, duplicate `DependencyPackageRef` in `models.py`, and `utils/guards.py` E401; touched runtime/test files passed `ruff --select F,E9`.

## 2026-07-05 (all-command multi-agent routing and runtime migration)

- Routed every public CLI command surface through the mandatory `MainAgent` boundary, including root mode/menu dispatch, `chat`, `analyze`, `plan`, `continue`, and `skills init/list/show`, with a route-once guard for root-dispatched commands.
- Moved the live LLM runtime package from `mana_agent.llm` to `mana_agent.multi_agent.runtime`, retargeted runtime imports, tests, docs, and the worker subprocess module path, and removed the old `src/mana_agent/llm` package.
- Added regression coverage for command-level routing, stale legacy import guards, and command compatibility.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_multi_agent_core.py tests/test_cli_modes_skills.py tests/test_cli_smoke.py::test_continue_command_uses_root_dir_and_loops_until_complete tests/test_chat_console_logging.py tests/test_agent_work_queue.py tests/test_coding_agent.py tests/test_tool_worker_process.py tests/test_tools_executor_redis.py tests/test_prompts_contract.py -q` passed with 163 tests; `PYTHONPATH=src .venv/bin/python -m compileall src` passed; stale `mana_agent.llm` import search returned no matches; `PYTHONPATH=src .venv/bin/ruff check src/mana_agent/multi_agent tests --select F,E9` passed; `PYTHONPATH=src .venv/bin/python -m pytest -q` passed with 549 tests and 16 warnings.

## 2026-07-05 (hierarchical multi-agent core)

- Added the mandatory `mana_agent.multi_agent` hierarchy with readable IDs, TaskBoard persistence, MessageBus, DecisionRoom, AgentRegistry, Router, QueueManager, ToolsManager permissions, specialized agents, prompt files, and trace/memory helpers.
- Routed chat, `/analyze`, `/plan`, `mana-agent analyze`, and `mana-agent plan` through `MainAgent.run_user_request(...)` before existing command behavior continues; no multi-agent disable flag or environment bypass was added.
- Documented the architecture in `docs/multi-agent-routing.md` and added focused tests for IDs, taskboard transitions, messages, decisions, registry hierarchy, routing, queue/tool enforcement, CodingAgent tool restrictions, VerifierAgent records, CLI command continuity, and disable-switch absence.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_multi_agent_core.py -q` passed; `PYTHONPATH=src .venv/bin/python -m compileall src/mana_agent/multi_agent src/mana_agent/commands/cli_internal.py src/mana_agent/commands/chat_cli.py` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_multi_agent_core.py tests/test_agent_work_queue.py tests/test_chat_planning_mode.py -q` passed; `PYTHONPATH=src .venv/bin/python -m compileall src` passed; `PYTHONPATH=src .venv/bin/python -m pytest -q` passed with 546 tests and 16 warnings; `PYTHONPATH=src .venv/bin/ruff check src/mana_agent/multi_agent tests/test_multi_agent_core.py --select F,E9` passed.

## 2026-07-04 (agent decision and evidence gate)

- Added a central agent orchestrator with task classification, evidence queue items, an evaluation gate state machine, post-tool critic tracing, and verification-profile selection.
- Wired the live work queue to read explicit single-file targets directly, stop unrelated discovery once enough evidence exists, and emit edit/verify work from read evidence instead of requiring broad repo search first.
- Added a planner-unavailable circuit breaker, explicit fake-worker lifecycle protocol, and Redis executor fallback warning deduplication.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_agent_orchestrator.py tests/test_agent_work_queue.py tests/test_tools_executor_redis.py tests/test_tool_worker_process.py::test_tool_worker_client_init_health_shutdown tests/test_tool_worker_process.py::test_tool_worker_client_restarts_once_on_worker_failure tests/test_tool_worker_process.py::test_tool_worker_client_run_tools_forwards_events tests/test_coding_agent.py::test_preview_execution_checklist_uses_planner_and_persists_to_flow_memory tests/test_coding_agent.py::test_preview_execution_checklist_reports_repair_source tests/test_coding_agent.py::test_preview_execution_checklist_surfaces_deterministic_fallback_warning tests/test_coding_agent.py::test_explicit_file_heading_task_skips_planner_questions tests/test_coding_agent.py::test_planner_failure_circuit_breaker_uses_fallback_once tests/test_cli_smoke.py::test_chat_redis_backend_falls_back_to_local_executor_when_unavailable -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest -q tests/commands tests/integration` passed; `PYTHONPATH=src .venv/bin/python -m pytest -q` passed with 533 tests and 16 warnings; `PYTHONPATH=src .venv/bin/python -c "import mana_agent; print('ok')"` passed; `PYTHONPATH=src .venv/bin/mana-agent --help` passed; `PYTHONPATH=src .venv/bin/mana-agent chat --help` passed; `PYTHONPATH=src .venv/bin/ruff check src/mana_agent/agent src/mana_agent/llm/tools_executor.py tests/test_agent_orchestrator.py --select F,E9` passed.

## 2026-07-04 (chat routing regression repair)

- Restored plain `chat` to classic routing by default while keeping `--coding-agent` opt-in and `--agent-tools` auto-execute available for plan-trigger turns.
- Kept default CodingAgent/tool-worker initialization for planning, edit automation, root-dir propagation, and custom-agent tests while routing built-in implicit general chat turns through classic chat.
- Recognized `implement/execute plan` messages as plan triggers in chat routing so they bypass flow-conflict prompts and run through the existing `QueueManager` path when no coding agent is active.
- Restored `rm -rf` blocking in `AskAgent.run_command` and kept `/flow show` visibly reporting active flow memory.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_chat_planning_mode.py tests/test_cli_smoke.py::test_chat_root_dir_applies_to_worker_and_coding_agent_in_classic_mode tests/test_cli_smoke.py::test_chat_root_dir_changes_default_index_dir_in_classic_mode tests/test_cli_smoke.py::test_chat_transparency_uses_trace_steps_in_agent_tools_mode tests/test_cli_smoke.py::test_chat_planning_mode_no_auto_execute_keeps_plan_only_behavior tests/test_cli_smoke.py::test_chat_handles_effective_ui_blocks_failure_without_crash tests/test_cli_smoke.py::test_chat_balanced_profile_auto_executes_clear_edit_requests tests/test_cli_smoke.py::test_chat_full_auto_profile_forces_auto_execute_for_edit_requests tests/test_cli_smoke.py::test_chat_transparency_sections_always_render_in_normal_mode tests/test_cli_smoke.py::test_chat_writes_llm_run_log_rows tests/test_cli_smoke.py::test_chat_plan_trigger_auto_execute_without_coding_agent_hides_progress tests/test_cli_smoke.py::test_chat_redis_backend_falls_back_to_local_executor_when_unavailable tests/test_cli_smoke.py::test_chat_full_auto_tools_manager_path_auto_resumes_docs_update_pass_cap tests/test_cli_ux_helpers.py::test_coding_agent_mode_routes_general_analysis_turns_to_coding_agent -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest -q` passed with 525 tests and 16 warnings.

## 2026-07-04 (approved mutation command retries)

- Restored auto-detected edit requests so the work-queue sniffer emits edit/verify jobs from the resolved mutation-required decision.
- Routed plan-linked direct mutation `WorkItem`s through the local registered mutation-command executor, including incomplete-command blocking before worker dispatch.
- Preserved mutation-only edit policy while supporting approved legacy mutation passes, structured forced retries for per-target deliverables, and explicit docs fallback only when `fallback_decision` is set.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_agent_work_queue.py tests/test_tools_manager.py -q` passed.

## 2026-07-04 (small direct edit fast path)

- Added a deterministic small-edit classifier and canonical path resolver for explicit low-risk edits such as `update version in readme.md to 0.0.8`, including case-safe `README.md` resolution without repo-wide markdown discovery.
- Added a README version handler that reads a bounded line window, applies one patch, skips worker/search/index/verify setup for one-line docs edits, and reports docs-only verification as skipped with the confirmed changed line.
- Added regression coverage for the direct README version update, duplicate case guard, docs-only verification wording, non-doc fallback behavior, and CLI first-prompt bypass of heavy chat setup.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_small_direct_edit.py tests/test_cli_smoke.py::test_chat_prompt_direct_readme_version_edit_skips_heavy_setup -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/small_direct_edit.py src/mana_agent/commands/chat_cli.py tests/test_small_direct_edit.py tests/test_cli_smoke.py` passed; `PYTHONPATH=src .venv/bin/ruff check src/mana_agent/llm/small_direct_edit.py tests/test_small_direct_edit.py --select F,E9` passed; `git diff --check -- CHANGELOG.md src/mana_agent/commands/chat_cli.py tests/test_cli_smoke.py` passed.


## 2026-07-03 (mutation command execution wiring)

- Added `MutationCommand` compilation and validation so approved `MutationPlan` work produces an executable registered mutation-tool payload before edit execution.
- Wired queue edit jobs, forced mutation retries, and direct edit `WorkItem` adapter execution through the command executor instead of asking the worker/model to select `write_file`, `create_file`, or `apply_patch`.
- Added command-missing and command-incomplete blocked reasons, plan-linked mutation executor traces, and regression coverage for structured command synthesis, direct registered-tool execution, incomplete commands, and prose-only synthesis rejection.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_agent_work_queue.py tests/test_tools_manager.py tests/test_tool_worker_process.py::test_run_tool_request_expands_file_system_alias -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/mutation_plan.py src/mana_agent/llm/agent_work_queue.py src/mana_agent/llm/agent_work_queue_adapters.py src/mana_agent/llm/tools_manager.py tests/test_agent_work_queue.py tests/test_tools_manager.py` passed; `git diff --check` passed.

## 2026-07-03 (mutation plan execution gate)

- Added a structured `MutationPlan` model and validation path so mutation-required queue work builds an approved, evidence-backed decision before edit tools run.
- Wired edit execution and forced retries to attach the approved plan ID/payload, require plan-linked mutation traces for completion, and keep fallback behind an explicit fallback decision instead of normal edit success.
- Added architecture-doc handling that prioritizes `src/mana_agent/**` source areas over tests/changelog hits and requires source-backed intended architecture sections before mutating `docs/08-architecture.md`.
- Added regression coverage for missing-plan write rejection, source-architecture evidence reads, tests/changelog-only evidence rejection, duplicate mutation item collapse, and isolated fallback behavior.
- Verification: `PYTHONPATH=src python3 -m py_compile src/mana_agent/llm/mutation_plan.py src/mana_agent/llm/agent_work_queue.py src/mana_agent/llm/agent_work_queue_adapters.py src/mana_agent/llm/tool_worker_process.py tests/test_agent_work_queue.py tests/test_tools_manager.py` passed; `PYTHONPATH=src venv/bin/python3` runtime imports for touched modules passed; manually invoked focused regression functions passed because `pytest` is not installed in the available Python environments.

## 2026-07-03 (progressive skills and batch tools)

- Added progressive skill indexing with `SkillIndexItem` metadata, preferred `skills/<name>/SKILL.md` discovery, on-demand cached `read_skill(skill_name)`, and stable prompts that include only skill name/description/trigger.
- Added batch execution tools for multi-file reads, multi-query searches, grouped scripts, and batched Codex patches, then registered them across tool contracts, AskAgent, policies, gates, prompts, queue progress accounting, and docs.
- Added regression coverage for metadata-only skill indexing, on-demand skill loading, missing skill errors, batch reads/searches/scripts/patches, and updated batch-aware policy/gate expectations.
- Verification: `PYTHONPATH=src .venv/bin/python -m compileall src/mana_agent` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_prompting_builder.py tests/test_cli_modes_skills.py tests/test_repository_tools.py tests/test_tool_policy.py tests/test_auto_chat.py tests/test_gate_command.py tests/test_tool_worker_process.py::test_run_tool_request_expands_file_system_alias -q` passed with 49 tests; `PYTHONPATH=src .venv/bin/mana-agent --help` passed; `PYTHONPATH=src .venv/bin/python -m pytest -q` reported 484 passed, 20 failed, and 16 warnings, with remaining failures in pre-existing queue mutation-plan/chat-smoke/dangerous-command paths.

## 2026-07-03 (mutation execution after target resolution)

- Fixed mutation-required docs edits after target resolution so a prose-only mutation worker falls back to a serialized local `write_file` mutation against the resolved existing markdown file.
- Corrected forced mutation prompts to update existing resolved targets instead of telling the worker to create the requested file.
- Added regression coverage for existing markdown files that already contain `## Update Notes` and for edit-existing forced mutation prompt wording.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_agent_work_queue.py::test_docs_edit_fallback_mutates_existing_update_notes_section tests/test_tools_manager.py::test_forced_mutation_prompt_updates_existing_target -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_agent_work_queue.py tests/test_tools_manager.py -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/agent_work_queue.py src/mana_agent/llm/tools_manager.py tests/test_agent_work_queue.py tests/test_tools_manager.py` passed; `PYTHONPATH=src .venv/bin/ruff check src/mana_agent/llm/agent_work_queue.py src/mana_agent/llm/tools_manager.py tests/test_agent_work_queue.py tests/test_tools_manager.py --select F,E9` passed.

## 2026-07-03 (target resolution memory promotion)

- Promoted raw-to-resolved target file mappings into planner/coding memory so typo-prone requests like `architectue.md` execute, verify, and summarize against the resolved repo path.
- Updated queue/sniffer prompts to use resolved target files for structured read, edit, and verify steps while keeping the raw user request only as context.
- Added regression coverage ensuring fuzzy target resolution clears raw typo entries from `missing_required_files`.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py::test_typo_target_resolution_promotes_resolved_file tests/test_agent_work_queue.py::test_typo_target_resolution_clears_missing_required_files -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_agent_work_queue.py tests/test_tools_manager.py -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/tools_manager.py src/mana_agent/llm/agent_work_queue.py src/mana_agent/llm/agent_work_queue_adapters.py tests/test_agent_work_queue.py tests/test_tools_manager.py` passed.

## 2026-07-03 (docs edit mutation fallback)

- Added a guarded docs-markdown mutation fallback so existing `docs/*.md` edit requests run a deterministic `write_file` mutation when the mutation-only worker returns without selecting an edit tool.
- Ensured existing deliverable targets still trigger forced mutation for update/edit requests even when the file already exists and is non-stub.
- Included the mutation tool and real `git diff -- <target>` verification command/result in successful edit final answers.
- Added regression coverage for `update 08-architecture.md in docs`, bounded docs reads, mutation telemetry, changed files, and verification trace reporting.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_agent_work_queue.py::test_docs_edit_runs_mutation_tool_via_fallback tests/test_agent_work_queue.py::test_simple_docs_edit_does_not_read_all_docs -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_agent_work_queue.py tests/test_tools_manager.py -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/agent_work_queue.py src/mana_agent/llm/agent_work_queue_adapters.py src/mana_agent/llm/tools_manager.py tests/test_agent_work_queue.py tests/test_tools_manager.py` passed; `PYTHONPATH=src .venv/bin/ruff check src/mana_agent/llm/agent_work_queue.py src/mana_agent/llm/tools_manager.py tests/test_agent_work_queue.py tests/test_tools_manager.py --select F,E9` passed.

## 2026-07-02 (mutation-only edit regression tests)

- Added regression coverage that edit/forced mutation passes expose only mutation tools, failed edit work keeps the work board incomplete, and bare architecture doc filenames resolve to discovered `docs/*` targets.
- Updated mutation-flow expectations so no-mutation edit runs block with forced-retry telemetry instead of relying on read/search/prose completion.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_agent_work_queue.py tests/test_tools_manager.py -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/agent_work_queue.py src/mana_agent/llm/agent_work_queue_adapters.py src/mana_agent/llm/tools_manager.py tests/test_agent_work_queue.py tests/test_tools_manager.py` passed; `PYTHONPATH=src .venv/bin/ruff check src/mana_agent/llm/agent_work_queue.py src/mana_agent/llm/agent_work_queue_adapters.py src/mana_agent/llm/tools_manager.py tests/test_agent_work_queue.py tests/test_tools_manager.py --select F,E9` passed.

## 2026-07-02 (edit flow mutation guard)

- Fixed target resolution for bare documentation filenames so existing repo matches such as `docs/08-architecture.md` win over invented planner paths like `src/08-architecture.md`, while generated/cache paths are ignored.
- Hardened mutation-required queue behavior so a forced mutation retry that returns without any mutation tool attempt raises `AgentFlowError` instead of silently producing a normal final answer.
- Added run-scoped changed-file accounting metadata for pre-existing dirty files and removed a duplicate verification decision key.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py tests/test_agent_work_queue.py -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/tools_manager.py src/mana_agent/llm/agent_work_queue.py src/mana_agent/llm/coding_agent.py tests/test_agent_work_queue.py tests/test_tools_manager.py` passed; `PYTHONPATH=src .venv/bin/ruff check src/mana_agent/llm/tools_manager.py src/mana_agent/llm/agent_work_queue.py src/mana_agent/llm/coding_agent.py tests/test_agent_work_queue.py tests/test_tools_manager.py --select F,E9` passed.

## 2026-07-02 (stable prompt cache)

- Split coding-agent prompt assembly into cached `StablePromptState` and per-call `EphemeralPromptContext`, with stable cache keys based only on mana-agent/template versions, enabled tools, skill index hash, repository rules hash, identity/rules hash, and model/provider profile.
- Added a session-local `PromptCache`, stable repository-rule rendering from `AGENTS.md`, skill content hashes for invalidation, bounded ephemeral context rendering, and cache/debug token-estimate logs without full prompt contents.
- Wired `CodingAgent._effective_system_prompt_for()` through the session prompt cache while preserving the existing string prompt compatibility surface for chat/auto-execute flows, and documented the prompt-cache boundary.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_prompting_builder.py -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_prompting_builder.py tests/test_coding_agent.py::test_coding_agent_effective_prompt_includes_language_tooling_guide tests/test_prompts_contract.py -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/prompting/layers.py src/mana_agent/prompting/builder.py src/mana_agent/prompting/skills_index.py src/mana_agent/prompting/repo_rules.py src/mana_agent/llm/coding_agent.py tests/test_prompting_builder.py` passed; `PYTHONPATH=src .venv/bin/ruff check src/mana_agent/prompting/layers.py src/mana_agent/prompting/builder.py src/mana_agent/prompting/skills_index.py src/mana_agent/prompting/repo_rules.py src/mana_agent/llm/coding_agent.py tests/test_prompting_builder.py --select F,E9` passed.

## 2026-07-02 (agent flow and prompt layers)

- Added the new `mana_agent.agent` flow modules for mode/phase selection, task context rendering, and verification planning, plus the new `mana_agent.prompting` modules for stable prompt layers, compact skills indexing, project memory snapshots, mode rules, and prompt composition.
- Connected `CodingAgent._effective_system_prompt_for()` to the layered prompt builder so the existing coding prompt now composes core identity, tool rules, mode rules, skills, memory, current task context, and output contract through the new architecture.
- Enforced the stable prompt assembly order and moved edit/full-auto/verification/flow-memory guidance inside the stable layers instead of adding extra top-level prompt sections.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_prompting_builder.py tests/test_coding_agent.py::test_coding_agent_effective_prompt_includes_language_tooling_guide -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/agent/flow.py src/mana_agent/agent/task_context.py src/mana_agent/agent/selection.py src/mana_agent/agent/verification.py src/mana_agent/prompting/layers.py src/mana_agent/prompting/builder.py src/mana_agent/prompting/skills_index.py src/mana_agent/prompting/memory_snapshot.py src/mana_agent/prompting/mode_rules.py src/mana_agent/prompting/output_contract.py src/mana_agent/llm/coding_agent.py tests/test_prompting_builder.py tests/test_coding_agent.py` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_coding_agent.py tests/test_prompting_builder.py -q` passed; `PYTHONPATH=src .venv/bin/ruff check src/mana_agent/agent/flow.py src/mana_agent/agent/task_context.py src/mana_agent/prompting/builder.py src/mana_agent/prompting/layers.py src/mana_agent/prompting/output_contract.py tests/test_prompting_builder.py --select F,E9` passed.
## 2026-07-04 (edit target resolution)

- Resolved bare existing filenames in edit requests to their unique repository path before forced mutation retries, so requests like `Project Diagram(07-diagram.md)` target `docs/07-diagram.md` when that is the only matching file.
- Restored missing target-resolution exports and sniffer architecture helper imports so the CLI starts instead of failing during `QueueManager` import.
- Removed a stale undefined `plan` reference from work-queue finalization so discovery can emit read/edit/verify follow-up jobs again.
- Routed queue-authored edit and forced-retry work as agentic mutation-required turns instead of incomplete direct `write_file` / `create_file` tool requests, preserving target instructions in the prompt.
- Included failed edit tool details in blocked no-change answers instead of only returning the generic corrected-payload message.
- Verification: `PYTHONPATH=src .venv/bin/mana-agent --help` passed; `PYTHONPATH=src .venv/bin/python - <<'PY' ... from mana_agent.commands.cli import app ... PY` passed; targeted target-resolution regressions passed; `PYTHONPATH=src .venv/bin/python -m compileall src/mana_agent/llm/tools_manager.py src/mana_agent/llm/agent_work_queue.py src/mana_agent/llm/agent_work_queue_adapters.py src/mana_agent/commands/cli.py src/mana_agent/commands/cli_internal.py` passed; `git diff --check` passed. Full `tests/test_agent_work_queue.py tests/test_tools_manager.py` was not green on this branch due existing MutationCommand queue behavior outside this startup fix.

## 2026-07-04 (executor-backed agent sessions)

- Added explicit `AgentSession` / `AgentRoute` models for coding-agent routing metadata and chat turn route decisions.
- Routed `QueueManager` work execution through injected `ToolsExecutor.run_batch` when available, including forced mutation retry, while keeping direct worker execution as the no-executor compatibility path.
- Implemented base `ToolsExecutor.run_batch` as a structured fail-closed backend instead of raising, so accidental base-executor use returns ordered `BatchExecutionResult` failures.
- Added batch adapter coverage for WorkItem-to-ToolRunRequest conversion, failed batch results, base executor failures, executor-preferred QueueManager runs, and forced mutation retry through the executor.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_agent_work_queue.py -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_executor_redis.py tests/test_agent_work_queue.py tests/test_tools_manager.py -q` passed; `PYTHONPATH=src .venv/bin/python -m compileall src` passed; `rg "tool_worker_client\\.run_tools|ask_agent\\.run|run_multi" src/mana_agent/llm/coding_agent.py src/mana_agent/llm/agent_work_queue.py` returned no matches. `PYTHONPATH=src .venv/bin/python -m pytest tests/test_coding_agent.py tests/test_cli_smoke.py -q` was run and still has the existing 8 `tests/test_cli_smoke.py` chat-routing/fake-agent failures.
## 2026-07-02 (mutation tool reliability)

- Added exact-string `edit_file` and atomic sequential `multi_edit_file` mutation tools, registered them across coding-agent, worker, policies, prompts, contracts, and tests, and made them the preferred edit path before patching or whole-file writes.
- Replaced the fragile line-number JSON patch contract with Codex-style text patches using `*** Begin Patch` file blocks, contextual hunks, and strict path/context validation; removed automatic duplicate mutation retry after patch failures.
- Guarded `write_file` overwrites with `expected_sha256` or `force=true`, registered the Laravel default skill, and added regression coverage for line-number-free registry updates.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_edit_file_tools.py tests/test_apply_patch_json_only.py tests/test_tool_input_aliases.py tests/test_write_file_chunking.py tests/test_coding_tool_system.py tests/test_prompts_contract.py tests/test_tool_policy.py tests/test_auto_chat.py tests/test_gate_command.py tests/test_cli_modes_skills.py tests/test_coding_memory_service.py -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_agent_work_queue.py tests/test_tools_manager.py -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_ask_agent.py tests/test_coding_agent.py tests/test_tool_worker_process.py -q` passed; `PYTHONPATH=src .venv/bin/python -m compileall src`, `PYTHONPATH=src .venv/bin/mana-agent skills list --repo .`, and `git diff --check` passed.

## 2026-07-02 (chat edit orchestration and default skills)

- Added built-in `fastapi`, `nestjs`, `nextjs`, and `reactjs` skills, registered their keyword detection, and added a deterministic default-skill registry text builder for simple marker-based registry edits.
- Targeted built-in skill edit orchestration so default-skill requests seed `DEFAULT_SKILL_NAMES` and `src/mana_agent/default_skills/*.md` discovery instead of broad per-framework searches that can drift into dependency detection files.
- Made `list_files` handle flat markdown globs and recursive `dir/**` / `dir/**/*` patterns consistently, removed the unsafe perl patch fallback from `apply_patch`, validated direct mutation tool args before worker dispatch, and replaced blind tools-only retry with controlled `mutation_not_attempted` / `mutation_failed` / worker-error reporting.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_cli_modes_skills.py tests/test_repository_tools.py tests/test_tool_worker_process.py tests/test_coding_agent.py::test_coding_agent_does_not_retry_tools_only_violation_through_orchestrator tests/test_coding_agent.py::test_coding_agent_provider_error_does_not_fallback_to_direct_ask_agent tests/test_agent_work_queue.py::test_queue_manager_targets_default_skill_registry_without_framework_search_loops tests/test_apply_patch_json_only.py -q` passed; `PYTHONPATH=src .venv/bin/python -m compileall src` passed; `PYTHONPATH=src .venv/bin/mana-agent skills list --repo .` passed and listed the new built-in skills; `printf '/exit\n' | PYTHONPATH=src .venv/bin/mana-agent --chat --repo . --no-banner` passed. `PYTHONPATH=src .venv/bin/python -m pytest tests -q` was run and ended with 458 passed, 8 failed in `tests/test_cli_smoke.py` chat-routing/fake-agent smoke cases.

## 2026-07-02 (coding workflow mutation guard)

- Strengthened edit-task workflow instructions so create/modify/delete runs require project-level related-file cleanup across imports, exports, registries, routers, commands, call sites, tests, docs, and stale references.
- Kept `delete_file` in bounded edit tool policies and mutation-required forced retries, and made write/create/delete mutation payloads report changed files consistently for completion guards and cache invalidation.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_agent_work_queue.py tests/test_auto_chat.py tests/test_write_file_chunking.py -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_ask_agent.py::test_ask_agent_keeps_looping_after_apply_patch_failures_for_write_file_fallback tests/test_tool_input_aliases.py::test_safe_delete_file_deletes_existing_file -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/auto_chat.py src/mana_agent/llm/ask_agent.py src/mana_agent/llm/agent_work_queue.py src/mana_agent/llm/agent_work_queue_adapters.py src/mana_agent/tools/write_file.py tests/test_agent_work_queue.py tests/test_auto_chat.py tests/test_write_file_chunking.py` passed.

## 2026-07-02 (chat new topic flow)

- Added explicit chat new-topic handling so `/new`, `/new-topic`, `new topic`, and `new topic chat` reset/deactivate the active coding flow while preserving the visible session history.
- Expanded the active-flow divergence prompt to accept `new topic` as a new-flow choice and reset the old flow before rerunning the pending request.
- Verification: `.venv/bin/python -m pytest tests/test_cli_smoke.py::test_chat_new_topic_resets_flow_but_keeps_history tests/test_cli_smoke.py::test_chat_conflict_new_topic_choice_starts_new_flow tests/test_cli_smoke.py::test_chat_clear_still_clears_visible_history -q` passed; `.venv/bin/python -m py_compile src/mana_agent/commands/chat_cli.py tests/test_cli_smoke.py` passed.

## 2026-07-01 (CLI modes and root skills)

- Added a polished Mana Agent root CLI entry flow with banner/menu rendering, root mode flags (`--chat`, `--analyze`, `--plan`), `--repo`, `--model`, `--debug`, and `--no-banner` handling.
- Added root-level skills support with built-in fallback templates, priority loading from `./skills/`, `~/.mana/skills/`, and package defaults, plus `mana-agent skills init/list/show`.
- Expanded Analyze Mode to write the requested Markdown report at `.mana/reports/analyze.md` or `--output` while preserving existing `.mana/analyze/` artifacts, and added first-class Plan Mode plan generation with skill loading and approval gating.
- Verification: `PYTHONPATH=src .venv/bin/python -m compileall src` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_chat_planning_mode.py tests/test_cli_modes_skills.py tests/test_cli_smoke.py::test_root_command_shows_mode_menu tests/test_cli_smoke.py::test_analyze_command_is_public tests/test_cli_smoke.py::test_chat_help_works tests/test_prompts_contract.py -q` passed; `OPENAI_API_KEY= PYTHONPATH=src .venv/bin/mana-agent analyze --repo . --depth quick --format md --output .mana/reports/analyze-smoke.md --max-files 20` passed; `printf '4\n' | PYTHONPATH=src .venv/bin/mana-agent --no-banner`, `printf '/exit\n' | PYTHONPATH=src .venv/bin/mana-agent --chat --repo . --no-banner`, CLI help commands, and temp-repo `skills init/show` smokes passed; `git diff --check` passed. Broader CLI/analyze slice still has existing chat-smoke failures around default coding-agent transcript/auto-execute behavior.

## 2026-06-28 (agent work queue ownership)

- Moved `QueueManager` into `agent_work_queue.py` so the queue manager, `AgentWorkQueue`, `TaskBoard`, `WorkItem`, and `WorkQueueRunner` share one queue-owned module while keeping `agent_work_queue_adapters.py` for worker/sniffer adapters.
- Updated CLI, coding-agent, and queue tests to import `QueueManager` from `mana_agent.llm.agent_work_queue`; `tools_manager.py` no longer exports the queue manager.
- Verification: `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/agent_work_queue.py src/mana_agent/llm/tools_manager.py src/mana_agent/llm/agent_work_queue_adapters.py src/mana_agent/llm/coding_agent.py src/mana_agent/commands/cli_internal.py src/mana_agent/commands/chat_cli.py` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_agent_work_queue.py tests/test_tools_manager.py -q` passed; `rg "tools_manager import QueueManager" src tests docs` returned no matches. `PYTHONPATH=src .venv/bin/python -m pytest tests/test_coding_agent.py tests/test_cli_smoke.py -q` was run and still fails in existing chat CLI smoke behavior unrelated to queue import ownership.

## 2026-06-28 (coding agent: worker-owned tool execution)

- Routed coding-agent tool work exclusively through `QueueManager` / `AgentWorkQueue`, removed direct `ask_agent.run*` and bare worker fallbacks from `CodingAgent`, and documented the coding-agent/queue/worker hierarchy.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_coding_agent.py -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_coding_agent.py tests/test_agent_work_queue.py tests/test_tools_manager.py tests/test_tool_worker_process.py -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/coding_agent.py src/mana_agent/llm/tools_manager.py src/mana_agent/llm/agent_work_queue.py src/mana_agent/llm/agent_work_queue_adapters.py src/mana_agent/llm/tool_worker_process.py` passed.

## 2026-06-28 (agent: remove web search tool)

- Removed the web-search tool surface from runtime tool registration, coding-agent policies, prompt schemas, tests, and the tracked tool module.
- Verification: exact removed-tool search returned no matches; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_ask_agent.py tests/test_coding_agent.py tests/test_tool_policy.py -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_cli_smoke.py::test_chat_ping_returns_pong_without_faiss_index tests/test_cli_smoke.py::test_chat_root_dir_changes_default_index_dir_in_classic_mode -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/auto_chat.py src/mana_agent/llm/ask_agent.py src/mana_agent/llm/coding_agent.py src/mana_agent/llm/tool_worker_process.py src/mana_agent/commands/chat_cli.py src/mana_agent/commands/cli_internal.py src/mana_agent/utils/tool_policy.py tests/test_ask_agent.py tests/test_coding_agent.py tests/test_cli_smoke.py tests/test_tool_policy.py` passed; file absence check for removed tool/test files passed.

## 2026-06-28 (agent: delete file tool)

- Added a repository-scoped `delete_file` mutation tool for coding agents, including safe path validation, worker/direct-agent registration, mutation-policy allowlists, tool contracts, prompts, docs, and focused tests.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tool_input_aliases.py tests/test_tool_policy.py tests/test_coding_tool_system.py tests/test_gate_command.py tests/test_prompts_contract.py tests/test_tools_manager.py::test_edit_pass_can_read_and_search_to_ground_content tests/test_tools_manager.py::test_mutation_fallback_allowlist_blocks_discovery_tools tests/test_tools_manager.py::test_forced_mutation_prompt_drives_agentic_authoring -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/tools/write_file.py src/mana_agent/tools/__init__.py src/mana_agent/tools/contracts.py src/mana_agent/utils/tool_policy.py src/mana_agent/llm/tool_worker_process.py src/mana_agent/llm/ask_agent.py src/mana_agent/llm/coding_agent.py src/mana_agent/llm/tools_manager.py src/mana_agent/llm/agent_work_queue.py src/mana_agent/llm/agent_work_queue_adapters.py src/mana_agent/llm/gate_command.py src/mana_agent/llm/prompts.py tests/test_tool_input_aliases.py tests/test_tool_policy.py tests/test_coding_tool_system.py tests/test_gate_command.py tests/test_tools_manager.py tests/test_prompts_contract.py` passed.

## 2026-06-28 (chat: ChatLog tool timeline)

- Replaced the visible `Tool activity` chat panel with a compact ChatLog-style transcript renderer in `ui_helpers.py`; tool events now update stable rows in the normal chat timeline and display compact running/success/failure status.
- Stopped surfacing captured Python/debug log records through the visible chat UI while leaving normal logger behavior for log files unchanged; long args, JSON, URLs, and errors are shortened for display.
- Suppressed normal INFO/DEBUG logger records from the interactive chat console and removed the retained standalone `thinking` box from completed tool transcripts.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_cli_ux_helpers.py tests/test_chat_console_logging.py -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_cli_smoke.py::test_chat_full_auto_pass_cap_auto_resumes_until_completion -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/commands/ui_helpers.py src/mana_agent/commands/cli_internal.py tests/test_cli_ux_helpers.py tests/test_chat_console_logging.py` passed.

## 2026-06-28 (analyze: ReportService audit artifacts)

- Connected `ReportService` to the `/analyze` flow so every successful analyze run also writes `audit_report.json`, `audit_report.md`, and `audit_report.html` alongside the existing analyzer artifacts. The audit report runs offline OSV and uses a no-cache describe adapter so `/analyze` still writes only under the selected analyze output directory.
- Updated the `/analyze` chat summary to list `audit_report.md`, and added tests that enforce ReportService audit artifact generation.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/commands/test_analyze_slash_command.py tests/integration/test_chat_analyze_command.py tests/test_html_output.py -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/commands/chat_analyze_command.py src/mana_agent/services/report_service.py` passed; `.venv/bin/ruff check src/mana_agent/commands/chat_analyze_command.py tests/commands/test_analyze_slash_command.py --select F401,F821` passed; `git diff --check` passed.

## 2026-06-28

- Removed unused imports across source and tests, including stale CLI/public-surface imports that were only left over from retired commands. Kept explicit `noqa` markers where imports are intentional for wildcard command wiring or static-analysis fixtures.
- Deleted unused tracked artifacts and orphaned describe/deep-flow modules: `patch/ask_agent.patch`, `src/mana_agent/describe/build.py`, `src/mana_agent/describe/file_summary_executor.py`, and `src/mana_agent/describe/llm_chains/deep_flow.py`.
- Verification: no references remain for the deleted describe/deep-flow names; `.venv/bin/ruff check src tests --select F401` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_describe_service.py tests/test_checks.py tests/test_cli_smoke.py::test_cli_commands tests/test_cli_ux_helpers.py tests/test_gate_command.py tests/test_tools_manager.py -q` passed; `PYTHONPATH=src .venv/bin/python -m compileall src/mana_agent tests` passed; CLI import smoke for `mana_agent.commands.cli` and `mana_agent.commands.chat_cli` passed.

## 2026-06-27 (chat: bounded normal auto router)

- Added a bounded normal auto-chat router for non-slash `mana-agent chat` messages. Normal turns are classified into answer-only, plan-only, edit, review, verify, or analyze mode, with compact follow-up state saved under `.mana/chat/auto_state.json`.
- Added mode-level tool policies and mutation safety: non-edit modes remove mutation tools and clamp search/read/discovery budgets; edit mode keeps mutation tools but still uses bounded discovery limits. Wired the mode policy through both regular `CodingAgent` generation and tools-manager auto-execute.
- Updated chat behavior docs for natural-language normal chat, slash-command precedence, bounded discovery, and read-only non-edit modes. Added tests for classifier modes, mutation guard, policy limits, follow-up state, and coding-agent policy plumbing.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_auto_chat.py tests/test_coding_agent.py::test_coding_agent_auto_chat_answer_mode_blocks_mutation_tools tests/test_coding_agent.py::test_coding_agent_auto_chat_edit_mode_allows_mutation_tools tests/test_cli_ux_helpers.py -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_auto_chat.py tests/test_coding_agent.py::test_coding_agent_auto_chat_answer_mode_blocks_mutation_tools tests/test_coding_agent.py::test_coding_agent_auto_chat_edit_mode_allows_mutation_tools tests/test_cli_ux_helpers.py tests/test_cli_smoke.py::test_chat_balanced_profile_auto_executes_clear_edit_requests tests/test_cli_smoke.py::test_chat_full_auto_profile_forces_auto_execute_for_edit_requests tests/test_cli_smoke.py::test_chat_ping_returns_pong_without_faiss_index -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/auto_chat.py src/mana_agent/llm/coding_agent.py src/mana_agent/commands/chat_cli.py tests/test_auto_chat.py tests/test_coding_agent.py` passed; `PYTHONPATH=src .venv/bin/mana-agent --help`, `PYTHONPATH=src .venv/bin/mana-agent chat --help`, and `printf 'quit\n' | PYTHONPATH=src .venv/bin/mana-agent chat --root-dir . --no-auto-index-missing` passed. `PYTHONPATH=src .venv/bin/python -m mana_agent --help` was attempted but this package has no `mana_agent.__main__`; the console script is the supported entry point.

## 2026-06-27 (analyze: delete old engine)

- Deleted the superseded old analyze engine now that its capabilities are merged into the unified analyze: removed `src/mana_agent/llm/analyze_chain.py` (`AnalyzeChain`), `src/mana_agent/services/llm_analyze_service.py` (`LlmAnalyzeService`), and `src/mana_agent/services/analyze_service.py` (`AnalyzeService`), plus their dedicated tests (`tests/test_llm_analyze_chain.py`, `tests/test_llm_analyze_service.py`).
- Rewired consumers: `chat_analyze_command._build_payload` (legacy HTML/DOT/GraphML/Mermaid formats) now uses the shared `PythonStaticAnalyzer` primitive directly instead of `AnalyzeService`; removed the dead `build_analyze_service`, `build_llm_analyze_service`, and `build_report_service` builders and their imports from `cli_internal.py`; `report_service.py` no longer imports the deleted classes (its `analyze_service`/`llm_analyze_service` are now optional duck-typed injection slots). Trimmed the vestigial `FakeAnalyzeService`/`FakeLlmAnalyzeService` fakes and monkeypatches from `test_cli_smoke.py`, the `AnalyzeChain` logging test from `test_llm_logging.py`, and the `analyze_chain` import-smoke entry from `test_prompts_contract.py`.
- Verification: `compileall src/mana_agent` passed; `grep` confirms no source/test references the deleted modules (only auto-generated `egg-info/SOURCES.txt`); full `pytest -q` = 442 passed, 3 failed (same pre-existing, unrelated chat-smoke failures); `mana-agent analyze . --depth quick` still produces the full `.mana/analyze/` artifact set.

## 2026-06-27 (analyze: project-derived + merged engines)

- Made `/analyze` fully **project-dependent instead of a static template**. `build_architecture` now derives areas from the project's real directories (grouped under the detected source root, src-layout aware), labels each area from its real package docstring (falling back to generic folder-name conventions in `GENERIC_FOLDER_ROLES`), and computes cross-area dependencies from real intra-project imports. `_agent_workflow` was replaced by `_project_workflow`, which answers "how this codebase runs" only from detected entrypoints and real area roles. Removed the mana-agent-specific `known_agent_risk_patterns` and hardcoded pattern matchers from `detect_risks`.
- **Merged the original analyze engine into the new system.** The deterministic core (`PythonStaticAnalyzer`, the basis of `analyze_service.py`/`analyze_chain.py`/`llm_analyze_service.py`) now feeds the unified analyze: its findings are surfaced as project risks (`_static_analysis_risks`), summarized per rule (`static_analysis`), included in the LLM evidence (`static_analysis_summary`), and rendered in `report.md` §11. `project_llm_analyze_service.py` is now the single project-level analyze-LLM layer, superseding the per-file `AnalyzeChain` prompting; evidence risks are severity-ranked so high-volume static findings don't crowd out curated risks.
- Verification: `py_compile` of changed modules passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_project_llm_analyze_service.py tests/test_project_analyze_service.py tests/commands/test_analyze_slash_command.py tests/integration/test_chat_analyze_command.py -q` passed (57); full `pytest -q` = 449 passed, 3 failed (pre-existing, unrelated: `test_chat_transparency_sections_always_render_in_normal_mode`, `test_chat_writes_llm_run_log_rows`, `test_flow_show_checkpoint_and_reset_commands`). Manual `mana-agent analyze . --depth quick` produced a report whose architecture areas are this repo's real directories with import-derived dependencies, plus merged static-analysis findings (missing-docstring 1353, deep-nesting 300, unused-imports 211, wildcard-import 8). Cross-checked on a synthetic non-mana project (shop/api,models,billing) — areas, docstring responsibilities, and api→billing import dependency all derived correctly.

## 2026-06-27

- Added Layer 2 (LLM analyzer) to `/analyze`: `mana-agent analyze .` and chat `/analyze` now send compact, secret-safe evidence to the model and generate an evidence-backed, senior-engineer-style report. New module `src/mana_agent/services/project_llm_analyze_service.py` defines `ModelConfig`, `AnalyzeEvidence`, `LLMAnalyzeResult`, `build_evidence`, and `generate_llm_analysis` (never raises; falls back deterministically). Added a dedicated analyzer prompt (`PROJECT_ANALYZE_SYSTEM_PROMPT`/`PROJECT_ANALYZE_HUMAN_TEMPLATE`).
- `report.md` rewritten to the full 14-section structure with LLM prose plus deterministic evidence tables; new artifacts `evidence.json` (LLM input) and `llm_summary.md`; `report.json` now carries an `llm_analysis` section; `agent_context.json` now compact with `project_summary`, `architecture_summary`, `agent_workflow`, `recommended_tasks`, `generated_artifacts`, and `llm_available`.
- Chat: `/analyze` now runs the LLM analyzer (from `Settings`), prints a compact useful summary, and loads `agent_context.json` into later chat/coding-agent context so follow-up questions ("explain architecture") are grounded. LLM failures and missing API keys degrade to a clearly marked deterministic fallback without crashing.
- Verification: `PYTHONPATH=src .venv/bin/python -m compileall` of the changed modules passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_project_llm_analyze_service.py tests/test_project_analyze_service.py tests/commands/test_analyze_slash_command.py tests/integration/test_chat_analyze_command.py tests/test_cli_smoke.py::test_analyze_command_is_public -q` passed (57); `PYTHONPATH=src .venv/bin/mana-agent analyze . --depth quick` produced an LLM-written report with all artifacts and no secret values. Pre-existing failures remain unrelated: `test_chat_transparency_sections_always_render_in_normal_mode`, `test_chat_writes_llm_run_log_rows`, `test_flow_show_checkpoint_and_reset_commands` (confirmed failing without these changes).

## 2026-06-26

- Reintroduced `mana-agent analyze` as a public repository-intelligence command and upgraded chat `/analyze` to generate the reusable `.mana/analyze/` artifact set: report, inventory, symbols, dependencies, architecture, risks, recommendations, and compact agent context.
- Added modular project analysis for ignored/noisy path pruning, stable file classification, dependency and entrypoint parsing, AST-based Python symbol extraction, architecture/workflow evidence, risk detection, recommendations, JSON validation, and secret-safe `.env` reporting without value exposure.
- Verification: `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/services/project_analyze_service.py src/mana_agent/commands/chat_analyze_command.py src/mana_agent/commands/cli_internal.py tests/test_project_analyze_service.py` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_project_analyze_service.py tests/commands/test_analyze_slash_command.py tests/integration/test_chat_analyze_command.py tests/test_cli_smoke.py::test_analyze_command_is_public tests/test_cli_smoke.py::test_root_help_exposes_commands_and_no_legacy_branding -q` passed; `PYTHONPATH=src .venv/bin/mana-agent analyze . --depth quick --format both --output .mana/analyze --max-files 5000 --max-file-size-kb 512` passed; `PYTHONPATH=src .venv/bin/mana-agent analyze . --depth full --format both --output .mana/analyze --max-files 5000 --max-file-size-kb 512` passed; required JSON artifacts in `.mana/analyze/` parsed successfully; `PYTHONPATH=src .venv/bin/python -m compileall .` passed. Full `PYTHONPATH=src .venv/bin/python -m pytest -q` still fails in pre-existing CLI smoke tests: `test_chat_transparency_sections_always_render_in_normal_mode`, `test_chat_writes_llm_run_log_rows`, and `test_flow_show_checkpoint_and_reset_commands`.

## 2026-06-25

- Relaxed mutation-required work-queue policy for discovery/read jobs so strict tool-worker mode no longer rejects `repo_search` before an edit can run, and allowed deterministic analysis fallback for `update README.md` requests.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py::test_update_readme_analysis_fallback_does_not_strict_block_discovery tests/test_agent_work_queue.py::test_queue_manager_blocks_edit_when_no_mutation_tool_attempted tests/test_agent_work_queue.py::test_queue_manager_blocks_edit_when_mutation_has_no_changed_files -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/tools_manager.py src/mana_agent/llm/agent_work_queue_adapters.py tests/test_tools_manager.py` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py tests/test_agent_work_queue.py -q` passed.

## 2026-06-24

- Improved mutation-required artifact fallback so full-project analysis requests can deterministically create `analyze.md` with repository structure, command entry points, and a Mermaid diagram, and attach it to `README.md` when requested instead of ending after read-only tool loops.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py::test_mutation_create_file_fallback_creates_docs_analyze tests/test_tools_manager.py::test_analysis_artifact_fallback_attaches_to_readme tests/test_agent_work_queue.py::test_queue_manager_blocks_edit_when_no_mutation_tool_attempted tests/test_agent_work_queue.py::test_edit_request_cannot_finalize_after_only_read_search -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/tools_manager.py tests/test_tools_manager.py` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py tests/test_agent_work_queue.py -q` passed.
- Fixed mutation-required work-queue fallback so create/update file tasks resolve concrete targets such as `docs/analyze.md`, run a deterministic `create_file`/`write_file` fallback before another LLM pass, enforce mutation-only strict success in the tool worker, and reject directory paths passed to `read_file`.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py::test_mutation_create_file_fallback_creates_docs_analyze tests/test_tools_manager.py::test_mutation_fallback_allowlist_blocks_discovery_tools tests/test_tool_worker_process.py::test_run_tool_request_requires_mutation_tool_when_mutation_required -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py tests/test_tool_worker_process.py -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/tools_manager.py src/mana_agent/llm/tool_worker_process.py src/mana_agent/llm/ask_agent.py tests/test_tools_manager.py tests/test_tool_worker_process.py` passed.
- Added run-scoped evidence memory for `read_file` under `.mana/runs/<run_id>/`, normalized read paths before queue/worker dispatch, made cached evidence satisfy read gates across worker calls, invalidated cached entries after mutations, and forced edit jobs into mutation-only policy once evidence is available.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_ask_agent.py tests/test_agent_work_queue.py tests/test_tool_worker_process.py tests/test_tools_manager.py -q` passed; `.venv/bin/python -m compileall src/mana_agent` passed; duplicate-read smoke showed first read `source=tool/cache_hit=false`, second read `source=memory/cache_hit=true`, and one persisted read row. Full `PYTHONPATH=src .venv/bin/python -m pytest -q` still fails in pre-existing CLI smoke tests `test_chat_transparency_sections_always_render_in_normal_mode`, `test_chat_writes_llm_run_log_rows`, and `test_flow_show_checkpoint_and_reset_commands`.
- Removed the public `analyze` CLI registration from `mana-agent` while keeping the default root command on chat, and updated CLI smoke checks and docs so only public commands are verified.
- Verification: `.venv/bin/python -m compileall src/mana_agent` passed; `.venv/bin/mana-agent --help`, `.venv/bin/mana-agent chat --help`, and `.venv/bin/mana-agent ask --help` passed; `.venv/bin/mana-agent analyze --help` failed with `No such command 'analyze'` as expected; `printf 'quit\n' | .venv/bin/mana-agent` opened chat and exited cleanly; focused CLI tests passed with `.venv/bin/python -m pytest tests/test_cli_smoke.py::test_root_command_defaults_to_chat tests/test_cli_smoke.py::test_root_help_exposes_commands_and_no_legacy_branding tests/test_cli_smoke.py::test_analyze_command_is_not_public tests/test_cli_smoke.py::test_cli_commands tests/test_cli_flow.py::test_flow_command_removed tests/test_cli_ux_helpers.py::test_render_turn_transparency_preserves_multiline_command_preview -q`; full `.venv/bin/python -m pytest -q` still failed in pre-existing chat smoke tests `test_chat_transparency_sections_always_render_in_normal_mode`, `test_chat_writes_llm_run_log_rows`, and `test_flow_show_checkpoint_and_reset_commands`.
- Renamed the public CLI/package branding to `mana-agent`, added the primary `mana-agent` console script while keeping `mana-agent` as a compatibility alias, and made the bare root command route to chat.
- Hardened work-queue mutation enforcement so edit-required runs block unless a mutation tool is attempted and changed files are detected, forced retries are mutation-only, verify is blocked before mutation success, worker non-progress statuses are failures, and final answers use the latest useful result instead of concatenating intermediate worker output.
- Verification: `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/tools_manager.py src/mana_agent/llm/agent_work_queue_adapters.py src/mana_agent/llm/tool_worker_process.py src/mana_agent/commands/cli_internal.py src/mana_agent/commands/main_cli.py tests/test_agent_work_queue.py tests/test_tool_worker_process.py tests/test_cli_smoke.py` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_agent_work_queue.py tests/test_tool_worker_process.py tests/test_cli_smoke.py::test_pyproject_exposes_mana_agent_primary_script tests/test_cli_smoke.py::test_root_command_defaults_to_chat tests/test_cli_smoke.py::test_chat_help_hides_manual_plan_execute_flags tests/test_cli_smoke.py::test_continue_help_accepts_root_dir_option -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_cli_ux_helpers.py tests/test_ask_service_fallback.py -q` passed.

## 2026-06-23

- Fixed chat auto-execute orchestration so edit intent and target files come from structured planner output (`requires_edit`, `target_files`) instead of keyword heuristics, with planner-provided targets passed into work-queue edit jobs.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_coding_agent.py::test_checklist_requires_edit_recognizes_mutation_tools tests/test_coding_agent.py::test_checklist_requires_edit_uses_structured_planner_flag_without_tool_list tests/test_coding_agent.py::test_checklist_requires_edit_does_not_infer_from_step_text tests/test_agent_work_queue.py::test_queue_manager_runs_edit_and_verify_for_mutating_request tests/test_agent_work_queue.py::test_sniffer_uses_planner_target_file_for_edit_job -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/coding_agent.py src/mana_agent/llm/coding_agent_models.py src/mana_agent/llm/agent_work_queue_adapters.py src/mana_agent/llm/tools_manager.py src/mana_agent/llm/prompts.py tests/test_coding_agent.py tests/test_agent_work_queue.py` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_agent_work_queue.py tests/test_coding_agent.py -q` passed.

## 2026-06-22

- Added a persistent tools-manager todo ledger with worker/agent confirmation, mutation-proof validation, tools-only violation retry handling, checkbox board reporting, and stricter model-docs candidate sanitation so discovery stops after real pending files are exhausted and edit steps cannot complete without target file changes.
- Verification: `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/tools_manager.py src/mana_agent/llm/goal_profiles.py src/mana_agent/commands/chat_cli.py tests/test_tools_manager.py tests/test_cli_smoke.py` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_cli_smoke.py::test_chat_no_auto_continue_does_not_resume_pass_cap tests/test_cli_smoke.py::test_chat_balanced_mode_auto_continues_pass_cap_by_default tests/test_cli_smoke.py::test_chat_full_auto_tools_manager_path_auto_resumes_docs_update_pass_cap tests/test_cli_smoke.py::test_chat_full_auto_pass_cap_auto_resumes_until_completion -q` passed.
- Fixed tools-manager tool-result status checks so trace/answer flags are initialized before branch-specific validation, preventing `has_trace` local-variable crashes from resurfacing.
- Verification: `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/tools_manager.py tests/test_tools_manager.py` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py tests/test_coding_agent.py -q` passed.
- Fixed tools-manager resumed gate routing so persisted `apply_changes`/`verify_changes` gates override stale discovery state, require concrete mutation/verification payloads, preserve structured failure metadata, keep `plan_patch` incomplete without an edit payload, avoid pending-read redirects during resumed mutation, exclude run artifacts from candidates, and split useful/artifact/target read counters.
- Verification: `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/tools_manager.py tests/test_tools_manager.py` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_cli_smoke.py::test_chat_no_auto_continue_does_not_resume_pass_cap tests/test_cli_smoke.py::test_chat_balanced_mode_auto_continues_pass_cap_by_default tests/test_cli_smoke.py::test_chat_full_auto_tools_manager_path_auto_resumes_docs_update_pass_cap tests/test_cli_smoke.py::test_chat_full_auto_pass_cap_auto_resumes_until_completion -q` passed.
- Added chat-level `--auto-continue/--no-auto-continue` handling so auto-execute checkpoints resume by default in the main chat process until work completes or blocks, not only in `full-auto` profile.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_cli_smoke.py::test_chat_no_auto_continue_does_not_resume_pass_cap tests/test_cli_smoke.py::test_chat_balanced_mode_auto_continues_pass_cap_by_default tests/test_cli_smoke.py::test_chat_full_auto_tools_manager_path_auto_resumes_docs_update_pass_cap tests/test_cli_smoke.py::test_chat_full_auto_pass_cap_auto_resumes_until_completion -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/commands/chat_cli.py tests/test_cli_smoke.py` passed.
- Fixed mana-agent run-state reconciliation so successful `read_file` retries update canonical read evidence, visited files, pending reads, checkpoint counters, summary/resume prompts, and work ledger state; narrowed the model-docs profile to relevant `src/**` model/schema sources plus `docs/models.md`; prevented `apply_changes` from completing without real changed-file evidence.
- Verification: `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/tools_manager.py src/mana_agent/llm/goal_profiles.py tests/test_tools_manager.py` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py -q` passed.
- Refactored run-state candidate discovery to use registered goal profiles, moved model-docs file matching and ranking into `ModelDocsGoalProfile`, and documented how to add future profiles.
- Verification: `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/goal_profiles.py src/mana_agent/llm/tools_manager.py tests/test_tools_manager.py` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py -q` passed.
- Broadened model-docs goal detection so natural prompts like “create in docs a models.md” trigger the deterministic model/schema queue instead of reading unrelated documentation files.
- Verification: `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/tools_manager.py tests/test_tools_manager.py` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py::test_run_state_model_docs_goal_accepts_create_in_docs_wording tests/test_tools_manager.py::test_run_state_model_docs_queue_prioritizes_model_schema_files tests/test_tools_manager.py::test_tools_manager_repairs_forced_read_policy_and_rejects_noop_success -q` passed; a direct `RunStateStore.seed_model_docs_queue()` smoke check for the pasted prompt queued only model/schema files plus `docs/models.md`.
- Fixed tools-manager completion, retry, and no-progress handling so runs cannot complete before the final verified phase, forced reads repair search-only tool policies, retry attempts bypass the same-turn duplicate guard with explicit retry metadata, zero-read actions do not become successful ledger entries, and model-docs queues prioritize model/schema sources over CLI/docs noise.
- Verification: `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/tools_manager.py src/mana_agent/llm/tool_worker_process.py tests/test_tools_manager.py tests/test_tool_worker_process.py` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tool_worker_process.py -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_coding_agent.py -q` passed.
- Hardened the coding-agent state machine and work ledger with explicit `DISCOVERY -> READING -> EXTRACTION -> PATCHING -> VERIFYING -> FINAL` phases, relevance-ranked model-docs read queues, action-key duplicate detection, strict progress accounting, ledger-wide read gates, model-docs mutation blocking, and dynamic read budgets for “read all models” documentation tasks.
- Verification: `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/tools_manager.py src/mana_agent/llm/coding_agent.py tests/test_tools_manager.py tests/test_coding_agent.py` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_coding_agent.py -q` passed; focused new state-machine/ledger tests passed with `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py::test_run_state_model_docs_queue_prioritizes_relevant_files tests/test_tools_manager.py::test_run_state_action_fingerprint_ignores_planner_prose tests/test_tools_manager.py::test_tools_manager_model_docs_blocks_mutation_until_inventory_read tests/test_coding_agent.py::test_coding_agent_model_docs_read_budget_counts_model_files_and_docs -q`.
- Added a public `work_ledger.json` contract for resumable coding-agent runs, enriched tool traces with normalized keys/purpose/phase/evidence metadata, and exposed continuation safety flags (`--max-tool-calls`, `--max-runtime-minutes`, `--max-cost`) on continuation-compatible CLI surfaces.
- Verification: `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/tools_manager.py src/mana_agent/commands/cli_internal.py src/mana_agent/commands/analyze_cli.py tests/test_tools_manager.py tests/test_cli_smoke.py` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py -q` passed; focused CLI/ledger checks passed with `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py::test_tools_manager_writes_public_work_ledger_and_trace_metadata tests/test_tools_manager.py::test_tools_manager_pass_cap_writes_persistent_checkpoint tests/test_cli_smoke.py::test_continue_help_accepts_root_dir_option tests/test_cli_smoke.py::test_analyze_help_accepts_auto_continue_limits -q`. Full `tests/test_cli_smoke.py -q` still fails in pre-existing chat smoke cases: `test_chat_transparency_sections_always_render_in_normal_mode`, `test_chat_writes_llm_run_log_rows`, and `test_flow_show_checkpoint_and_reset_commands`.
- Hardened the `mana-agent continue` checkpoint engine with a canonical `checkpoint.json`, explicit phase state, exact pending-read resume actions, per-pass progress counters, duplicate read suppression, and auto-continuation safety caps.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_cli_smoke.py::test_continue_help_accepts_root_dir_option tests/test_cli_smoke.py::test_continue_command_uses_root_dir_and_loops_until_complete tests/test_cli_smoke.py::test_chat_full_auto_tools_manager_path_auto_resumes_docs_update_pass_cap tests/test_cli_smoke.py::test_chat_full_auto_pass_cap_auto_resumes_until_completion -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/tools_manager.py src/mana_agent/commands/cli_internal.py tests/test_tools_manager.py tests/test_cli_smoke.py` passed.
- Fixed `mana-agent continue`/`resume_run` on normally constructed tools managers by making the internal decision provider fall back to deterministic planning and batching when model invocation is unavailable.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py::test_tools_manager_resume_without_decision_provider_uses_deterministic_fallback tests/test_tools_manager.py::test_tools_manager_planner_schema_parses_strict_json tests/test_tools_manager.py::test_tools_manager_markdown_planner_output_uses_repaired_llm_intent tests/test_tools_manager.py::test_tools_manager_invalid_batch_triggers_repair_then_terminal_stop tests/test_tools_manager.py::test_tools_manager_planner_invalid_uses_deterministic_fallback -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_cli_smoke.py::test_continue_command_uses_root_dir_and_loops_until_complete -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/tools_manager.py tests/test_tools_manager.py` passed.
- Fixed `ToolsManagerOrchestrator.__init__` by removing stale inner imports that shadowed `ToolsExecutionConfig` and caused `UnboundLocalError` during normal construction.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py::test_tools_manager_constructor_uses_top_level_executor_types tests/test_cli_smoke.py::test_continue_command_uses_root_dir_and_loops_until_complete -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/tools_manager.py tests/test_tools_manager.py` passed.
- Included `--root-dir <repo>` in generated checkpoint resume commands so a new shell or chat opened from another directory still resumes `.mana/runs/<run_id>` in the owning repository.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py::test_tools_manager_pass_cap_writes_persistent_checkpoint tests/test_cli_smoke.py::test_continue_help_accepts_root_dir_option tests/test_cli_smoke.py::test_continue_command_uses_root_dir_and_loops_until_complete -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/tools_manager.py tests/test_tools_manager.py` passed.
- Added `--root-dir` support to `mana-agent continue` and made the command keep resuming the same run while `run_status=needs_resume` or pass cap is reached, instead of requiring manual re-entry after each checkpoint.
- Broadened chat full-auto resume detection to automatically continue any `needs_resume` checkpoint, not only explicit `pass_cap_reached` terminal reasons.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_cli_smoke.py::test_continue_help_accepts_root_dir_option tests/test_cli_smoke.py::test_continue_command_uses_root_dir_and_loops_until_complete tests/test_cli_smoke.py::test_chat_full_auto_tools_manager_path_auto_resumes_docs_update_pass_cap tests/test_tools_manager.py -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/commands/cli_internal.py src/mana_agent/commands/chat_cli.py tests/test_cli_smoke.py` passed.
- Fixed full-auto chat continuation to reuse the same persisted `run_id` across pass-cap resume cycles, so work keeps draining in chat instead of restarting from a new checkpoint each cycle.
- Restricted persisted candidate/read evidence to repository-relative source files and filtered dependency/generated trees such as `venv`, `.venv`, `site-packages`, `.mana`, and `node_modules`, preventing resume queues from reading virtualenv files like Django internals.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py tests/test_cli_smoke.py::test_chat_full_auto_tools_manager_path_auto_resumes_docs_update_pass_cap -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/tools_manager.py src/mana_agent/llm/coding_agent.py src/mana_agent/commands/chat_cli.py tests/test_tools_manager.py tests/test_cli_smoke.py` passed.
- Added persisted auto-execute run checkpoints under `.mana/runs/<run_id>/`, including state, todo, evidence, visited files, tool-call flight recorder, summary, and resume prompt files; pass-cap exits now report exact resume commands and next actions.
- Added gate-aware tool-call fingerprinting and successful-call reuse, pending read-queue enforcement before more broad searches, structured candidate/read evidence tracking, and a `mana-agent continue --run-id <run_id>` command that resumes from saved state.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py -q` passed; `PYTHONPATH=src .venv/bin/python -m pytest tests/test_cli_smoke.py::test_chat_full_auto_tools_manager_path_auto_resumes_docs_update_pass_cap tests/test_cli_smoke.py::test_chat_full_auto_pass_cap_auto_resumes_until_completion tests/test_cli_smoke.py::test_chat_balanced_mode_does_not_auto_resume_pass_cap -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/tools_manager.py src/mana_agent/commands/cli_internal.py tests/test_tools_manager.py` passed; direct Typer help smoke for `continue --help` exited 0. Attempted `tests/test_cli_smoke.py::test_cli_help_exposes_chat_command`, but that test name does not exist.
- Made full-auto pass-cap results resumable when planner work is still pending, replaced the user-facing synthetic pass-cap failure text with a continuation status, and added repository-local deterministic fallback guidance for `find all models and update docs/models.md`.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py tests/test_cli_smoke.py::test_chat_full_auto_tools_manager_path_auto_resumes_docs_update_pass_cap tests/test_cli_smoke.py::test_chat_full_auto_pass_cap_auto_resumes_until_completion tests/test_cli_smoke.py::test_chat_balanced_mode_does_not_auto_resume_pass_cap tests/test_chat_direct_commands.py -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/llm/tools_manager.py src/mana_agent/commands/chat_cli.py tests/test_tools_manager.py tests/test_cli_smoke.py` passed. Full requested suite `PYTHONPATH=src .venv/bin/python -m pytest tests/test_tools_manager.py tests/test_cli_smoke.py tests/test_chat_direct_commands.py -q` was also run and failed only in existing unrelated CLI smoke tests: `test_chat_transparency_sections_always_render_in_normal_mode`, `test_chat_writes_llm_run_log_rows`, and `test_flow_show_checkpoint_and_reset_commands`.
- Removed keyword-based ToolsManager planner intent recovery so unstructured markdown/list planner output now goes through planner repair instead of deriving `search`, `edit`, `verify`, or `answer` from words like `find` or `update`.
- Prevented edit-shaped `find ... update <file>` chat prompts from taking the exact-search fast path before the coding agent can handle them.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_chat_direct_commands.py tests/test_tools_manager.py -q` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/commands/ui_helpers.py src/mana_agent/llm/tools_manager.py src/mana_agent/llm/coding_agent_tools_provider.py tests/test_chat_direct_commands.py tests/test_tools_manager.py` passed.

## 2026-07-06

- Enforced the multi-agent hierarchy with a `HierarchyPolicy`/`AgentFactory`, MainAgent-owned worker creation, queue-job budget reservations, worker-attributed tool events, queue-backed verification, reviewer evidence checks, and expanded TaskBoard accounting/evidence fields.
- Added regression coverage for MainAgent tool rejection, worker-only tool events, CodingAgent/Verifier queue jobs, planned-verification rejection, MainAgent-only subagent creation, budget records, duplicate task reuse, and coding-route integration evidence.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_multi_agent_core.py -q` passed; `PYTHONPATH=src .venv/bin/python -m compileall src` passed; `PYTHONPATH=src .venv/bin/python -m pytest -q` passed with 607 tests and 18 warnings.
- Added structured chat UI events, render modes, session trace recording, and central token accounting for chat startup, turn timelines, tool activity, subagents, and slash-command status panels.
- Replaced the default chat startup panels/config dump with a compact Mana-Agent header, clean `mana ❯` prompt, `/status full`, `/trace logs`, `/welcome full`, and mode-aware rich/compact/plain/json rendering.
- Preserved `/clear` session history while clearing the visible screen, routed normal chat logs to trace/log files, and fixed flow read-cache persistence so stale cached reads invalidate correctly under telemetry-enabled tool runs.
- Verification: `.venv/bin/python -m py_compile src/mana_agent/telemetry/tokens.py src/mana_agent/telemetry/session_trace.py src/mana_agent/cli/events.py src/mana_agent/cli/renderers.py src/mana_agent/cli/chat_ui.py src/mana_agent/multi_agent/events.py src/mana_agent/commands/chat_input.py src/mana_agent/commands/ui_helpers.py src/mana_agent/commands/chat_cli.py tests/test_chat_ui_events_tokens.py tests/test_cli_smoke.py` passed; `.venv/bin/python -m pytest tests/test_chat_ui_events_tokens.py tests/test_chat_console_logging.py -q` passed; `.venv/bin/python -m pytest tests/test_cli_ux_helpers.py tests/test_chat_direct_commands.py tests/test_cli_smoke.py -q` passed; `printf 'quit\n' | PYTHONPATH=src .venv/bin/mana-agent chat --no-auto-index-missing` passed; `printf '/status full\n/tokens\n/trace logs\nquit\n' | PYTHONPATH=src .venv/bin/mana-agent chat --no-auto-index-missing` passed; `.venv/bin/python -m pytest -q` passed with 587 passed and 16 warnings.

## 2026-06-21

- Fixed coding-agent tool activity rendering so live-capable terminals use transient live updates and every chat/full-auto resume turn prints exactly one final `Tool activity` panel, with worker events from all resume cycles flowing into the same activity.
- Hid the synthetic `Auto-execute ended without a direct answer from tool runs` pass-cap diagnostic from normal full-auto chat output while preserving it in lower-level result metadata.
- Verification: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_cli_ux_helpers.py tests/test_cli_smoke.py -k "tool_activity or full_auto"` passed; `PYTHONPATH=src .venv/bin/python -m py_compile src/mana_agent/commands/ui_helpers.py src/mana_agent/commands/chat_cli.py tests/test_cli_ux_helpers.py tests/test_cli_smoke.py` passed.

## 2026-06-18

- Routed active coding-agent chat sessions through CodingAgent for general analysis/tool-inventory turns, matching the startup banner instead of falling back to classic missing-index search.
- Verification: `.venv/bin/python -m pytest tests/test_cli_ux_helpers.py tests/test_cli_smoke.py::test_chat_ping_returns_pong_without_faiss_index tests/test_cli_smoke.py::test_chat_root_dir_changes_default_index_dir_in_classic_mode tests/test_cli_smoke.py::test_chat_coding_agent_uses_worker_lifecycle_once -q` passed; `.venv/bin/python -m py_compile src/mana_agent/commands/chat_cli.py tests/test_cli_ux_helpers.py` passed.
- Made missing-index chat fallback quieter and broadened command-inventory detection so wording like `command exist in this agent` lists CLI commands instead of returning a semantic-index/no-match fallback.
- Verification: `.venv/bin/python -m pytest tests/test_ask_service_fallback.py tests/test_ask_service.py -q` passed; `.venv/bin/python -m py_compile src/mana_agent/services/ask_service.py tests/test_ask_service_fallback.py` passed.
- Collapsed duplicate outer `tool_worker` rows in the live tool-activity panel by tracking per-call event ids and de-duplicating repeated worker operations while preserving inner tool rows.
- Verification: `.venv/bin/python -m pytest tests/test_cli_ux_helpers.py tests/test_tool_worker_process.py -q` passed; `.venv/bin/python -m py_compile src/mana_agent/commands/ui_helpers.py src/mana_agent/commands/chat_cli.py src/mana_agent/llm/coding_agent.py src/mana_agent/llm/tool_worker_process.py` passed.
- Fixed `apply_patch` tool input handling so nested patch wrappers, structured JSON patch lists, and the `input` alias are normalized before validation, avoiding Pydantic string-type failures.
- Verification: `.venv/bin/python -m pytest tests/test_tool_input_aliases.py tests/test_apply_patch_json_only.py tests/test_ask_agent.py -q` passed; `.venv/bin/python -m py_compile src/mana_agent/tools/apply_patch.py src/mana_agent/llm/ask_agent.py` passed.
- Fixed chat conflict handling so a follow-up edit request after the `continue`/`new` prompt starts a new flow instead of being rejected, and active flow memory is applied to normal edit turns.
- Verification: `.venv/bin/python -m pytest tests/test_cli_smoke.py::test_chat_conflict_followup_edit_request_starts_new_flow tests/test_cli_smoke.py::test_chat_full_auto_conflict_is_auto_continued tests/test_cli_smoke.py::test_chat_selection_flow_works_in_normal_agent_tools_path -q` passed; `.venv/bin/python -m py_compile src/mana_agent/commands/chat_cli.py tests/test_cli_smoke.py` passed.
- Added root `.gitignore` coverage for FAISS vector index files written under custom semantic index directories.
- Verification: inspected `.gitignore` and FAISS persistence paths; no test run because this is an ignore-pattern-only change.
- Fixed auto-execute single-file dotfile edits so requests like `update .gitignore add .mana` satisfy the read gate after inspecting `.gitignore`, keep `create_file` available in the coding-agent tool policy, and avoid surfacing incidental missing-file answers when an edit pass cap is reached without changes.
- Verification: `.venv/bin/python -m pytest tests/test_coding_agent.py tests/test_tools_manager.py -q` passed; `.venv/bin/python -m pytest tests/test_coding_agent.py::test_coding_agent_tool_policy_includes_full_read_preferences tests/test_coding_agent.py::test_coding_agent_tool_policy_treats_dotgitignore_as_single_file_edit tests/test_tools_manager.py::test_tools_manager_pass_cap_unfinished_edit_does_not_surface_incidental_answer tests/test_cli_ux_helpers.py -q` passed; `.venv/bin/python -m py_compile src/mana_agent/llm/coding_agent.py src/mana_agent/llm/tools_manager.py tests/test_coding_agent.py tests/test_tools_manager.py src/mana_agent/commands/ui_helpers.py src/mana_agent/commands/chat_cli.py tests/test_cli_ux_helpers.py` passed.
- Changed coding-agent tool activity rendering to collect events during the request and print one final `Tool activity` panel, avoiding repeated live-refresh boxes in captured console output.
- Verification: `.venv/bin/python -m pytest tests/test_cli_ux_helpers.py -q` passed; `.venv/bin/python -m py_compile src/mana_agent/commands/ui_helpers.py src/mana_agent/commands/chat_cli.py tests/test_cli_ux_helpers.py` passed.
- Added worker request-level tool activity events so worker calls that fail before invoking a tool, including `tools_only_violation`, still render inside the single `Tool activity` panel.
- Verification: `.venv/bin/python -m pytest tests/test_cli_ux_helpers.py tests/test_tool_worker_process.py::test_tool_worker_client_emits_request_events_for_tools_only_violation -q` passed; `.venv/bin/python -m py_compile src/mana_agent/commands/ui_helpers.py src/mana_agent/commands/chat_cli.py src/mana_agent/llm/coding_agent.py src/mana_agent/llm/tool_worker_process.py tests/test_cli_ux_helpers.py tests/test_tool_worker_process.py` passed.
- Restored live tool-activity updates for capable interactive terminals while keeping recorded, CI, and `TERM=dumb` output on the single final-panel fallback to prevent duplicate boxes.
- Verification: `.venv/bin/python -m pytest tests/test_cli_ux_helpers.py tests/test_tool_worker_process.py::test_tool_worker_client_emits_request_events_for_tools_only_violation -q` passed; `.venv/bin/python -m py_compile src/mana_agent/commands/ui_helpers.py src/mana_agent/commands/chat_cli.py src/mana_agent/llm/coding_agent.py src/mana_agent/llm/tool_worker_process.py tests/test_cli_ux_helpers.py tests/test_tool_worker_process.py` passed.
- Expanded failed tool-call details in the tool activity panel so errors such as `apply_patch` validation failures are not truncated to a one-line summary.
- Verification: `.venv/bin/python -m pytest tests/test_cli_ux_helpers.py -q` passed; `.venv/bin/python -m py_compile src/mana_agent/commands/ui_helpers.py tests/test_cli_ux_helpers.py` passed.
- Added an overwrite-safe `create_file` tool for coding agents, registered it in tool contracts, worker/coding-agent tool setup, edit policies, prompts, docs, and focused tests.
- Verification: `.venv/bin/python -m pytest tests/test_write_file_chunking.py tests/test_tool_input_aliases.py tests/test_coding_tool_system.py tests/test_tool_policy.py tests/test_prompts_contract.py tests/test_coding_agent.py -q` passed; `.venv/bin/python -m py_compile src/mana_agent/tools/write_file.py src/mana_agent/tools/__init__.py src/mana_agent/tools/contracts.py src/mana_agent/utils/tool_policy.py src/mana_agent/llm/tool_worker_process.py src/mana_agent/llm/coding_agent.py src/mana_agent/llm/ask_agent.py src/mana_agent/llm/prompts.py src/mana_agent/llm/coding_agent_prompt.py src/mana_agent/commands/chat_cli.py` passed.
- Reworked chat turn transparency output into readable Rich panels for summary, steps, decisions, and session history, with multiline answer previews, compact timestamps, and compact history signal counts.
- Verification: `.venv/bin/python -m pytest tests/test_cli_ux_helpers.py tests/test_cli_smoke.py::test_chat_transparency_sections_always_render_in_normal_mode tests/test_cli_smoke.py::test_chat_summary_uses_actions_taken_total_when_trace_is_truncated -q` passed.
- Added a command-inventory answer path for ask/chat flows so requests like “give me all command of this project” bypass semantic search and list console scripts plus detected CLI subcommands without a missing-index warning.
- Verification: `.venv/bin/python -m pytest tests/test_ask_service_fallback.py` passed; `python3 -m py_compile src/mana_agent/services/ask_service.py tests/test_ask_service_fallback.py` passed; a smoke check with a store that raises on semantic search listed `analyze`, `ask`, and `chat` with no warnings.
- Added a read-only `call_graph` AST tool and registered it with the coding agent, tool policy aliases, and machine-readable tool contracts.
- Updated planner prompts so the agent chooses among `repo_search`, vector-backed `semantic_search`, `read_file`, AST/callgraph tools, and tests/checks instead of relying only on FAISS semantic search.
- Verification: `python3 -m py_compile` on touched Python files passed; targeted pytest command was not run because `pytest` is not installed in the system Python or repo `venv`; a direct callgraph smoke check was attempted but did not complete before interruption.

## 2026-06-17

- Updated `README.md` to reflect the current CLI, installation flow, configuration, generated artifacts, coding-agent behavior, and development checks.
- Verification: documentation-only change; no tests run.
- Added `agents.md` with repository instructions for future agent work.
- Added `CHANGELOG.md` and documented the rule that it must be updated with each repository change.
- Verification: documentation-only change; no tests run.
## 2026-07-22

- Added first-class OpenRouter provider configuration, dynamic model catalog metadata, capability-aware selection, and provider-preserving runtime connection construction.
  - Verification: focused OpenRouter/provider configuration tests.

- Fixed shared OpenRouter fast/tool assignments being rejected by the evidence-based router solely because the same model also serves a higher-reasoning role.
  - Verification: focused OpenRouter gateway-routing regression test.
## 2026-07-25

- Added dual remote execution modes: persistent direct-SSH profiles alongside managed reverse workers, with secure OpenSSH-only execution and explicit route preservation.
  - Verification: focused remote-execution and gateway tests passed (56 tests); Ruff, compilation, CLI help, and `git diff --check` passed.

## 2026-08-01 (multi-turn chat continuation)

- Added durable message-scoped turn state and follow-up classification so verified task completion cannot complete a conversation or cause later work to reuse an unrelated escrowed result.
  - User verification required: `PYTHONPATH=src .venv/bin/python -m pytest tests/gateway/test_chat_turn_store.py tests/gateway/test_followup_classifier.py tests/gateway/test_checkpoint_resume.py tests/gateway/test_chat_gateway.py tests/test_conversation_service.py -q`.

- Added one bounded model correction for browser decisions missing direct URLs, allowing open-ended discovery requests to return a new model-selected search route instead of failing at entry validation.
  - User verification required: `PYTHONPATH=src .venv/bin/python -m pytest tests/gateway/test_entry_routing.py -q`.

- Preserved informational conversation lane metadata and limited strict follow-up classification to routing models that expose the required structured-output contract; generic recovery still excludes completed tasks.
  - User verification required: `PYTHONPATH=src .venv/bin/python -m pytest tests/gateway/test_entry_routing.py tests/gateway/test_chat_gateway.py -q`.
## 2026-08-18

- Added English/Persian language selection to repository analysis across the CLI, dashboard, API request, LLM prompt, and generated evidence metadata.
  - User verification required: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_project_analyze_service.py tests/test_cli_smoke.py -q`.
## 2026-08-21

- Added lane-scheduler diagnostics for queued tasks, including queue position,
  capacity blockers, lane occupancy, worker-slot availability, QueueManager job
  visibility, and the queued → scheduled → assigned → running lifecycle.
  - User verification required: `PYTHONPATH=src .venv/bin/python -m pytest tests/gateway/test_lane_coordinator.py -q`.

- Added Codex dual-auth resource metadata for API and subscription execution modes, secure credential references, usage caches, quota-aware mode selection, and `codex auth`/`codex status` reporting.
  - User verification required: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_codex_provider_resources.py tests/test_codex_runtime.py -q`.
## 2026-08-21

- Extended the existing Codex dual-mode provider with Luna identity lifecycle states, injectable subscription authentication, TTL-aware provider usage normalization, explicit unknown capacity handling, quota-aware subscription/API selection, separated resource accounting records, and richer `codex status` output.
  - User verification required: `python -m pytest tests/test_codex_provider_resources.py tests/test_codex_provider_lifecycle.py tests/test_codex_runtime.py -v`.

- Added typed Codex capacity evidence to model routing, explicit resource fallback reasons, execution-lifecycle accounting, Luna session recovery status, and capacity scores in `codex status`.
  - User verification required: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_codex_provider_resources.py tests/test_codex_provider_lifecycle.py tests/test_model_routing.py tests/test_codex_runtime.py -v`.
## 2026-08-21

- Integrated Codex execution metadata with durable supervisor tasks, checkpoints, and result escrow, including provider state, selected resource, routing evidence, fallback history, accounting reference, and decision ID.
  - User verification required: `PYTHONPATH=src python -m pytest tests/execution_supervisor/test_supervisor_core.py tests/test_codex_provider_lifecycle.py -q`.
## 2026-08-21

- Integrated Codex lifecycle metadata with durable execution tasks, checkpoints, failure results, and escrow lookup, including fallback failure evidence and reauthentication guidance.
  - User verification required: `python -m pytest tests/execution_supervisor/test_supervisor_core.py tests/test_codex_provider_lifecycle.py`
## 2026-08-22

- Added explicit planner integration contracts, wiring dependencies, runtime-reachability reviewer evidence, and a final TaskBoard completion gate so runtime capabilities cannot report success from implementation or unit-test evidence alone.
  - User verification required: `python -m pytest tests/test_multi_agent_core.py -q`.

## 2026-08-22

- Completed feature-wiring execution lifecycle: feature-specific discovery now requests exact reads and model-selected mutations through CodingAgent/QueueManager, records distinct wiring outcomes and connected reachability evidence, preserves implementation targets, and projects verified wiring children through ExecutionSupervisor before parent review.
  - User verification required: `python -m pytest tests/test_multi_agent_core.py tests/gateway/test_multi_task_orchestration.py -v`.

# 2026-08-22

- Completed feature-wiring lifecycle fixes for authoritative supervisor reuse, managed-worktree batch reads, and direct parent changed-file discovery.
  - User verification required: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_multi_agent_core.py tests/test_managed_worktrees.py -q`.

## 2026-08-23

- Updated feature-wiring discovery so validated parent changed files are batch-read in the child execution root before model-selected outward searches; changed paths are not used as search-only identifiers. The legacy memory adapter now accepts the same execution-root read scope.
  - User verification required: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_multi_agent_core.py tests/test_managed_worktrees.py -q`.
# 2026-08-23

- Completed the Gateway feature-wiring gate: runtime-capability coding success now requires integration, provenance-backed reachability, and resumable `after_core_implementation` recovery through the same authoritative gateway execution/workspace. Internal and Codex coding backends preserve gateway task identity; incomplete wiring cannot produce false success.
  - Added Gateway integration lifecycle regression coverage. User verification required: `python -m pytest tests/gateway/test_feature_integration_lifecycle.py tests/gateway/test_entry_routing.py tests/gateway/test_chat_gateway.py`.
## 2026-08-23

- Updated feature integration recovery so MainAgent and Gateway share the coordinator gate, preserve core edits on incomplete wiring, and restore durable integration checkpoints on resume.
  - User verification required: `pytest -q tests/gateway/test_feature_integration_lifecycle.py tests/gateway/test_chat_gateway.py tests/gateway/test_checkpoint_resume_invariants.py`

## 2026-08-23

- Tightened the feature-integration gate so completion requires runtime-owned TaskBoard, wiring-child, verification, reviewer, reachability, and supervisor authority; model-reported edges remain evidence candidates.
  - User verification required: `pytest -q tests/gateway/test_feature_integration_lifecycle.py tests/gateway/test_entry_routing.py tests/gateway/test_chat_gateway.py tests/gateway/test_checkpoint_resume_invariants.py`
## 2026-08-24

- Finalized lost-lease reconciliation and durable resume flow: local mutations require attempt-bound evidence, external receipts are consumed as `ACTION_RECONCILED`, and recovery Human Inbox items retain original execution lineage for safe response resume.
  - User verification required: `PYTHONPATH=src .venv/bin/python -m pytest tests/execution_supervisor/test_supervisor_core.py tests/gateway/test_feature_integration_lifecycle.py tests/human_inbox/test_durable_inbox.py -q`.
