# Multidimensional agent broadcast

## Simple edits must stay cheap

A known local edit previously risked extra coordinator work if consultation,
Tools-model analysis, or multi-coder dispatch ran by default. The production
AUTO/DEBUG path now keeps one coding owner unless adaptive multi-agent
execution is enabled and Main names independent assignments.

Consultation is model-selected. Tools slots are advisory and cannot execute
commands. Machine progress events do not consume the discussion budget.

## Root cause of the earlier gap

MessageBus stored broadcasts, but production coding loops did not consume
inboxes. Untargeted messages matched every inbox. The 24-message cap applied
to all traffic. Coding concurrency stayed at one adaptive child, and
consultation APIs were unused.

## Permanent fix

Broadcast uses a sparse subscription index, a workspace SQLite outbox, and
task-scoped delivery. Consultation extends DecisionRoom and is offered on
the native loop, including before a final no-progress result. Shared reads
reuse identical revision-bound observations across eligible lanes. Source
coverage is shared by path, revision, digest and authorization rather than by
tool name.

## Do not reintroduce

- Do not force consultation by keyword, timer, or read count.
- Do not let a Tools model run commands or mutate state.
- Do not steal an active supervisor lease to reassign coding work.
- Do not treat advice, relayed messages, or repeated equivalent reads as
  progress or verification.
- Do not enable the 1/4/8 topology as an unqualified default.
- Do not run Main mission or stall review as a synchronous Coder barrier.
- Do not execute a sensitive action or accept completion before that review
  decision is settled.
- Do not deliver Main review only through an in-process return; publish
  `review.requested` and `review.decided` on the broadcast hub.
- Do not accept CONTINUE: C, CONTINUE: A, or other generic stall summaries.
- Do not persist advisory Main guidance after the observed source revision
  changes, and do not let that stale guidance override a newer mutation.
- Do not resolve concurrent Coding work through the first AgentRole.CODING
  registry node when an assignment already has an owner.
- Do not route a selected peer or Tools slot through Main's model.
- Do not ask a mission, sensitive-action, or completion review for stall
  directives or other StallReviewDecision fields. Those fields belong only
  to stalled reviews.

## Recorded DEBUG stall

A recorded DEBUG run spent most of its time in Coding inference, issued
repeated reads, and accepted generic Main CONTINUE summaries without an
edit. The current contract requires an actionable stall directive, exposes
implementation readiness when exact source is retained, and re-reviews when
that source arrives. Reproduce the read-loop guard with
`tests/gateway/test_coding_performance_regressions.py::test_recorded_read_loop_receives_actionable_stall_guidance`.

## Mission review rejected stall fields

A live AUTO turn failed with `Main could not make a valid mission decision
(ValidationError)` after Main returned a mission payload. The shared review
prompt asked every point for a stall directive, target, objective, and
reason. Mission validation uses `CodingReviewDecision`, which forbids extra
fields, so a stall-shaped mission reply could not be accepted. Stall review
on the same turn succeeded because it used `StallReviewDecision`.

The permanent fix keeps point-specific instructions, leaves stall fields on
stalled reviews only, allows one bounded native repair for mission and stall
reviews, and reports the failed schema fields without accepting an invalid
mission decision.

User-owned verification:

```bash
python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/gateway/test_multidimensional_broadcast.py -k 'main_coding_review or mission_review_rejects_stall_fields'
```

## Verification

User-owned:

```bash
python -m pytest -q tests/multi_agent/test_broadcast.py tests/multi_agent/test_consultation.py tests/gateway/test_multidimensional_broadcast.py tests/gateway/test_coding_performance_regressions.py tests/evals/test_broadcast_comparison.py tests/coding/test_read_share.py
python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k main_coding_review
python -m pytest -q tests/test_multi_agent_core.py tests/coding/test_adaptive_progress.py tests/coding/test_file_evidence.py tests/gateway/test_debug_plan_mode_contract.py tests/gateway/test_coding_loop_replay.py tests/gateway/test_multi_task_orchestration.py tests/gateway/test_lane_coordinator.py tests/persistence/test_workspace_migration.py tests/runtime/test_desktop_settings_and_stream.py
```

These commands were not run by the implementing agent.
