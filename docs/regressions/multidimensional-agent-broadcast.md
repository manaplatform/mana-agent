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

## Adaptive DEBUG fixtures hung the suite

On 2026-12-28, `pytest tests/gateway/test_coding_performance_regressions.py`
printed five passing dots and then stopped returning.
`test_peer_and_tools_use_assigned_slot_models` offered `analyze_tool_output`,
but its Coder kept selecting `read_file` until an advisory interpretation
already existed. That interpretation could appear only after
`analyze_tool_output`, so the branch that would call the Tools slot was
unreachable. Realtime DEBUG records turn counts without capping the loop, so
the fixture never finished. The later read-loop fixture could hang the same
way if stall guidance never arrived, or if a live checkout check never
returned `passed: true`.

The permanent fix makes the slot-model Coder read once, then analyze, then
edit. Both realtime DEBUG fixtures bound their model turns and mock checkout
verification, matching the other gateway coding fixtures. A stuck fixture now
returns a blocked coding result and fails the assertion.

**Do not reintroduce** a Coder that repeats the same read while the advisory
Tools call is still unused, an unbounded realtime DEBUG fixture loop, or a
live checkout check in these offline gateway fixtures.

User-owned verification:

```bash
python -m pytest -q tests/gateway/test_coding_performance_regressions.py
```

## Late reviews and native Git reads

On 2026-12-29, two saved AUTO/DEBUG continuations placed a late mission
review before the provider's assistant tool group. The accepted prefix hash
matched when the review moved after the correlated results. A separate run
rebound the team profile to the provider capability object after a repository
tool. The native loop now keeps separate bindings and consumes late guidance
at the next legal boundary. A malformed advisory reply is discarded. Required
reviews still gate their own actions.

The Git incident had three selected Git operations and three receipts.
Concurrent discovery duplicated root probes and each read triggered an
additional status, branch and HEAD survey. Native reads now share root
discovery and execute the selected command. Git mutation preflight and
approval checks retain their own observations.

An OpenAI Responses request returned HTTP 400 after three completed tool
groups. The stored provider prefix matched its fingerprint. The last tool
output was 35,544 bytes. The provider details did not establish the rejected
field. The runtime projects investigation children individually, preserves
their evidence references and retains safe protocol diagnostics when supplied.
The cause of that rejection is unresolved.

## Do not reintroduce

- Do not force consultation by keyword, timer, or read count.
- Do not let a Tools model run commands or mutate state.
- Do not steal an active supervisor lease to reassign coding work.
- Do not treat advice, relayed messages, or repeated equivalent reads as
  progress or verification.
- Keep the default 1/4/8 topology subject to active assignments, provider capacity and explicit opt-outs.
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
- Do not leave adaptive DEBUG gateway fixtures on an unbounded read or check
  loop, and do not require a live checkout verification for those offline
  cases.
- Do not treat `coding_agent`, `lane:coding`, `gateway:multi_task`, or Main identities such as `main` as a live Coding registry ID.
- Do not reissue a settled stall review solely because recovery is still open.
- Do not start a stall review only after the next Coder action has already run.
- Do not require one verification receipt to bind every file changed by independent coding assignments.
- Do not construct a coding `WorkspaceContext` for an in-place checkout
  without `allow_in_place_write=True`.
- Do not start an AUTO workflow with `requested_effect="read"`.

## Broadcast fixtures lost the Coding owner and assignment version

Simple known-edit and consultation fixtures failed after assigned-owner
resolution became strict. `consult_peer` built a `WorkspaceContext` for `.`
without in-place write permission. Disabled consultation started AUTO with a
read effect, which `CodingWorkflowDecision` rejects. Four independent
assignments raced `assignment_for()` and raised `Task changed before the
selected update`.

The fixtures now use a real Coding actor, an in-place workspace, and a DEBUG
read workflow. `assignment_for()` retries a version conflict and reuses an
assignment another writer already stored.

User-owned verification:

```bash
python -m pytest -q tests/gateway/test_multidimensional_broadcast.py
```

## Independent assignment receipts did not cover the merged change set

Four independent coding slots each wrote and checked one file. Parent
completion then failed with `No current qualifying acceptance receipt`
because assessment required a single receipt to bind every merged changed
file. Each child receipt bound only its own file.

The permanent fix treats current qualifying receipts as jointly covering the
task-owned change set when their bound sources together include every
changed path. A partial subset still cannot complete the parent.

Do not require one verification receipt to bind every file changed by
independent coding assignments.

User-owned verification:

```bash
python -m pytest -q tests/gateway/test_multidimensional_broadcast.py::test_four_independent_assignments_use_coding_slots tests/coding/test_verification_intelligence.py::test_independent_receipts_cover_combined_changes_together
```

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

## Broadcast comparison collection failed outside `tests/gateway`

Collecting `tests/evals/test_broadcast_comparison.py` raised
`ModuleNotFoundError: No module named 'test_debug_plan_mode_contract'`.
The comparison module imported gateway fixtures as top-level modules, which
works only when pytest has already prepended `tests/gateway`. Collecting
`tests/evals` alone, or collecting evals before gateway, never put that
directory on `sys.path`.

The comparison module now inserts `tests/gateway` before those imports.
Do not import gateway fixture modules from another test directory without
making that directory resolvable during collection.

## Broadcast comparison fixtures wrote literal `\n`

`test_measured_gateway` wrote `PREFIX = '/v1'\\n'` and a `check.py` whose
source contained the two-character sequence backslash-n. Non-blocked cases
could not import `PREFIX` or satisfy the isolated check, so known, unknown,
and route comparisons failed while the blocked case still passed.

The fixture now writes real newlines. Do not encode Python source files with
literal `\n` sequences.

User-owned verification:

```bash
python -m pytest -q tests/evals/test_broadcast_comparison.py
```

User-owned verification:

```bash
python -m pytest -q tests/evals/test_broadcast_comparison.py --collect-only
python -m pytest -q tests/evals/test_broadcast_comparison.py tests/gateway/test_multidimensional_broadcast.py -k 'measured_gateway or shared_reads'
```

## Approval received while a sibling is active

The first pool implementation carried exact approval responses in a mission
queue and looked at them after the entire set of Coding futures settled.
The approved assignment could therefore wait behind a held sibling provider
request even with its own scope and slot available. The slot-selection loop
also reused the coding backend variable for a per-slot override, which could
replace the backend before a split started.

The coordinator now checks responses against the pending child's inbox
identity on each scheduler wake. The existing supervisor grant and lease
checks run before the child resumes. The per-slot override stays separate
from the coding backend. A paused predecessor releases capacity and keeps
success dependencies pending. A previously verified sibling retains its
authoritative result on resume.

Do not reintroduce a whole-pool settlement barrier before consuming an exact
approval response or use the slot override as the coding backend.

```bash
python -m pytest -q tests/gateway/test_multidimensional_broadcast.py -k 'pool_approval or explicit_predecessor or four_independent'
python -m pytest -q tests/test_native_model_admission.py
```

The live-approval fixture holds one sibling model open and requires the
approved child to reach its next model decision before releasing that
sibling. The exit-and-resume fixture checks that a completed sibling runs
once.

## Committed events awaiting callback delivery

A callback subscriber previously woke only when a new event matched that
subscriber. Events committed before subscription or without a delivered
notification could wait for unrelated traffic. The stored acknowledgment
was written but was never loaded on subscription.

Subscription now checks the committed tail after registering for live
notifications. It loads the acknowledgment for the same identity, scope,
filters and grants. Recovery checks the durable tail even for already
committed rows. A callback return advances the in-process delivery position.
The consumer explicitly acknowledges when it has durably processed a row.

Do not require a fresh event to replay committed results or treat callback
invocation as acknowledgment.

```bash
python -m pytest -q tests/multi_agent/test_broadcast.py
```

## Verification

User-owned:

```bash
python -m pytest -q tests/multi_agent/test_broadcast.py tests/multi_agent/test_consultation.py tests/gateway/test_multidimensional_broadcast.py tests/gateway/test_coding_performance_regressions.py tests/evals/test_broadcast_comparison.py tests/coding/test_read_share.py
python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k main_coding_review
python -m pytest -q tests/test_multi_agent_core.py tests/coding/test_adaptive_progress.py tests/coding/test_file_evidence.py tests/gateway/test_debug_plan_mode_contract.py tests/gateway/test_coding_loop_replay.py tests/gateway/test_multi_task_orchestration.py tests/gateway/test_lane_coordinator.py tests/persistence/test_workspace_migration.py tests/runtime/test_desktop_settings_and_stream.py
```

These commands were not run by the implementing agent.
