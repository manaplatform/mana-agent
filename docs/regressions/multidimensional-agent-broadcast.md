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
reuse identical revision-bound observations across eligible lanes.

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

## Verification

User-owned:

```bash
python -m pytest -q tests/multi_agent/test_broadcast.py tests/multi_agent/test_consultation.py tests/gateway/test_multidimensional_broadcast.py tests/evals/test_broadcast_comparison.py tests/coding/test_read_share.py
python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k main_coding_review
python -m pytest -q tests/test_multi_agent_core.py tests/coding/test_adaptive_progress.py tests/coding/test_file_evidence.py tests/gateway/test_debug_plan_mode_contract.py tests/gateway/test_coding_loop_replay.py tests/gateway/test_multi_task_orchestration.py tests/gateway/test_lane_coordinator.py tests/persistence/test_workspace_migration.py tests/runtime/test_desktop_settings_and_stream.py
```

These commands were not run by the implementing agent.
