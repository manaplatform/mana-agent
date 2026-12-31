# Unified adaptive coding

## Realtime inspection that never reaches an edit

NetPeek attempts repeatedly inspected the repository without choosing an edit
or a focused diagnostic. Requiring inspection metadata added repeated
corrections. In task `000016`, the model omitted the missing-fact field on a
batch read and a direct read. Three more calls were rejected for a missing
or invalid predecessor reference. These rejections did not establish
anything about scan behavior.

Realtime Internal recovery now offers the registered inspection schemas and
retains actual task evidence. Current source ranges, scoped artifacts, and
settled diagnostics and verification results supply working memory for the
model. It chooses the operation after seeing that memory. Repeated reads can
return their existing source and revision without gaining progress credit.
Older checkpoints keep accepted tool history. Retired annotations are
discarded when resuming an exact approved operation.

The scripted AUTO and DEBUG regression covers new ranges, repeated reads,
and continued execution without inspection annotation fields. Independent
siblings can settle despite a search-scope rejection. Completion still
requires current qualifying verification. After the repair writes `app.py`,
earlier source ranges become historical and no longer keep the original
line text. A generic passing build only records its own check. An
improvement in scan speed requires a measurement of that behavior.

The same recovery change left a few contract fixtures behind: ToolsManager
still names `changed_files` or file-change evidence, queue preview still
needs a checklist decision provider before resolving a bare docs filename,
the native coding prompt uses the shared model-action authority, and a
rejected mixed shell inspection still names `read_file` and
`verify_coding_change`.

**Do not reintroduce** mandatory inspection annotations or a fixed action
sequence. Keep source and check evidence current and preserve authorization,
dependencies, and final acceptance. After a write, do not require historical
source ranges to keep the original line text.

```sh
python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/coding/test_scoped_evidence_tools.py tests/coding/test_adaptive_progress.py tests/test_parallel_tool_scheduler.py -k 'realtime_recovery_keeps_working or recovery_inspections or recovery_restores_task_context or rejected_inspection_preserves_ordering or destructive_patch_resumes_the_exact_action or p1_e0_host_completion'
```

The prompt and legacy checklist cases exercise model-owned action selection.

```sh
python -m pytest -q tests/test_prompting_builder.py tests/test_prompts_contract.py tests/test_tools_manager.py tests/test_agent_work_queue.py tests/test_coding_engine_modes.py tests/gateway/test_debug_plan_mode_contract.py -k 'prompt or preview_plan or bare_docs_filename or internal_engine_model_tool_calling_loop or recovers_from_shell_inspection or realtime_recovery_keeps_working'
```

For a live comparison, start each NetPeek run from the same clean fixture
revision and use the same provider, model, task prompt, approvals and input.
Compare elapsed time and model calls to `first_focused_diagnostic` or
`first_source_edit`, and retain the final qualifying acceptance receipt.
The NetPeek check must exercise `scan` with its existing arguments and
compare the reported slow case using equivalent controlled inputs. Capture
the elapsed scan time and the argument assertions together. The scripted
gateway cases check the orchestration and do not measure live scan latency.

## Offline replay of implementation readiness and recovery

In the starting checkout, `AdaptiveProgress.advance()` cleared a stall on
any meaningful observation. A new range could keep a write assignment in
inspection, even with enough current source to select a change. Compound
investigation could earn information credit from its nested reads, while
readiness only recognized direct read tools. The default shadow utility
ranking recorded the signal without exposing readiness to the Coder. Main's
extended inspection trigger could observe part of this symptom independently
of the generic progress reset.

The repair keeps progress by receipt and by Coder decision. Twelve distinct
lines read in six parallel groups still add information. Without an
engineering outcome, the groups can also establish a continuing stall. A
scope or source change invalidates its affected exact ranges. A true
dependency discovery or diagnostic can still guide the model's next action.
There is one recovery episode for a continuing stall and one initial Main
escalation. Follow-up feedback uses the context and outcomes already observed.

A later reuse path wrote `progress_notice` for retained source before the
engineering recovery notice was attached. The recovery replay waits for
`settled decisions since the last engineering outcome`, so a reused read
could hide that notice. Recovery now attaches the engineering notice first
and uses the retained-source notice only when no engineering notice was
issued. Do not replace an engineering recovery notice with a reuse hint.

The replay uses the normal Internal gateway, separate offline Main and Coder
fixtures, exact approvals for the fixture checks, and real Python behavior
checks in temporary workspaces. The Coder fixture chooses an edit after it
receives the relevant readiness or recovery observation. Its bounded read
sequence gives the baseline a chance to finish the same assignment. It
tests the feedback path. It cannot predict how a provider model will react.
The fixture also exercises a write before a later dependency read, a failed
acceptance check followed by another edit, and twelve read-only inspections.

Use the same fixture against the baseline and proposed checkout. Run these
commands from the repository with the test environment active.

```sh
baseline_dir=$(mktemp -d)/baseline
git worktree add --detach "$baseline_dir" 315695bdd6a7c1949078d6168c0673e9193d3b45
cp tests/gateway/test_coding_loop_replay.py "$baseline_dir/tests/gateway/"
(cd "$baseline_dir" && MANA_CODING_REPLAY_BASELINE=1 python -m pytest -q -s tests/gateway/test_coding_loop_replay.py)
python -m pytest -q -s tests/gateway/test_coding_loop_replay.py
```

Save the `CODING_LOOP_REPLAY` JSON rows from each run. Count Coder requests
at edit selection and Main reviews separately. Confirm the resulting source
and the supervisor's acceptance receipt before comparing completion times.
The JSON also reports useful operation and diagnostic timing, tool and
provider fixture timing, repeated observations, range reuse, recovery, and
estimated fixture tokens. New timing fields show `null` where the baseline
had no corresponding instrumentation. Token estimates count fixture text
and tool calls and carry no provider billing claim.

The runtime checks cover current exact source from direct, batch, nested, and
retained reads, rejection of previews and stale ranges, source projection
through a native provider adapter in every utility mode, current check
receipts, and exact resumption after approval.

```sh
python -m pytest -q tests/coding/test_adaptive_progress.py tests/coding/test_scoped_evidence_tools.py tests/test_internal_coding_engine_workflow.py tests/gateway/test_debug_plan_mode_contract.py tests/test_parallel_tool_scheduler.py tests/test_prompts_contract.py tests/coding/test_tool_runner_execution.py tests/coding/test_verification_diagnostics.py
```

The reviewed reference was `9b3a5550`. The paired baseline is `315695bd`
so Main review and read-only search reconciliation are represented on both
sides. Keep provider behavior and live latency marked unverified until a
representative matched run has an approved provider, model, and spending cap.

## Revision-based file evidence

At the file-evidence baseline, one read could maintain evidence before and
after dispatch. Matching records rewrote their timestamps and index entries.
A file marked as agent-modified could skip freshness validation, and a
directory wrapper could submit redundant investigation work.

The regression fixtures exercise one snapshot per source operation where the
tool supplies it, read-only reuse of a matching record, one publication per
changed path, and refresh after a later external edit. They also check
concurrent record and index updates, artifact reuse without Evidence Board
references, and omission of summaries whose source is stale or out of scope.
The scripted AUTO and DEBUG cases cover direct edits and model-selected
investigation before any search. They also cover a search and read after an
edit in direct and hosted tool modes. Progress fixtures cover fresh source
after edit context exists, partial batch-search results, repeated evidence,
and one recovery notice per continuous stall. Compact adaptive reads keep
the gathered `file_evidence` summary, and a coding resume still offers
`investigate_repository` with the rest of the authorized inventory.

Run from the checkout root.

```sh
python -m pytest -q tests/coding/test_file_evidence.py tests/coding/test_scoped_evidence_tools.py tests/coding/test_tool_runner_execution.py tests/coding/test_adaptive_progress.py
python -m pytest -q tests/test_adaptive_coding_runtime.py tests/test_internal_coding_engine_workflow.py tests/test_programmatic_tool_calling.py tests/gateway/test_debug_plan_mode_contract.py tests/test_observability.py
```

Compare operation counts on equivalent tasks at the base and candidate
revisions. A current record must have zero evidence extraction and record or
index writes, and a confirmed mutation must refresh once. The scripted
provider call count is separate from any live time-to-edit measurement.

## Interleaved source inspection and public progress

An admitted native `git_log` call failed before reaching Git. The registered
tool dispatched to an import of `repository.git_log`, which had no definition.
The native dispatcher now uses the shared read-only Git adapter for that tool,
including its existing `limit`, `oneline`, and workspace checks. The scripted
AUTO and DEBUG regression runs the real adapter against a checkout with a
commit, then pairs the Git observation with shell, search, read, edit, and check
receipts from one Coding assignment. A failed check sends the same assignment
back to source inspection before repair.

Repository tool events previously used a bare tool name or path for the
collapsed row. Gateway evidence progress could put a model decision's reason
into the public summary. Redaction removed recognized secrets from that text,
while leaving the rest of the unverified free-form reason intact. Native
ToolRunner lifecycle labels now use bounded redacted fields and the returned
counts, line ranges, and outcomes. The TUI and Desktop show those labels through
their existing activity views. Gateway summaries use counts from the operation
and Evidence Board. Full completion and approval evidence still follow their
existing contracts.

**Do not reintroduce** a required search-first sequence, an investigation child
for ordinary inspection, a separate Git implementation for native history, or
model decision reasons in observable evidence summaries. Evidence Board reuse
and invalidation support the assignment's observations. The model selects the
next tool and ToolRunner validates and executes it.

User verification from the checkout root. The scripted fixtures exercise model
tool selections and host receipts. Live provider behavior and packaged release
results require separate evidence.

```sh
venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py \
  tests/gateway/test_evidence_driven_orchestration.py tests/coding/test_tool_runner_execution.py \
  tests/coding/test_approval_binding_regressions.py tests/coding/test_investigation_engines.py \
  tests/coding/test_scoped_evidence_tools.py \
  tests/evidence/test_repository_evidence_board.py tests/test_activity_stream.py \
  tests/test_execution_trace.py tests/test_codex_coding_visibility.py tests/test_programmatic_tool_calling.py
npm --prefix apps/desktop run build
MANA_DESKTOP_PYTHON="$PWD/venv/bin/python" npm --prefix apps/desktop run test:e2e -- workspace.spec.ts
venv/bin/python -m pytest -q tests/test_package_version.py tests/test_publish_pypi_workflow.py
```

## Core CI fixtures for shell recovery and source reads

In [CI run 48659699797](https://github.com/manaplatform/mana-agent/actions/runs/48659699797),
all eight Core jobs failed the scripted shell recovery test after the recovery
message changed from `call ls` to `Use ls`. The test stopped before exercising
provider retry, the source read, and the isolated build check. It now checks
the `USE_REPOSITORY_TOOL` receipt, confirms no bundled operation ran, and
looks for the suggested tool names independently of the surrounding wording.

The Windows job also failed the evidence activity test. Its first line used
seven bytes with CRLF, while the fixture budget allowed six. The source reader
preserves the original bytes and rejects the read if no complete line fits.
The model-facing projection strips carriage returns with the other control
characters, while the observation retains the original byte count and source
stamp. The activity test asserts original bytes at the reader and LF in the
projected tool response for both line endings. It also checks truncation, cache
reuse, and public activity privacy. **Do not reintroduce** byte comparisons
against the sanitized projection. The shared gateway fixture also writes
explicit LF bytes for exact source-content comparisons.

On an earlier [macOS job](https://github.com/manaplatform/mana-agent/actions/runs/47665687903/job/146132997111),
the subprocess timeout test returned empty stdout. The test gave Python and
the output reader 100 ms before termination. That deadline could expire before
the child printed its marker. The test now allows three seconds for a child
that sleeps for ten seconds after printing. This still exercises the real
timeout and checks that captured output survives it.

**Do not reintroduce** verbatim prose checks for structured tool rejections,
platform-dependent fixture bytes in exact-byte assertions, or subsecond child
startup assumptions in partial output tests.

```sh
python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py::test_adaptive_coding_recovers_from_shell_inspection_and_checks_build tests/coding/test_tool_runner_execution.py::test_evidence_activity_uses_returned_ranges_and_omits_private_text tests/coding/test_tool_runner_execution.py::test_timeout_and_cancellation_keep_partial_output
```

## Activity novelty, correction identity, and transactional waits

In the realtime Internal AUTO and DEBUG path, distinct observation hashes
previously reset the no-progress counter even when they had no bearing on the
goal. Corrections used shared reason codes, so one rejected invocation could
consume the allowance for another. A source-inspection shell error also hid
other authorized command selections. Repeating model-facing budget messages
enlarged continuation history.

Progress now uses relevant source revisions, observed mutation results, and
normalized verification diagnostics. Activity that remains unrelated or
equivalent leads to one bounded strategy window. Selection corrections are
scoped to the action and its source state. Tool availability follows the
registered scope and budget. Budget guidance travels with the current tool
definition. Native checkpoints keep a versioned record of recovery counters
and witnesses, with defaults for prior checkpoints.

A transactional approval could previously return from the coding engine as
a generic failed workflow. Suspending inside the tool also revoked its lease
before publication of the pending receipt. The adaptive gateway now settles
the pending operation and saves the correlated provider history first. The
durable inbox resumes the exact approved call under a new authorized lease.
Patch execution checks the file hashes from the original stored preview.
Denial and expiry are correlated negative results. Uncertain side effects
still require Supervisor reconciliation.

The adaptive write gate previously rejected dispatch after steering arrived
without delivering compatible guidance to the running model. The native
checkpoint now saves admitted guidance and discards any selection based on the
earlier request. Steering that requires approval triggers a scope review.

**Do not reintroduce** progress credit for observation novelty alone, shared
correction allowances by error category, or a resumed mutation using a fresh
preview in place of the one reviewed by the user.

Run the adaptive progress, coding workflow, gateway mode, and continuation
tests listed in the [adaptive runtime guide](../adaptive-coding-runtime.md#part-1-verification-and-follow-on-compatibility).

## Structural discovery and protected evaluation admission

At `0a42a2d1`, `find_symbols` returned Python methods as unqualified functions
with an empty parent list. A relevant discovery could leave the native
no-progress counter unchanged because the tool did not attach versioned source
evidence. The issue was reproducible with a scoped search for `correction_key`.
The Python visitor now carries lexical parents, and structural observations
include source hashes and ranges. Progress credits a fresh source-backed
discovery related to the current task. The same file revision seen through a
second backend or retrieved from retention supplies no additional credit.

Separate GitHub evaluation runs for `0a42a2d1` and `90507e47` failed before jobs
were created. Four step conditions referenced the unavailable `secrets`
context. A credential-presence step now passes only a Boolean to those
conditions. Scheduled or explicitly required live runs still fail when the
credential is missing. Optional live runs report the skip, and deterministic
contracts run before either path. The original regular CI run had three
separate fixture failures corrected in `90507e47`.

**Do not reintroduce** structural progress credit for unrelated scans or
unversioned references, or put secret expressions directly in a workflow
`if` condition. Preserve exact approvals and provider continuation when
projecting repository observations.

```sh
actionlint .github/workflows/eval-regression.yml
python -m pytest -q tests/coding/test_repository_intelligence.py tests/coding/test_adaptive_progress.py tests/evals
python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k scoped_structural
```

### Scheduled live evaluation credential

The deterministic contracts passed in
[scheduled run 48618166385](https://github.com/manaplatform/mana-agent/actions/runs/48618166385).
`Require configured provider` failed because the runner had no
`OPENAI_API_KEY`. This step deliberately blocks required live evaluations
until the provider credential is available. A maintainer can configure a
dedicated evaluation key as a [repository Actions secret](https://github.com/manaplatform/mana-agent/settings/secrets/actions)
or grant this repository access to the corresponding organization secret.
After configuring it, dispatch the live gate from `main` and inspect the run
for both the live suite and the baseline comparison.

```sh
gh workflow run eval-regression.yml --repo manaplatform/mana-agent --ref main -f require_live_provider=true -f full_suite=true
```

**Do not reintroduce** a successful scheduled live result when the provider
credential is absent. The deterministic suite and live suite produce separate
evidence.

## Brace globs returned false empty search results

On 2026-11-26, an Internal AUTO task repairing an Aria typecheck searched for
`StorageAreaUsage` using `**/*.{ts,tsx}`. The search returned no matches even
though `packages/shared/src/settings.ts` contained the declaration. Later
searches also returned no matches and the no-progress guard stopped the task.
The checkout still had a failing typecheck. The log does not establish that
the glob issue caused every empty result.

The repository matcher passed brace syntax to Python's `fnmatch`, which treats
the braces literally. The matcher expands bounded comma-separated alternatives
before matching, including for batched searches and file listings. Malformed
brace patterns return a discovery error. Existing path scope and file filters
continue to apply. The older matcher also failed to distinguish certain
invalid filters from empty results and had no command receipt for operators
to inspect. Those gaps made repeated empty observations harder to diagnose.

Structured text search and file listing now use ripgrep through the existing
command runtime, with bounded glob normalization and repository-relative
arguments. An unavailable ripgrep can select Git grep for compatible explicit
file searches, including untracked files, or the portable implementation.
An invalid pattern, permission error, timeout, or execution failure is
reported to Coding as an explicit outcome. The portable matcher remains in
use for machines without native utilities. Evidence fingerprints omit
transient timing and backend metadata. Coding rejects an equivalent search
before launch until the observed source state changes. It may proceed directly
from a failed typecheck through a focused search to a patch in the same
assignment.

When replanning still produces no progress, the coding loop gives the model one
remaining turn to submit a typed outcome describing its blocker and completed
work. Further tool actions stop the attempt. Existing completion checks apply.

**Do not reintroduce** literal interpretation of brace alternatives as an
empty search result, silent fallback after a search error, or search command
replays for equivalent selections on the same source state. Keep the selected
scope and all command and evidence authority checks in force.

Run the commands below on Windows, macOS, and Linux with ripgrep and Git
available. The tests also force executable absence to exercise portable
search, verify error outcomes, and cover a failed typecheck followed by a
targeted search and patch. The agent did not run these tests.

```sh
python -m pytest -q tests/test_repository_tools.py tests/test_intent_driven_discovery.py tests/coding/test_tool_runner_execution.py
python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k adaptive_coding_edits_and_repairs_on_one_assignment
python -m pytest -q tests/coding/test_approval_binding_regressions.py -k direct_command_argv
python -m pytest -q tests/test_internal_coding_engine_workflow.py -k adaptive_coding_reports_blocker_after_repeated_reads
```

## Search timing counted as new DEBUG evidence

The November 26 gateway suite reported five failures after the native search
refactor. Four scope checks received the expected search results and file
listings, but still expected calls to the old Python walker. The repeated
results case ran different queries that returned the same line. DEBUG kept
offering inspection because its evidence fingerprint included each search's
duration along with its findings.

The shared observation fingerprint now compares the returned paths, matching
lines, and context independently of execution metadata. The gateway
regression gives identical findings different durations and checks that
inspection stops before the final decision. The scope regressions check the
actual command targets and depth with ripgrep, and the selected targets and
depth with the forced portable fallback.

**Do not reintroduce** elapsed time, backend identity, or command receipts
into the identity of a search finding. Keep evidence progress tied to the
repository content observed.

The agent did not run the suite. Verify with:

```sh
python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k 'debug_can_find_an_error_with_no_reported_location or investigation_list_files_keeps_root_shallow or repeated_repository_results_stop_inspection'
```

## AskAgent search scope tracing

After the November 26 search refactor, AskAgent returned exactly the selected
sources in the command-approval search regression. The test still expected
`Path.open` to record the reads, but ripgrep opened the files in a child
process. The regression now checks the checkout and exact file argument for
each ripgrep invocation. A forced portable run checks the files opened by
Python. Both runs reject compatibility-index lookups and check the returned
source paths.

**Do not reintroduce** a Python file-open assertion for native search. Check
the native command's scope and the paths returned to the caller.

The agent did not run the test. Verify with:

```sh
python -m pytest -q tests/test_ask_agent.py -k chat_sudo_request_searches_only_selected_files
```

## Symptom and cause

An ordinary Internal AUTO or DEBUG request could identify the failing file and
still enter the gateway's draft and scoped patch-proposal workflow. The proposal
ran read-only, so new reads or a failed check could push the task back into
evidence collection or plan revision before Coding could make the next edit.
Both the focused inspection service and the compound evidence tool capped reads
at 120 lines. Model projections could further clip source content. Read
duplicates also carried different execution metadata, which could conceal
repeated work from no-progress detection.

## Corrected contract

- The gateway binds a single realtime native Coding assignment to the validated
  AUTO or DEBUG decision. ToolRunner checks the lane capabilities, checkout,
  current lease, and action policy. The model chooses its first tool and may
  move between activities throughout the attempt.
- PLAN retains the existing scoped draft, approval digest, read-only proposal,
  and checked application. Saved staged workflows keep their plan and receipts.
- Native reads and batch reads share a budget-capped source reader. The result
  reports full and partial coverage, the total line count, the content hash,
  and whether the output stopped early. Evidence publication is opportunistic.
  Repeated reads return an observation reference without echoing the content.
- Realtime write verification runs in the assigned checkout. A failed check
  returns to Coding. Completion validates observed passing checks against the
  current source versions associated with tool receipts and observed drift.
- Recovery reconciles tool operation identities with supervisor action receipts
  before continuing. A revoked lease or an uncertain operation stops execution.
  Previously completed writes retain their original receipt hashes.

**Do not reintroduce** a required repository investigation, read quota, plan
draft, or patch-proposal handoff on the realtime Internal AUTO or DEBUG path.
Preserve ToolRunner authorization and verified completion at their existing
boundaries.

## Missing tool call in a native coding response

In realtime Internal AUTO or DEBUG, a model could reply in prose after a tool
result or on its first turn. The prompt told the model how to submit a final
result, but the loop immediately raised "The coding model must select an action
or call submit_coding_result" when the reply contained no tool call. Prior tests
exercised rejected terminal results and provider timeouts. Their fixtures
always returned a tool call for successful inference in an adaptive turn.

The [Internal Coding loop](../../src/mana_agent/coding/internal_engine.py)
now states the per-turn requirement and offers one same-format correction on
the existing assignment. The correction consumes a model turn and uses the same
offered tools. It retains previous tool results and includes the provider's
assistant message when needed to keep its continuation fingerprint valid.
Coding Activity records the missing call in a fixed diagnostic. A second omission
or an exhausted turn budget yields an explicit error. Completion still requires
the typed `submit_coding_result` call and its applicable evidence checks.

**Do not reintroduce** prose as implicit completion or select a replacement
action in the host. Keep corrections bounded by the existing model turn budget.

User verification covers correction with and without a provider continuation,
repeated prose, the turn budget, and preservation of the earlier read. The agent
did not run this check.

```sh
venv/bin/python -m pytest -q tests/test_internal_coding_engine_workflow.py -k adaptive_coding_corrects_a_missing_tool_call
```

## Disconnected runtime wiring in a completion report

At 00:21 Tehran time on November 21, Internal AUTO task
`task_20261121_000006` edited `src/cli/cli_scan.c` and recorded two passing
checkout checks. Its completion report was rejected after a correction because
the runtime wiring edges formed a disconnected path. The retained logs do not
identify the first rejection or the actual mismatched edge pairs.

The validator required consecutive edges to have matching identifiers. The
tool schema omitted that ordering rule and the correction only gave a generic
connectivity error. The terminal traceback also included an excerpt of the
rejected model payload. Existing rejection coverage exercised unsupported
completion on a read-only task.

The [wiring contract](../../src/mana_agent/repository_evidence/models.py)
now describes the order in the schema and reports all disconnected pairs by
their one-based edge numbers. [Internal Coding](../../src/mana_agent/coding/internal_engine.py)
gives an example in its instructions and sends the same field-specific error
to Coding Activity and the existing single correction. Rejected schema inputs
stay out of diagnostics. A corrected path still needs the current passing
checkout receipt and the existing runtime integration check.

**Do not reintroduce** raw rejected inputs in correction messages or accept a
completion report with disconnected wiring. Keep the model responsible for
supplying source-backed links and keep correction within its allotted turns.

The regression exercises a corrected chain and a second disconnected report
after a passing check. Both cases keep the original edit and check receipts.
The agent did not run the tests or replay the blocked task.

```sh
venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k 'corrects_runtime_wiring or rejects_unsupported_completion'
```

## Evidence exhausted the edit budget

On November 20 at 12:00:55 Tehran time, realtime Internal AUTO task
`task_20261120_000021` exhausted its 50 tool calls before its first edit. The
write-enabled assignment ran 49 file reads, searches, and listings plus one
Git status check. The checkpoint recorded zero changed files. Four more
model responses exceeded the remaining budget.

The [native loop](../../src/mana_agent/coding/internal_engine.py) counted a novel
observation as progress even when the model had made no progress toward an edit.
The allowance appeared only after a group was rejected. The earlier staged
patch-handoff reserve did not apply to realtime write assignments.

The initial fix reserved capacity for edits and focused checks and retained
observations after a rejected selection. The [Part 1 follow-up](#activity-novelty-correction-identity-and-transactional-waits)
made the evidence explanation optional. Realtime AUTO and DEBUG now use the
[usage accounting policy](#usage-estimates-stopped-investigation-before-the-first-edit).

**Do not reintroduce** a mandatory discovery phase or a tool count that hides
authorized actions. Preserve the model's ability to select a scoped read after
an edit or check.

User-owned verification covers a reduced-budget replay, bounded rejection,
interleaving reads and repairs, and resuming with source evidence. The agent
did not run the checks or replay the live task.

```sh
venv/bin/python -m pytest -q tests/test_internal_coding_engine_workflow.py tests/gateway/test_debug_plan_mode_contract.py -k adaptive_coding
venv/bin/python -m pytest -q tests/test_internal_coding_engine_workflow.py tests/coding/test_scoped_evidence_tools.py tests/gateway/test_debug_plan_mode_contract.py
```

## Accounting renewal after partial edits

On November 20 at 12:29 Tehran time, realtime Internal AUTO assignment
`task_20261120_000023` exhausted its 50-call allowance after two successful
edits. It spent 46 calls on inspection, including 21 shell commands. An edit
group could not fit with verification. A unified diff sent to the Codex batch
patch tool consumed another call. Verification received an absolute working
directory and a shell script that mixed edits and checks. No check ran.

The adaptive loop had no route to the accounting renewal policy. It also
charged before checking patch syntax or the verification command contract.
Direct shell inspection bypassed the source tools and their evidence needs.

The initial fix offered a model-selected accounting renewal and retained grants
with the assignment. The [usage accounting policy](#usage-estimates-stopped-investigation-before-the-first-edit)
supersedes that renewal for supervised realtime Internal Coding. Patch syntax,
shell source inspection, and invalid verification inputs are checked before
dispatch. Direct setup commands and the final check can share one isolated
snapshot. A failed setup leaves the final command unrun.

**Do not reintroduce** attempt-local renewal allowances, charges for rejected
tool selections, or mixed edit and verification scripts in the isolated
checker. Keep approved mutations and check receipts on the same assignment.

## Allowance corrections hid an available renewal

On December 24, realtime DEBUG child `task_20261224_000012` used 48 of 50
tool calls while investigating a NetPeek report. A passing baseline had
already earned renewal credit. The last two calls were reserved for an edit
and its check. The provider returned nine `tool_not_offered` responses after
that boundary. The saved progress was exhausted, with credit still set and
zero applied grants. Two follow-ups resumed the assignment and returned a
blocked report. A later TUI quit cancelled the task.

The [native loop](../../src/mana_agent/coding/internal_engine.py) advertised
renewal in the result tool description but gave only a generic correction for
an unavailable selection. Repeated selection rejections then triggered a
result-only state that removed the renewal tool. The checkpoint restored the
same state on retry. The incident contains no accounting rejection.

The interim fix gave explicit renewal guidance, kept renewal available during
a stall with unused progress credit, and reconciled a persisted grant on retry.
A later attempt reached the same threshold without credit, leading to the
[usage accounting change](#usage-estimates-stopped-investigation-before-the-first-edit).

## Usage estimates stopped investigation before the first edit

On December 24, the NetPeek DEBUG attempt `task_20261224_000022` recorded 48
tool calls and 46 model requests. At the two-call edit and verification reserve,
further inspection disappeared from the offered tool schemas. Renewal required
a new observed change or check, and the workflow had no edit or accepted check.
The provider returned unavailable-tool errors, recovery exhausted its attempts,
and the assignment reported a blocker. The journal records a progress-based
renewal rejection. It contains no spending or provider quota denial.

The realtime facade, model loop, session, and gateway each enforced local usage
counts. Clearing one counter would have left another dispatch boundary in
place. Realtime Internal AUTO and DEBUG now record model requests and admitted
tool calls in the existing workflow state. Configured estimates generate
Activity milestones. They do not change the offered tools, reserve a result
turn, or require a renewal decision. The provider and lane still enforce
capacity, authorized token and spending limits, and the Supervisor's lifecycle
conditions. A model result supplies a typed work blocker. Admission failures
come from the host.

An authorized retry reassesses legacy recovery when the checkpoint had reached
the old allowance. Existing observations and operation receipts still bind to
the original assignment. The new checkpoint records its usage policy so later
retries preserve real no-progress state. No configuration migration is
required. PLAN, Batch, external Codex, and general autonomous execution retain
their configured policies.

**Do not reintroduce** estimate-based tool selection or dispatch, an edit or
verification prerequisite for exceeding a usage estimate, or replay of a
settled write to move a usage counter. Completion still requires current
verification evidence.

The regression covers continued work through both estimates, resume before and
after an edit, malformed and unauthorized selections, real host admission
denials, and repeated builds without progress. Tests and live NetPeek replay
remain pending.

```sh
venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k 'realtime_coding or adaptive_checkout_build_continues or deadline_stops_checkpointing or p1_e0_host_completion'
```

## Retained receipts after a later write

On December 18, Ubuntu CI failed
`test_adaptive_coding_renews_through_accounting_on_the_same_assignment[True]`.
The assignment wrote `app.py`, ran a failing checkout check, renewed two tool
calls through accounting, then patched `caller.py`. The next turn offered only
`submit_coding_result`, so the scripted model could not call
`verify_coding_change`.

P1-E0 stopped clearing every verification receipt on write and now retains
receipts whose bound scope misses the new path. The first check was bound to
the earlier `app.py` mutation, so the failed receipt survived the `caller.py`
repair. The write budget then treated that retained failure as a current
check, raised the reserve to two calls, and with one call left entered
result-only mode. Before receipt retention, the write cleared the failed
check and the remaining call could still verify.

The initial fix reserved the remaining call for a focused check after a later
write. Supervised realtime Coding now keeps focused checks available through
its usage milestones. Retained receipts stay available as diagnostic history.

**Do not reintroduce** a verification reserve that treats a retained
pre-write receipt as proof that the latest write has already been checked.

```sh
venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k 'realtime_coding_continues_past_usage_estimates or p1_e0_host_completion'
```

The agent did not run these checks or replay the live assignment.

```sh
venv/bin/python -m pytest -q tests/test_internal_coding_engine_workflow.py tests/gateway/test_debug_plan_mode_contract.py -k adaptive_coding
venv/bin/python -m pytest -q tests/execution/test_autonomous_accounting_renewal.py tests/coding/test_coding_budget_renewal.py tests/test_repository_tools.py
```

## Distinct tool errors shared one correction

On November 20 at 12:48 Tehran time, Internal AUTO assignment
`task_20261120_000027` selected a scoped search and shell inspection in one
group. The shell inspection caused the whole group to be rejected. The next
search failed scope validation, and the assignment stopped after seven tool
calls with zero changed files.

The native loop used one correction flag for every kind of rejected selection.
It also returned the same diagnostic for every call in a rejected group and
replaced search validation details with a generic scope message.

Distinct validation errors now get separate, bounded corrections. The group
result identifies the rejected call so the model can resubmit any still-needed
sibling calls. Search errors describe the scope problem. A model that lacks a
search location can select a top-level listing and use an observed directory.

**Do not reintroduce** a shared one-shot correction flag across distinct
validation errors, automatically choose a repository-wide search, or execute
part of a rejected group.

The regression covers a shell rejection followed by a missing or malformed
search scope, a model-selected listing, and a repaired edit with a passing
check. The repeated oversized-group test originally passed the same directory
as the repository and worktree, so `WorkspaceContext` rejected it before the
budget guard ran. The fixture now uses separate temporary directories. With
two optional calls and capacity for one, it checks that every call receives a
budget rejection and the repeated group dispatches nothing. The model then
uses the remaining opportunity to report the blocker. **Do not reintroduce**
in-place workspace setup for this test.

The agent did not run these tests or retry the live assignment.

```sh
venv/bin/python -m pytest -q tests/test_internal_coding_engine_workflow.py tests/gateway/test_debug_plan_mode_contract.py -k 'corrects_shell_and_search_scope_separately or rejects_repeated_oversized_groups'
```

## Shell inspection repeated during correction

At 17:28 Tehran time on November 20, Internal DEBUG assignment
`task_20261120_000046` stopped with `USE_REPOSITORY_TOOL` after two successive
shell selections. Coding Activity recorded seven completed repository tool
calls and the saved assignment had zero changed files. The saved history
shows a rejected compound shell command starting with `ls` and including a
CMake invocation. Earlier in the same attempt, the provider rejected extra
`ls` arguments, and the correction presented a shell example.

The shell inspection guard correctly rejected the group, but the correction
offered the same generic shell tools and described only the inspection half
of the rejected work. The provider argument error added shell syntax guidance
regardless of which tool failed. Earlier tests corrected distinct reason
codes without checking which tools the model received during correction.

The [adaptive validator](../../src/mana_agent/coding/adaptive.py) describes
scoped repository arguments and directs builds to a separate direct
verification call. The original fix hid shell tools during correction. The
[Part 1 follow-up](#activity-novelty-correction-identity-and-transactional-waits)
identifies the rejected invocation and retains other authorized shell
selections within the existing scope and correction limits.

**Do not reintroduce** shell syntax advice for an unrelated provider schema
error. Keep the replacement action model-selected and reject the entire
invalid group.

The fixtures cover a malformed `ls` response, a later mixed inspection and
build request, a passing direct check, and a scoped rejection after resume.

```sh
venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/test_internal_coding_engine_workflow.py -k 'recovers_from_shell_inspection or keeps_shell_available_after_legacy_saved_inspection or corrects_shell_and_search_scope or keeps_valid_actions_after_evidence_rejection or rejects_repeated_oversized_groups'
```

## Windows CI paths, source bytes, and Batch wait

The Windows Python 3.12 CI run reported eight failures.

- The ToolRunner snapshot serialized repository-relative paths using the host
  separator. After a write to a nested file, AUTO rejected its own mutation
  receipt at the checkpoint path validator. Top-level files avoided the
  problem because their paths contain no separator. Snapshots now emit
  slash-separated paths. The gateway converts native separators in older local
  receipts before reconciling edits and moves. The checkout, path, and
  file-digest checks still apply.
  [ToolRunner snapshot](../../src/mana_agent/multi_agent/agents/tool_runner_agent.py)
  [Gateway reconciliation](../../src/mana_agent/gateway/mode_workflow.py)
- Python text-mode writes produced CRLF fixture bytes on Windows. Direct source
  excerpts preserved those line endings, and source stamps hashed the bytes on
  disk. The tests now write explicit bytes and cover both LF and CRLF for
  multiline citations and native read stamps.
- The Batch approval test listed durable task records while its approval worker
  was still checkpointing. The log showed a Windows `PermissionError` opening a
  task JSON file, consistent with a concurrent atomic replacement. The supervisor
  store now applies the existing bounded replacement retry schedule to task reads.
  Recovery still stops on persistent access errors or malformed task records.
  The Batch test waits for the approval worker to publish the wait before
  looking up and resuming the bound child step.
  [Supervisor store](../../src/mana_agent/execution_supervisor/store.py)

**Do not reintroduce** host-native separators into mutation receipts, infer a
source stamp from displayed text, or skip unreadable task records during recovery.
Keep Batch wake assertions synchronized with the completion of the approval
worker's transition.

User verification on Windows. The agent did not run these commands.

```powershell
python -m pytest -q tests/coding/test_investigation_engines.py tests/coding/test_tool_runner_execution.py tests/test_execution_modes.py tests/test_internal_coding_engine_workflow.py -k 'multiline_code_citation or rename_evidence or reads_only_selected_lines or whole_files'
python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/execution_supervisor/test_supervisor_core.py -k 'edits_and_repairs_on_one_assignment or corrects_shell_and_search_scope_separately or legacy_mutation_paths or character_truncated_line or batch_proposal_wakes or retries_read_denial or retries_transient_replace_denial'
python -m pytest -q
```

## Checkout builds and repeated renewal

On November 20, two Internal AUTO assignments stopped at the checkpoint after
running builds in the assigned checkout. In the second attempt, the worker
recorded both source edits and build artifacts. When a generated file grew,
the bounded content snapshot no longer retained several other files. The
worker treated gaps in diff capture as unknown file versions, so the gateway
could neither checkpoint the work nor evaluate another build or renewal.

ToolRunner compares content digests independently of the bytes held for
diffs. If a file genuinely cannot be observed, the checkpoint identifies the
uncertain path. Existing uncertain receipts still require review.
[ToolRunner](../../src/mana_agent/multi_agent/agents/tool_runner_agent.py)

For realtime Internal write assignments, `verify_coding_change` runs the
model-selected build or check and optional prerequisites in the assigned
checkout through the transactional shell gate. Git-ignored build output stays
available for incremental builds. The source receipt includes tracked paths
and non-ignored candidates. Checks bind to the observed source versions.
[Gateway workflow](../../src/mana_agent/gateway/mode_workflow.py)

The model can repair and rerun a failed build on the same assignment.
Crossing a usage estimate leaves that check available. The same failed build
against the same source and setup registers as repeated work even if
timestamps or other output vary. Coding Activity reports the condition before
the no-progress stop.

**Do not reintroduce** dependence on diff capture for mutation certainty,
estimate-based build admission, or treatment of identical failed builds as
progress because their output text changed.

The agent did not run these checks or replay either cancelled assignment.

```sh
python -m pytest -q tests/coding/test_tool_runner_execution.py -k 'digests_survive or unobserved_file_versions'
python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k 'adaptive_checkout_build or adaptive_coding_renews or model_wait_failure'
```

### Ignored build output at command checkpoints

At 00:11 Tehran time on November 21, the Internal AUTO coding assignment
`task_20261121_000004` passed its build and all four CTest tests. The shell then
created the requested branch and committed `sections.c` as `1612a2a`. Its
receipt contained an unknown edit for `os_signatures.c` with both digests
empty. The gateway blocked while saving the checkpoint. Git showed the
commit changed only `sections.c`, and the coding task was later cancelled.

The checkout verification path used Git's source list. The shell path walked
the whole checkout and spent most of its 100 MiB aggregate hashing allowance
on ignored build output. Applying that selection to the reviewed checkout
left roughly 2.4 MiB when it reached the unchanged 4.4 MiB source file. This
produced an unknown receipt even though the shell had exited successfully.
The earlier regression covered exhausted diff retention and genuinely
unavailable digests. It did not cover a Git shell command after a build.

ToolRunner now uses the same tracked and non-ignored source selection for
mutating Git checkout commands. Previously observed files remain candidates
for the post-command snapshot when the command changes Git's index or ignore
rules. Native snapshots stream digests under their cancellation and deadline
checks. The capture limit still bounds retained diff data. An unreadable file
or interrupted observation still yields uncertain evidence. The gateway
continues to require reconciliation of preexisting uncertain receipts.
[ToolRunner](../../src/mana_agent/multi_agent/agents/tool_runner_agent.py)

**Do not reintroduce** an aggregate byte allowance that makes a readable
file appear unobserved in a running native command. Keep ignored build
output out of implicit Git source snapshots and require evidence for uncertain
side effects.

User verification covers the Git command, digest retention, unreadable files,
interrupted observations, discovery, and the surrounding adaptive workflow.
The agent did not run these tests or replay the cancelled task.

```sh
venv/bin/python -m pytest -q tests/coding/test_tool_runner_execution.py tests/test_intent_driven_discovery.py -k 'git_command_hashes_source or digests_survive or unobserved_file_versions or cancelled_post_command_snapshot or plain_shell_operation'
venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k 'adaptive_checkout_build or adaptive_coding_edits_and_repairs'
```

### Checkout verification reused stale bytecode after a same-size repair

On 2026-12-29, `test_feedback_responsive_coding_replay[failing-test]`
sometimes repaired `app.py` from `value + 4` to `value + 2` and then kept
failing `check.py`. Both revisions have the same file size. CPython
timestamp bytecode keeps a `.pyc` when the source rewrite stays in the same
mtime second, so the second check imported the failed implementation. Later
identical checks were rejected as an unchanged failed source, and the
offline fixture exhausted its turn budget. Pytest summarized that blocked
reply as `Changed `app.py``.

Checkout verification now runs with `PYTHONDONTWRITEBYTECODE=1` and a
dedicated `PYTHONPYCACHEPREFIX`, so each check compiles the current source.
The failed-check receipt and unchanged-source rejection stay in place.

**Do not reintroduce** checkout verification that imports repository modules
through the checkout `__pycache__` after a same-size repair.

```sh
venv/bin/python -m pytest -q tests/coding/test_checkout_verification_bytecode.py "tests/gateway/test_coding_loop_replay.py::test_feedback_responsive_coding_replay[failing-test]"
```

### Failed checkout checks during successful repairs

After checkout verification became a supervised command, AUTO and DEBUG could
repair a failed check and later pass it, yet still stop at the supervisor's
completion gate. The runner recorded the earlier check as a failed action even
when its verification receipt contained a known exit and the source snapshot
showed no mutation. The build renewal fixture also intercepted activity at the
wrong module, so it failed before exercising the workflow.

The runner marks a failed checkout check as reconciled after it records a
normal exit for the command or its prerequisite and observes no changes across
complete source snapshots. The check still reports failure to the model and
the gateway still requires passing verification against the current files.
Interrupted commands, incomplete source observations, and failed checks that
change source still block completion. Historical action receipts retain their
recorded state. The fixture listens at the activity function used by Coding.

**Do not reintroduce** treating an observed negative check as an unresolved
side effect when its source is unchanged. Keep unresolved actions blocking
completion when their outcome or source effects are uncertain.

```sh
venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py
```

## Rejected commands and edits blocked durable completion

On December 2, 2026, Coding child `task_20261202_000009` returned a result,
but its parent `task_20261202_000008` waited after the supervisor reported
`supervisor_completion_gate`. The failed child manifest listed one unresolved
action and zero blocking children. The ToolRunner receipt showed that
`run_command` rejected a request containing both `argv` and a shell command
string before opening a transactional shell action. A November 29 incident
(`task_20261129_000007`) showed the same gate rejecting eight `edit_file` and
`multi_edit_file` attempts that failed their exact-edit preconditions without
writing. The December 2 child and its waiting parent were later cancelled
when the TUI quit.

ToolRunner used one failed action state for both adapter validation failures
and execution failures. The supervisor correctly required each consequential
action to be succeeded or reconciled before verifying the result. The previous
regression covered checkout checks that recorded an exit code, so it missed
requests that never reached a process launch or transactional write.

The command and exact-edit adapters now identify their own pre-execution
rejections. ToolRunner records these local actions as reconciled with
`execution_started=false` when it observes no mutation evidence. The tool
response retains its failure and diagnostics, and the child and parent still
need passing completion contracts. Interrupted operations, partial changes,
untyped failures and unresolved approvals retain their existing handling.
Existing action records lack the typed adapter evidence. They retain their
recorded state and require separate recovery. The change needs no migration.
[ToolRunner](../../src/mana_agent/multi_agent/agents/tool_runner_agent.py)
[Command dispatcher](../../src/mana_agent/coding/programmatic.py)
[Exact-edit adapters](../../src/mana_agent/tools/edit_file.py)

**Do not reintroduce** an unresolved action for a typed local rejection
before execution. Require evidence from the adapter before settling a failed
action. A failure message or absence of an observed mutation alone is
insufficient.

The agent did not run the tests or replay the affected task. The focused
regressions check the durable action state, child verification, parent
acknowledgement, and continued blocking when a failed write lacks pre-execution
proof.

```sh
python -m pytest -q tests/coding/test_tool_runner_execution.py -k 'pre_execution_rejection or execution_failure_without_preflight_proof'
python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k adaptive_coding_edits_and_repairs
```

### A failed direct search blocked durable completion

On December 28, 2026, Coding child `task_20261228_000028` reached completion
verification while its parent `task_20261228_000027` waited. The supervisor
listed zero blocking children and one unresolved `run_command`. The tool
receipt and linked transactional action both recorded `rg` exiting with code
2 after rejecting a malformed regex. ToolRunner observed no checkout
mutations. The search ran and returned a diagnostic, so the pre-execution
rejection and isolated checkout check handling did not apply.

The dispatcher now marks normal nonzero exits from validated direct search
utilities with a host-only receipt. ToolRunner reconciles the supervisory
action when the before and after checkout observations are complete and show
no mutations. The tool and transactional action still report their failure.
The supervisor continues to require the ordinary child, acknowledgment, and
completion checks. Interrupted commands, explicit executable paths and
observed writes retain their blocking behavior. Historical action records
retain their original evidence and state. This change needs no migration.
[Dispatcher](../../src/mana_agent/coding/programmatic.py)
[ToolRunner](../../src/mana_agent/multi_agent/agents/tool_runner_agent.py)

**Do not reintroduce** an unresolved action for this settled read-only
failure. A nonzero exit code from an arbitrary command is insufficient to
reconcile its effects.

The regression exercises transactional execution and the supervisor's child
and parent completion paths. The agent did not run it or replay the incident.

```sh
python -m pytest -q tests/coding/test_tool_runner_execution.py -k scoped_search_exit_reconciliation
```

## Provider rejected shell arguments

The provider returned a shell tool call that failed the closed argument schema
before any shell action ran. Internal Coding stopped after completing two source
reads. The rejected inputs were redacted. The registered schema omitted
`cwd`, which the execution handler already supported. The loop offered a
correction for an unavailable tool name and had no correction path for schema
rejection.

The shell schema now declares its repository-relative working directory.
The provider validator gives Coding a typed error for rejected arguments.
On the same assignment, Coding gives the model one opportunity to select
valid calls, using remaining model turns and retaining completed observations.
**Do not reintroduce** dispatch of an invalid group or sanitize rejected input
into an inferred command.

The agent did not run these checks.

```sh
python -m pytest -q tests/llm/test_engine.py -k 'native_shell_schema or unregistered_and_invalid_tool_calls'
python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k keeps_valid_actions_after_evidence_rejection
```

## Malformed Chat Completions tool arguments

On December 24, 2026, the Internal Coding attempt `task_20261224_000020`
stopped in the NetPeek workspace while using OpenRouter Chat Completions. The
session journal recorded two earlier argument schema rejections that Coding
could correct. The final response raised `JSONDecodeError` in the adapter,
and the user saw the decoder's line and column while the task waited with
verification pending.

The adapter decoded the function's argument string before the engine could
validate the registered tool schema. Invalid JSON escaped as a decoder
exception, and well-formed JSON with a non-object root failed when constructing
the tool call. The existing correction path covered typed schema rejections
after decoding had succeeded.

The Chat Completions adapter now reports either argument failure as
`tool_arguments_invalid` for both non-streamed and completed streamed replies.
The rejection includes available provider usage and a safe diagnostic. Adaptive
Coding uses its existing selection correction path with the same assignment,
prior observations, and remaining model allowance. The next model reply still
has to pass tool schema validation and action authorization before dispatch.
This change requires no stored state or configuration migration.

**Do not reintroduce** dispatch of any sibling call from a reply containing
malformed arguments, or replay rejected arguments in a correction request.

The regression cases are pending execution. They cover provider usage and
stream completion, and a corrected assignment that keeps its prior read,
rejects a sibling write, and completes the intended edit and focused check.

```sh
venv/bin/python -m pytest -q tests/llm/test_providers.py -k 'chat_rejects_invalid_tool_argument_json or chat_stream_reassembles_arguments'
venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k malformed_chat_json
```

## Workspace changes after a tool receipt

On November 25, 2026, a realtime Internal coding task in `mana-agent-test`
stopped at its checkpoint with `A changed file no longer matches its tool
receipt`. The saved shell receipts from task `task_20261125_000002` contain
6,634 mutations from the initial dependency setup before `.gitignore` was
created. After it was added, the later install commands completed and Git
excluded dependency directories from their source snapshots. The only saved
digest still differing from the checkout during investigation was
`frontend/node_modules/.package-lock.json`. The top-level frontend lockfile
was a separate, non-ignored source candidate.

Checkpointing treated an earlier command's artifact receipts as permanent
source inputs. It also converted a mismatch on a genuine source path into an
exception before the model could read the new version. The recovery and
verification gates used the same assumed post-tool hashes. Existing tests
covered repeated checks and provider interruption with stable files.

The gateway now reconciles command receipts with the checkout's current Git
ignore rules and keeps tracked and explicitly edited paths. It records the
current versions for verification and reports only edits still supported by
their receipts. Internal Coding keeps completed operations and continues on
the same assignment with refreshed observations and bounded model turns. If a
file changes during inference, the runtime drops the superseded selection
before dispatch. A checkpoint resume makes the same source comparison using
the saved operations. Older receipts remain intact. Verification requires a
pass on current inputs, and ambiguous operations still require reconciliation
under the supervisor's existing action rules.

**Do not reintroduce** a terminal error solely because a current workspace
file differs from a settled tool receipt. Preserve the receipt, refresh the
affected observations, and require current verification before completion.

The agent did not run the regression tests.

```sh
venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k 'filters_ignored_command_artifacts or reconciles_workspace_drift or resumes_after_a_model_wait_failure'
```

### Repeating a completed checkout check after source changes

The user ran the workspace-change regressions on November 25, 2026. The
artifact and checkpoint-resume cases passed. The same-attempt source-change
case failed when Coding selected the same `verify_coding_change` command
against the new file contents. The supervisor rejected the selection as a
matching consequential action before the second check could execute.

The supervisor already permits a fresh call for a completed local command.
Its effect-scope mapping omitted `verify_coding_change`, so the first check
had an `UNKNOWN` action scope even after a successful exit. The action model's
assignment validator also wrote a string into the enum field when updating
an unknown action, which produced the serializer warning in the same run.

The action model now infers checkout verification as a local repository
command, including when loading a legacy receipt with unknown scope. It
preserves enum values during assignment. A fresh selection receives its own
action receipt after a settled check, and current-source verification remains
required. The supervisor still fences a matching action with an unsettled
outcome. The existing gateway regression exercises two runs of the same
command on one assignment. The supervisor regressions cover completed,
legacy, and unsettled action records.

**Do not reintroduce** unknown effect scope for checkout verification or reuse
a prior pass when the current source hashes differ. Preserve duplicate-action
fencing until the previous command's outcome has been reconciled.

The agent did not run these checks.

```sh
venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k 'filters_ignored_command_artifacts or reconciles_workspace_drift or resumes_after_a_model_wait_failure'
venv/bin/python -m pytest -q tests/execution_supervisor/test_supervisor_core.py -k 'run_command_action_can_reexecute or existing_unknown_effect_scope or checkout_verification_repeat_fences or unknown_action_scope_fails_closed'
```

### Windows CI source hash after workspace drift

The Windows Python 3.12 CI run reached successful completion in
`test_adaptive_coding_reconciles_workspace_drift_before_dispatch` and then
failed the final verification receipt's `source_versions` assertion.
`Path.write_text()` wrote CRLF on Windows, while the expected SHA-256 used
LF bytes. The observed hash matches the CRLF bytes on disk. The test's text
reads normalized the line endings, so their assertions passed.

The gateway regression now writes explicit LF and CRLF bytes in separate
cases and checks each receipt against the hash of the corresponding input.
Both cases require refreshed reads, a new check on the same attempt, and
preservation of the external edit. The receipt contract binds verification
to the exact checkout bytes.

**Do not reintroduce** platform-default text writes in fixtures that assert
an exact source hash. Supply the file's bytes explicitly.

Run both cases on Windows with the following command. The agent did not run it.

```powershell
python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k reconciles_workspace_drift_before_dispatch
```

## Vitest results missing from the native completion gate

In Aria task `task_20261229_000013`, Coding child
`task_20261229_000014` ran the API suite through `shell`. The retained
output from 2026-12-29 showed ten passing test files, 101 passing tests,
and two skipped live-model cases. Earlier runs failed a multimodal case
and Desktop typechecking. The task recorded no `verify_coding_change`
receipts, so every required file lacked current passing coverage when
completion was proposed. The message displayed eight of the ten missing
files. The stored task is cancelled.

The host also had no way to credit Vitest at the verification boundary.
Framework discovery could recommend Vitest, but the receipt parser and
completion matcher only recognized pytest. A shell exit code cannot attest
per-file coverage or bind the run to the exact current verification inputs.

For the Aria API, the Coding model can select `verify_coding_change` with
`cwd` set to `apps/api`, literal argv `["pnpm", "exec", "vitest", "run"]`,
and a setup command `["pnpm", "build"]` if the compiled API is needed.
The default Vitest reporter supplies per-file rows and final counts.
Mana-Agent checks that the counts agree, resolves the rows against the
package cwd, and checks the current revisions of the test, source and
configuration inputs at completion. Whole-file coverage excludes filtered,
truncated, incomplete, skipped and stale evidence. Each isolated receipt
still requires a matching ToolRunner result.

When those receipts are missing, the completion correction includes literal
arguments for the affected Vitest package. For a package that declares a
build before its Vitest run, the correction includes that prerequisite as
`setup_argv`. Test fixtures and data files do not become required test files
solely because they live in a test directory.

Do not infer file coverage from exit status, recommendations, shell output
alone, or skipped cases. The two Aria live-model cases in
`active-intelligence.test.ts` and `tool-intelligence.test.ts` remain opt-in.

User-owned Mana-Agent verification

```bash
venv/bin/python -m pytest -q tests/coding/test_verification_diagnostics.py tests/coding/test_verification_intelligence.py tests/gateway/test_debug_plan_mode_contract.py -k 'vitest or p1_e0_host'
```

## Verification

Run the focused regressions first.

```sh
venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/test_internal_coding_engine_workflow.py -k 'adaptive_coding or whole_files or draft_waits_for_exact_approval'
```

The broader regression suite adds Evidence Board ingestion, recovery, the
coding toolbox, activity rendering, entry routing, and Batch compatibility.

```sh
venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/test_internal_coding_engine_workflow.py tests/coding/test_investigation_engines.py tests/test_coding_tool_system.py tests/execution/test_coding_research_recovery.py tests/test_operation_rows.py tests/gateway/test_entry_routing.py tests/test_openai_batch_coding_engine.py tests/gateway/test_coding_lifecycle_observability.py
npm --prefix apps/desktop run check
```

The gateway fixtures provide deterministic model actions. Verification
requires Docker and an appropriate local image in a live session.

## Native verification and tool recovery

### Retained source lookup after a scope rejection

On 2026-12-27, a coding session recovered one source artifact and received
two scope denials for subsequent `context_read_artifact` calls. The original
read receipts matched the active session, repository and checkout. The
activity log omitted the rejected IDs, so the exact references are unknown.
The generic permission error gave the model no way to distinguish a bad
reference from a missing grant. A path lookup could also stop at the first
inaccessible task-linked artifact even when an older matching read was valid.

The store now distinguishes scope rejection from corruption. An exact
reference outside the active scope still fails. Coding returns a specific
error and asks the model to select retained source by path and line range.
Path lookup checks each matching candidate against the original scope and
uses the first authorized result. Source freshness and assignment checks
still apply. **Do not reintroduce** cross-scope access, implicit replacement
of a rejected exact reference, or progress credit for a denied read.

In a later session on December 27, a path-only lookup failed immediately
after a successful read of the same file. The Evidence Board had reused an
observation from an earlier session. Its original provenance pointed to that
session's artifact, while the selected task's `repository.evidence.reused`
event held the new read receipt.

For path lookups without a pinned evidence ID or revision, coding now
checks the selected task's latest 80 reuse events. A matching evidence ID
and revision identify the task's own artifact for the shared observation.
The store verifies the artifact's integrity and active scope before the
existing source and range checks. Exact selectors continue to use their
original references.

User-owned verification remains pending.

```sh
venv/bin/python -m pytest -q tests/evidence/test_repository_evidence_board.py tests/coding/test_repository_intelligence.py tests/coding/test_adaptive_progress.py tests/context_cost/test_context_cost_core.py -k 'artifact_scope or artifact_path_lookup or artifact_reuse'
```

### Overlapping cached reads and rejected recovery selections

On 2026-12-27, the realtime coding model requested five overlapping ranges
from a previously inspected file. The trace showed roughly 25 seconds of
model wait across those requests. Although the activity labeled the results
as cached, the file reader reopened and hashed the file, and evidence
ingestion saved some subsets as separate observations. After the same evidence
stalled recovery, the first selection outside the terminal-only tool set
failed immediately with a message telling the model to choose again.

The admitted read implementation now retains bounded file snapshots inside
the assignment cache. It checks file identity and change metadata before
using retained bytes. A file change, an evicted snapshot, or a checkpoint
resume with no live snapshot requires a fresh source read. A covered range
can use earlier current evidence links for the same task, checkout, and source
digest. The coding prompt shows which ranges were inspected and points to
retained output when a repeated range is omitted from the model context.
Mutation authorization and verification still check their required inputs.

When realtime recovery offers only `submit_coding_result`, a rejected
selection gets one correction that names the exact tool and result fields.
Rejection still occurs before dispatch, and completion still requires current
verification. **Do not reintroduce** duplicate evidence publication for fully
covered ranges or a terminal-only rejection that promises a correction without
giving the model that opportunity. Live replay remains unverified.

```sh
venv/bin/python -m pytest -q tests/coding/test_tool_runner_execution.py tests/evidence/test_repository_evidence_board.py -k 'admitted_realtime_reads or repeated_read_reuses'
venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k realtime_recovery_corrects
```

### Verification receipts and exact patch recovery

Long compiler and assertion failures were difficult to repair when the relevant
diagnostic preceded the final 2,000 characters of command output. Checkout
verification reduced the output before retaining it, and equivalent failed
checks could run again against the same observed source. A successful exit
could also describe a test process that executed zero tests.

Checkout verification now retains a bounded redacted log through the existing
context store, records structured diagnostic groups, and returns a compact
preview. The durable action receipt retains the observation across setup and
verification approvals. Acceptance receipts include the selected criterion,
command identity, output and source version references. Baselines can support
an observed before-and-after comparison. Skipped or empty tests and obvious
informational commands give no acceptance credit. Explicit test and
configuration inputs, along with regular files named in the command, must
remain current.

The previous dependency builder compared file paths by equality and treated
each ordering edge as a success dependency. It also applied only to the
parallel route, so a native group with potential approvals could start a check
after its edit failed. Both dispatch routes now use the same registered
effects and dependency rules. A directory read conflicts with a mutation of
its child, and ordered diagnostics may follow a failure. Success prerequisites
skip dependent checks while independent siblings can still settle. A cancelled
thread wait requests cooperative stop and waits for the worker before releasing
ownership. ToolRunner and Supervisor retain responsibility for an uncertain
mutation.

Native patch recovery previously relied on the legacy context recovery
strategies. Native assignments now use exact hunks and can bind current source
hashes. Replacements recheck the previewed versions before writing. A changed
patch requires a fresh exact preview. A partial write reports remaining
changes, with rollback limited to files that still contain the operation's
own output when rollback was selected. Refresh the affected source before a
new patch. The scheduler and hash checks cover admitted operations and observed
content. Independent processes can change the checkout outside those controls.

**Do not reintroduce** tail-only command receipts, verification after a failed
required edit, acceptance from zero executed tests, fuzzy application of
native patches, or release of a mutation owner based solely on cancellation
of an awaiting coroutine.

```bash
venv/bin/python -m pytest -q tests/coding/test_verification_diagnostics.py tests/coding/test_repository_intelligence.py tests/test_parallel_tool_scheduler.py tests/test_apply_patch_context_recovery.py
venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k 'early_diagnostic or checkpoint_resumes_verification_commands or receipt_is_stale'
venv/bin/python -m pytest -q tests/coding/test_tool_runner_execution.py tests/coding/test_language_server.py tests/execution/test_execution_fabric.py
```

## Part 4 approval identity and tool contract integration

Two different Coding assignments could produce the same provider call ID.
Checkout verification used that ID and the setup command's position as its
transaction key. A second assignment could therefore conflict with a settled
action from a different checkout. A pending check also lacked an input stamp
to compare after a human response. Scope checkout verification actions by
task, call attempt, and command position. Compare the stored file versions
before using a resumed grant. A stale grant cannot execute the changed check.
Approved commands earlier in an unchanged setup retain their own receipts.

The native tool list previously rebuilt its contracts after ToolRunner
admission. A gateway verifier registered as an extra tool could be presented
as a generic custom tool. Use the same admitted contract for callable names,
descriptions, and input schemas. Keep model-facing projections tailored to
the authorized assignment. Static checks may supplement a production
wiring check. Completion also requires a current check beyond static analysis.

History polling decoded each prior tool payload to find source stamps. Cache
the stamp projection for unchanged serialized messages within one assignment.
Hash the current file at each boundary and preserve the exact provider
message identities. Ready operations now notify their dependent nodes rather
than requiring a scan of the pending graph after each settlement.

**Do not reintroduce** checkout verification keys shared across assignments,
reuse of approval after bound input drift, independent tool schemas for the
same admission, or cached source stamps as proof that checkout bytes stayed
the same.

### Adaptive file-change notices without a bound activity context

A direct `_reconcile_adaptive_context` call that found changed files crashed
with `'NoneType' object has no attribute 'protected_text'`. The notice path
assumed an activity context was always bound. Reconciliation now uses the
current activity protected text when a context exists, and otherwise falls
back to the gateway settings redaction list.

**Do not reintroduce** an unguarded `current_activity_context().protected_text`
read on the adaptive file-change notice path. Run
`venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k 'branch_creation or agent_edit or reconciles_workspace_drift'`.

```sh
python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k 'resumes_verification_commands or uses_scoped_structural or runtime_acceptance'
python -m pytest -q tests/test_parallel_tool_scheduler.py tests/coding/test_tool_runner_execution.py
```
