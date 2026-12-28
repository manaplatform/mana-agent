# Multidimensional agent broadcast

This runbook covers the optional 1 Main + 4 Coding + 8 Tools topology, the
shared board broadcast interface, and peer consultation. Production turns
still enter through `AgentChatGateway`, lane admission, and the realtime
Internal AUTO/DEBUG loop. External Codex keeps its inner loop. PLAN stays
staged.

## Defaults and activation

All three features are off by default:

```toml
MANA_ADAPTIVE_MULTI_AGENT_ENABLED = false
MANA_AGENT_CONSULTATION_ENABLED = false
MANA_AGENT_BROADCAST_ENABLED = false
```

A concrete 1/4/8 profile:

```toml
MANA_ADAPTIVE_MULTI_AGENT_ENABLED = true
MANA_AGENT_CONSULTATION_ENABLED = true
MANA_AGENT_BROADCAST_ENABLED = true
MANA_CODING_SLOTS = 4
MANA_TOOLS_MODEL_SLOTS = 8
MANA_LANE_GLOBAL_WORKER_LIMIT = 8
MANA_AGENT_MAX_CONCURRENT_MODEL_CALLS = 4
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
slots, and degraded capacity. Coding pool status lists claimed slots.

Activity remains in the existing Activity and Coding Activity panels.
Broadcast notifications never grant tool authority.

## Board inventory

| Surface | Producer | Owner | Events | Consumers | Revision | Recovery |
| --- | --- | --- | --- | --- | --- | --- |
| TaskBoard | TaskBoard.save | TaskBoard / supervisor | `task.updated` | coding slots, Main | task metadata | reload TaskBoard |
| File evidence | FileEvidenceStore.mark_stale | FileEvidenceStore | `evidence.stale` | coding slots | file sha256 | reread source |
| Adaptive progress | native coding assignment | assignment | progress deltas | owner loop | source revision | checkpoint |
| Verification receipts | isolated check / supervisor | supervisor | terminal receipts | Main completion review | input versions | rerun check |
| Locks | LaneCoordinator | LaneCoordinator | lock acquired/released | scheduler | lease | supervisor fencing |
| Consultation | DecisionRoom / ConsultationService | coding owner | requested/answered/closed | owner | blocker revision | continue locally |
| MessageBus discussions | agents | MessageBus | questions/answers | addressed agents | discussion id | DiscussionStore |
| Memory | verified repair observer | scoped memory | none as authority | later assignments | source digest | invalidate stale |
| Queues | ToolRunner | admitted owner | operation receipts | coding loop | attempt id | reconcile receipts |
| Control | supervisor / user | supervisor | cancellation, permission | all scoped subscribers | attempt generation | settle in-flight work |
| Main coding review | Main / control | coding assignment | `review.requested`, `review.decided` | Coder, Main | review id | drain broadcast snapshot |

Authoritative stores stay in place. Consumers take a scoped snapshot plus a
revision cursor. Expired history rebuilds from current state.

## Comparison commands

Scripted, no paid inference:

```bash
python -m pytest -q tests/evals/test_broadcast_comparison.py tests/gateway/test_multidimensional_broadcast.py
```

Compare four modes on the same frozen fixtures: baseline, features disabled,
adaptive without consultation, and full adaptive. Record solved/unresolved
counts, model calls, consultation calls, and shared-read reuse. Do not infer
a live speedup from fewer calls alone. Live trials need separate provider
authorization.

## Rollback

1. Set `MANA_ADAPTIVE_MULTI_AGENT_ENABLED`, `MANA_AGENT_CONSULTATION_ENABLED`,
   and `MANA_AGENT_BROADCAST_ENABLED` back to false.
2. Let in-flight coding assignments settle or cancel through the existing
   supervisor. Do not replay mutations or paid model calls.
3. Resume through the original gateway owner and `adaptive-coding` child.
4. Default lane concurrency remains 2 coding jobs / 2 subagents unless an
   operator override is still present in `MANA_LANE_CONTRACTS`.

Adaptive execution and consultation can be disabled independently.

## Do not reintroduce

Do not start a second MainAgent lifecycle on the gateway path. Do not spend
the 24-message discussion budget on machine progress events. Do not treat
peer advice as verification. Do not add a consultation, Tools inference, or
coordinator round trip to a simple known edit. Do not block ordinary Coder
turns on mission or stall review; publish those decisions on the broadcast
hub and consume them at the next loop boundary. Keep sensitive-action and
completion reviews as gates before the irreversible or terminal step.
