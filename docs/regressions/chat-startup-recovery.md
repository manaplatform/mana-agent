# Chat startup recovery scanned historical escrow payloads

## Symptoms and cause

Chat gateway construction recovered the same execution store three times. Each
`recover()` pass inspected the ten incomplete December 5 tasks. Those tasks had
no `result_id` and no execution-index entry, so recovery fell through to
`results_for_task()`. That method loaded every `results/*.json` payload. On the
local store this was 941 files and 301.72 MB. One miss took 2.662 seconds; ten
misses took 28.514 seconds; one recover pass took 33.893 seconds. Three recover
passes left all ten tasks unchanged.

The leftover tasks stayed eligible because recover treated any
`waiting_inbox_item_id` as a live wait, including inbox items that had already
expired, and left `retry_scheduled` parents unchanged after backoff.

## Permanent fix

- `LocalExecutionStore` maintains task, execution, attempt, parent, turn,
  session, and workspace identity indexes plus coverage metadata.
- Indexed misses after complete coverage inspect zero unrelated payloads.
- Incomplete, corrupt, stale, or missing-reference index states are repaired
  and never treated as confirmed absence.
- Chat gateway constructs the lane coordinator first and injects that
  supervisor into Fleet.
- Initialization recovery is process-scoped and single-flight per store root.
- Waiting tasks are reconciled against inbox status. `remain_blocked` waits and
  legitimate scheduled retries stay recoverable. Unchanged evidence is
  fingerprinted so later startups do not repeat the same inspection work.

## Historical escrow retired an active retry

On 2026-12-21, a coding retry acquired a generation-three lease, resumed the
native agent, and checkpointed a new debugging report. Recovery then applied a
generation-one failure indexed under the same task. It marked generation three
failed and cleared its lease before the expiry. The active worker surfaced
`LEASE_LOST_DURING_EXECUTION` at its next fenced boundary.

The supervisor now looks up escrow by task, attempt ID, and generation before
using it for recovery, result lookup, checkpoint eligibility, or terminal
publication. Recovery compares the task version before applying a result. Each
attempt keeps its own receipt, and the execution index retains the receipt
history. Conflicting writes within one attempt still fail. Older records
without attempt IDs remain readable for tasks without an attempt ID.

The affected task retained a later research checkpoint even after the old
receipt overwrote its provider metadata. On an authorized retry, coding research
can recover the newer delivered report and pending decision from that checkpoint
after checking the task, attempt, workspace, and backend. It reuses the recorded
delivery instead of invoking that coding continuation again.

### A stale scheduler runtime could still retire a Desktop lease

After Desktop restarted on the corrected Core, the same task lost its lease
again. macOS recorded the local scheduler process exiting at 23:02:46 local
time, 155 ms after the stale recovery event. It ran Core 0.16.1 from the
scheduler snapshot under `~/.mana/automations/runtime`. That process opened the
same execution store as Desktop and could apply the original escrow bug even
while waiting for an automation to become due.

An idle scheduler poll now returns before initializing the execution
supervisor. A due run still claims its automation lease and uses the current
supervisor. Existing local scheduler snapshots need to be refreshed when Core
changes shared recovery behavior. Refresh the executable snapshot without
changing schedule definitions or task records, and retain the prior runtime
for rollback.

An isolated replay used the incident's attempt identities and old failure
receipt. The old scheduler snapshot cleared the active lease. The refreshed
snapshot preserved the lease and left the retry running. The installed local
scheduler then completed its next idle poll with its original schedule.

## Do not reintroduce

Do not scan unrelated historical execution-result JSON during routine recovery
or after an authoritative indexed miss. Do not treat incomplete index coverage
as proof that a result does not exist. Do not construct a second startup
supervisor for the same chat recovery domain. Do not skip initialization
recovery with a boolean flag before the first successful recovery completes.
Keep earlier attempt receipts available for audit while fencing task repair to
the active attempt.
Keep idle scheduler polls from starting execution-store recovery.

## Measured results

Baseline on a copy of the live store, before the index:

- one `results_for_task()` miss: 2.662 s
- ten misses: 28.568 s
- recover pass 1 / 2 / 3: 33.893 s / 30.321 s / 29.670 s
- recover invocations per gateway construction: 3

After the change, on the live store and an isolated gateway home copied from it:

- live index migration: 7.726 s, coverage complete, 941 / 941 results indexed
- routine live store open after migration: 0.010 s
- indexed lookup P95 for the ten incomplete tasks: 11.455 ms, 0 payloads inspected
- live recover: 0.958 s, 0 payloads inspected
- isolated `AgentChatGateway` construction: 2.843 s, one successful init recovery

The ten leftover tasks stayed incomplete after generalized reconciliation:

- `task_20261205_000001`, `000003`, `000007`: `retry_scheduled`, no escrow result
- `task_20261205_000002`, `000004`, `000008`: `waiting`; inbox expired with `remain_blocked`
- `task_20261205_000012`, `000014`, `000016`, `000018`: `waiting`; inbox expired with `resume_on_expiry`, resume refused because the parent is `failed`

A backup of the pre-reconcile store is at `/tmp/mana-live-backup-20261218212431`.

## Migration, rollback, and verification

First open of a legacy store builds the identity indexes once. Later startups
reuse `results_index_meta.json`. Rollback is to restore the previous store
code; leftover index files are ignored by older readers and do not replace
authoritative `results/` payloads. To rebuild indexes, delete
`results_index_meta.json` and the identity-index directories, then open the
store. Do not delete `results/`.

```sh
venv/bin/python -m pytest -q \
  tests/execution_supervisor/test_escrow_index.py \
  tests/execution_supervisor/test_startup_recovery_runtime.py \
  tests/execution_supervisor/test_stale_task_reconciliation.py \
  tests/execution_supervisor/test_result_escrow_recovery.py \
  tests/gateway/test_chat_startup_recovery.py \
  tests/gateway/test_lane_coordinator.py
```
