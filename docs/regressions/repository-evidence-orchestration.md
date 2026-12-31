# Repository Evidence Board and independently scheduled investigation

Status: implementation on the feature branch with uncommitted follow-up changes.
Verification status is recorded with each regression.

## Investigation reuse treated an evidence update as a new assignment

On 2026-12-29, `test_investigation_matches_multiline_code_citation` completed
the first investigation, then failed the reuse dispatch with
`PermissionError: The investigation assignment changed before dispatch`.
The first run stored a coding assignment and later wrote evidence
requirements, which incremented `row_version`. `assignment_for` returned the
stored assignment with the admission `task_version`, and the pre-dispatch
check required those versions to stay equal.

Reuse now compares objective, scope, task kind, layout, and requirement
identities. Evidence and progress updates may advance `row_version` without
revoking the admitted assignment. A changed objective, scope, or stored
assignment still fails closed before dispatch.

**Do not reintroduce** a pre-dispatch fence that treats every `row_version`
bump as an investigation assignment change.

User-owned check:
`venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py -k 'investigation_matches_multiline or reuse_survives_evidence_version'`.


## Empty batch reads returned success with zero files

On 2026-12-27, DEBUG task `task_20261227_000016` against NetPeek repeatedly
completed `batch_read_files` and `repo_batch_read` as `Read 0 file selections`.
The retained native messages show the model sent `{"files": []}` and, for
`batch_read_files`, `max_bytes: 60000`. The same turn filled
`batch_search_files.patterns` because that array declared item objects.
`batch_read_files.files` and `repo_batch_read.files` were untyped arrays, so
the provider emitted an empty list. Schema validation accepted the empty
array, execution returned `ok: true` with no rows, and Coding Activity counted
zero successful file selections.

The registered schemas now describe each file item as a path string or a
range object, require `minItems: 1`, and use registration revision `2`.
Empty selections fail validation and, if they still reach execution, return
`EMPTY_FILE_SELECTION`. Do not register a batch-read `files` array without
item shapes, and do not treat an empty batch read as a successful observation.

User-owned check:
`venv/bin/python -m pytest -q tests/coding/test_batch_read_files.py tests/test_coding_tool_system.py tests/test_batch_file_ops.py tests/test_repository_tools.py`.

The agent did not run the tests or replay the live NetPeek task.

## File evidence replaces coding-loop board writes

Coding previously wrote every read and edit onto the SQLite Evidence Board.
Repeated turns then treated missing or unknown board rows as a reason to
investigate again. Coding evidence now lives in
`~/.mana/repository/<repo-id>/evidence/`. A path is gathered only when its
evidence file is missing or the source hash changed. Agent edits update that
file immediately. Status is only `current` or `stale`. Unknown is never saved,
because a missing observation would look like a fact and cause repeated
discovery. Evidence Board writes are disabled. Leftover PLAN/DEBUG readers
see only historical board rows.

Do not reintroduce Evidence Board writes from `ingest_operation`,
`record_observation`, `submit_findings`, or `invalidate_sources`. Do not write
an evidence file with status `unknown`.

User-owned check:
`venv/bin/python -m pytest -q tests/coding/test_file_evidence.py tests/evidence/test_repository_evidence_board.py`.

## Windows file-evidence index contention

On Windows, a test with 16 concurrent evidence writes hit contention on
`.locks/index.lock`.
The failure came from the C runtime's bounded byte-lock retries on the
shared index. The failing call path takes distinct record locks and then
the common index lock. It contains no recursive index acquisition.
The candidate coordinates Windows threads by canonical path and retains
cross-process exclusion on byte zero via `LockFileEx`. Only the Windows
lock-violation error is retryable. A monotonic deadline and the tool's
cancellation signal govern the wait. Compatible nested access reuses the
existing lock. Shared-to-exclusive upgrades and reverse acquisition fail.
Independent record reads and writes still use separate paths.
[Failed Windows CI job](https://github.com/manaplatform/mana-agent/actions/runs/52753942700/job/163277581387),
[Microsoft `LockFileEx` documentation](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-lockfileex).

User-owned check on Windows with Python 3.12:
`python -m pytest -q tests/coding/test_file_evidence.py`.
The same file is part of the [full-runtime gate](realtime-broadcast-traceability.md#full-runtime-acceptance).
The spawned-process and 16-producer fixtures also cover POSIX locking.
Candidate platform results are pending.

## File-evidence migration left DEBUG readers and duplicate accounting behind

After board writes stopped, several leftover readers still assumed every
observation had a `board_ref`. Refreshing a stale file observation called
`row.pop("board_ref")` and raised `KeyError`. `query_evidence` opened the
board only when a historical reference already existed, so the first query
failed with `'NoneType' object has no attribute 'query'`. Native duplicate
read detection hashed `file_evidence`, which is present on the first gather
and empty on a cache hit, so identical reads looked novel. C symbol
extraction required the function body to start on the next line. Historical
`seed_record` helpers omitted `derived_from` relations and reuse receipts
that leftover board queries still need. Investigation recovery linked
current rows through `link()`, which had been turned into a no-op.

DEBUG refresh now drops a missing board reference safely, `query_evidence`
loads leftover board rows and current file records, fingerprints ignore
`file_evidence`, one-line C functions are indexed, leftover task links can
be attached without writing new board rows, and historical test seeds restore
relations and reuse receipts.

**Do not reintroduce** a required `board_ref` on file observations, a
`query_evidence` path that assumes the board is already open, or duplicate
read fingerprints that include `file_evidence`.

User-owned check:
`venv/bin/python -m pytest -q tests/coding/test_file_evidence.py tests/coding/test_investigation_engines.py tests/evidence/test_repository_evidence_board.py tests/gateway/test_debug_plan_mode_contract.py tests/gateway/test_evidence_driven_orchestration.py tests/test_internal_coding_engine_workflow.py`.

## Investigation reuse and compact reads dropped current file evidence

After board writes stopped, investigation reuse still needed a historical
board row so `board.get(supporting)` could skip a second `validate_source`.
The engine test seeded that row, then asserted `query()["records"] == []`.
Compact adaptive results also removed `file_evidence`, so the first
`read_file` no longer showed the gathered path for `evidence_read`. A resume
fixture still required `investigate_repository` to disappear even though
realtime Coding now offers every authorized tool.

Investigation now reuses a current file-evidence record when the live hash
matches, verifies the citation against a host source read, and writes no
board rows. Compact model results keep the short `file_evidence` summary.
Resume keeps `investigate_repository` in the offered set.

**Do not reintroduce** investigation reuse that depends on new Evidence
Board rows, compact results that strip `file_evidence`, or a resume path
that hides `investigate_repository` after a known-file read.

User-owned check:
`venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py tests/gateway/test_debug_plan_mode_contract.py -k 'investigation_uses_selected_engine or adaptive_coding_resumes_after_a_model_wait_failure or adaptive_coding_corrects_evidence_reference'`.

## Investigation engine tests reused another checkout's file evidence

The engine fixture stored file evidence under the session Mana home with
repository id `repo`. The reuse case wrote `src/app.py` for one temporary
checkout. Later cases used a new checkout with the same file bytes, so
investigation treated the leftover record as current and skipped
`validate_source`. Directory citations still issued a read, which is why
only the later file-citation cases failed with `assert 0 == 1`.

Each investigation engine test now points `MANA_HOME` at its own temporary
directory before seeding or citing file evidence.

**Do not reintroduce** a shared session Mana home for investigation engine
fixtures that write file evidence under a constant repository id.

User-owned check:
`python -m pytest -q tests/coding/test_investigation_engines.py -k 'investigation_uses_selected_engine or investigation_matches_multiline'`.

## Symptoms and demonstrated mechanisms

An editable install failed at CLI startup with `SyntaxError: keyword argument
repeated: continuation_context`. The Codex parser supplied that keyword once
for the existing continuation ID and again for the evidence handoff. Build one
continuation payload and preserve the ID for all results. Include the provider
thread, turn, and observed changed paths when the engine yields for evidence.
Do not add a second continuation result field or discard the existing ID.

The next live attempt reached coding assignment dispatch and failed with
`CodexSettings.worktree_isolation: Instance is frozen`. A shallow copy is
still a frozen Pydantic model. The task facade now uses `model_copy(update=...)`
to start in the checkout already assigned by the lane. Preserve the parent
settings when constructing task workers. The facade fixture covers both engine
selections, the child checkout, and cancellation by the parent.

In the cancelled NetPeek investigation, the first OpenRouter request responded
in 2.7 seconds and the next request showed no completion or error for 2 minutes
46 seconds before cancellation. The native coding loop and inference engine
both published a start event for the same provider request. The inference engine
now owns that lifecycle, reports elapsed time and timeout, and the coding
worker cancels its in-flight await when the user stops the task. A shallow
layout assignment offers only the permitted layout and evidence tools.

A later investigation returned an enclosing JSON fence and the coding engine
rejected the response before checking the findings. Both engines now remove
one optional enclosing fence at their typed result boundary. Rejected values
stay out of user-facing validation errors. Existing child attempts preserve
their evidence references and are described to the model for same-task recovery.
Do not add a second activity entry for a native request, publish rejected provider
input in a diagnosis, or retry an investigation under a new scope.

### Native investigation report format regression

On 2026-11-18 at 22:47, investigation `task_20261118_000032` completed
`batch_read_files`, `repo_search`, and `read_file`. The provider returned
successfully and Mana rejected the final report with
`Invalid InvestigationResult (decision: json invalid)`. The journal omits
the final text, so the exact syntax error is unknown.

The native coding loop treated text without tool calls as a completion and
passed it to the JSON parser. Describing the schema in the prompt did not
constrain that text. The earlier JSON fence fixtures tested report decoding
without exercising the native completion path.

The native tool loop now accepts completion through one direct
`report_investigation` call. Its argument schema comes from the admitted
assignment. The terminal call uses the existing model budget, leaves no
pending tool action, and goes through the typed report and publication
checks. The loop rejects a report mixed with other calls or submitted by a
hosted program. Codex and existing text-based adapters keep their JSON
boundary. Malformed JSON reports explain the required format, and schema
errors omit rejected provider data from the diagnostic traceback.

Do not treat free-form text or successful repository reads as a native
investigation report. Preserve the selected backend, scope, and validation
when completing the report.

```sh
venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py tests/llm/test_engine.py -k 'native_investigation_completes or investigation_result or rejects_unregistered_and_invalid_tool_calls'
```

The agent did not run the tests or replay the failed live task.

### Native investigation report validation regression

At 22:59 on 2026-11-18, investigation `task_20261118_000037` completed
`batch_read_files` and `repo_search`. The next provider response failed
argument validation before any operation from that response was dispatched.
The journal reported `Provider tool arguments violate the registered schema`
without identifying the tool or rejected field.

The tool declaration used the model-facing report schema for local
validation as well as generation. Its schema omits fields and shapes the
typed decoder accepts for compatibility. For example, the generic schema
rejects `Observed` and an explicit legacy source excerpt before the decoder
can normalize the classification and preserve the excerpt for source
validation. The existing completion fixtures simulated the model after the
native inference validator, so they did not cover this boundary. The exact
rejected arguments in the live incident remain unknown.

Native inference now uses the same typed decoder for the registered terminal
report call that the handoff uses for reports from other sources. The
model-facing schema still guides generation. The publisher still checks
task identity, assigned requirements, scope, and evidence before accepting
findings. Executable tools retain strict schema checks. Their errors name
the registered tool and failed check without exposing arbitrary provider
property names or values.

Do not use the reduced provider schema as the local decoder for a terminal
report, or apply the report decoder to executable tool calls.

```sh
venv/bin/python -m pytest -q tests/llm/test_engine.py -k 'investigation_report_uses_typed_validation or rejects_unregistered_and_invalid_tool_calls'
```

The agent did not run these tests or replay the live task.

### Investigation report metadata regression

At 23:07 on 2026-11-18, investigation `task_20261118_000039` finished its
listing and search calls. The terminal report was rejected because it put
`architecture_relationships` and another unsupported field at the report
root. The diagnostic redacted the second field name and both values.

The schema defined links on each finding, but the prompt showed the link
array without identifying its parent. The typed decoder treated all extra
report-level data as a fatal validation error. Previous fixtures covered
link shapes inside a finding and unknown fields without a report body.

The prompts and schema description now place links inside the finding they
describe. The decoder drops unsupported report-level metadata only when the
response contains declared report content that passes validation. It records
the number of omitted fields in the report limitations. Links without a
finding association do not become repository evidence. A metadata-only report,
misplaced evidence or finding fields, and invalid nested data still fail
validation. The assignment, scope, and evidence checks still run before
publication. No migration is needed.

Do not infer finding associations from top-level metadata or give unknown
fields authority to bind evidence, request tools, or satisfy requirements.

```sh
venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py tests/llm/test_engine.py -k 'extra_report_metadata or investigation_report_uses_typed_validation or investigation_architecture_relationships'
```

The agent did not run these tests or replay the live task.

### Investigation report limitations regression

On 2026-11-18 at 20:08:59 UTC, native investigation
`task_20261118_000049` failed after a successful read batch. The traceback
places `Invalid InvestigationResult (limitations: tuple type)` in the shared
terminal report argument validator. The log omits the submitted value.
A report with a single string or explicit null reproduces the same error.
Earlier fixtures supplied an array or omitted the field.

The report schema and assignment prompt now specify an array of text notes.
The shared decoder wraps a nonblank string as one note and treats null or
blank text as an empty list. It normalizes these forms before checking the
report body and recording discarded metadata, so empty notes cannot make a
metadata-only report valid. Objects, numbers, and invalid array items
still fail with guidance that omits rejected input. The serialized form
and evidence publication checks stay the same, with no migration required.

Do not coerce arbitrary values to report notes or treat a limitation as
evidence that satisfies a requirement.

```sh
venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py tests/llm/test_engine.py -k 'report_limitations or investigation_report_uses_typed_validation or extra_report_metadata'
```

The focused regression tests passed locally. The original live task was
not replayed.

### Supervised child capacity regression

On 2026-11-18 at 20:17:23 UTC, repository workflow `task_20261118_000050`
stopped with `maximum concurrent supervised children reached`. Its four
earlier investigations had finished their active work and were waiting
with unresolved evidence requirements. The fifth child was queued and
never acquired a lease.

The supervisor counted every non-inbox `WAITING` sibling as active. This
made a sequence of blocked investigations exhaust a concurrency limit
after their workers had returned. Existing regression coverage exercised
inbox waits.

Only leased, running, and checkpointing siblings count toward the
supervisor's concurrent-child limit. New claims and resumed attempts
check capacity inside the supervisor's existing store lock. Waiting
tasks retain their attempt and evidence state. Existing waiting records
require no migration. Unresolved requirements still need supporting
evidence before the workflow can complete.

Do not count a waiting branch as active execution. Require a fresh slot
check before re-entering an active state.

```sh
venv/bin/python -m pytest -q tests/execution_supervisor/test_supervisor_core.py -k 'waiting_investigations_free_capacity or waiting_child_must_reacquire_capacity'
```

The regression tests passed locally. The original workflow was not
replayed.

### Inspection fan-out and latency regression

At 00:15 on 2026-11-19 Tehran time, DEBUG workflow `task_20261118_000056`
reported `maximum supervised children per task exceeded` after 20 minutes
34 seconds. Its 21 workflow decisions selected exact tool batches through
`inspect`. The gateway converted them into supervised investigations.
Twenty children made 63 extra model requests before the supervisor
refused the next child. Earlier direct-read fixtures used a gateway
without an assignment-capable coding engine and skipped the conversion.

AUTO and DEBUG now run the model-selected `inspect` batch through the
parent's read-only ToolRunner. The whole batch is validated before
dispatch. Source-backed results get versioned Evidence Board references.
An exact read of a current source reuses the saved result under its
existing ID. A changed source requires a new read. The next decision sees
actual line coverage and truncation, so it can select only the remaining
range. Reuse-only batches still count toward the no-progress threshold.

Explicit `investigate` requests continue to use the configured engine.
The workflow exposes the remaining lifetime child count and checks it
before adding a new investigation to TaskBoard. Existing investigations
retain their reuse and recovery paths. Existing saved tasks and evidence
require no migration.

Do not turn an already specified inspection batch into a new
investigation assignment. Keep each selected read subject to the parent
workflow's scope, authority, and budget.

```sh
venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/coding/test_investigation_engines.py tests/gateway/test_evidence_driven_orchestration.py tests/evidence/test_repository_evidence_board.py tests/execution_supervisor
```

The scripted replay completed 21 batches at zero available child slots in
6.45 seconds locally. It recorded 22 workflow decisions, 63 read operations,
and zero child backend requests. Live provider timing remains unverified.

### Evidence orchestration changes

Repository inspection found that AUTO/DEBUG saved inspection dictionaries on a
parent workflow and PLAN ran a native investigation session on that parent.
`ModePhase.UNDERSTANDING` and `INVESTIGATING` coupled knowledge acquisition to
workflow transitions. Neither form had independently schedulable task identity.
The run-scoped EvidenceLedger and EvidenceMemory could reuse reads, but they did
not represent durable repository assertions, supporting relationships, or
contradictory findings shared by different tasks.

The specialist queue selected jobs by priority without checking `depends_on`.
Its pending jobs were in memory. TaskBoard saved every cached task row, allowing
a stale board instance to overwrite unrelated progress. MainAgent's autonomous
step runner could mark a child complete without executing it. TaskBoard's
completion helpers caught transition failures and forced DONE; a queue worker's
completion message also did not establish independent goal verification.
These were source findings, not reproduced live incidents.

Native coding also had an unavailable-model branch that read allowed files and
returned a completed message. Both native calling paths now stop before selecting
any tool when their model is unavailable. Reading allowed files cannot substitute
for a missing decision or for implementing the objective.

The completion path also rebuilt a result after finding an already verified
escrow receipt. Repeated completion now reuses that receipt. Relative changed
paths are resolved in the admitted checkout before building artifact contracts.

## Ownership and corrected contracts

- The Autonomous Loop advances decisions and determines goal satisfaction.
  MainAgent coordinates through typed decisions and existing TaskBoard operations.
- TaskBoard owns objectives, assignments, dependencies, requirements, blockers,
  progress, and verification. Investigation and understanding are task kinds.
- RepositoryEvidenceBoard owns knowledge and its provenance. It has no task
  status, scheduling loop, worker claims, or goal-completion authority.
- Execution Supervisor owns attempts, leases, fencing, checkpoints, result
  escrow, recovery, and completion enforcement.
- QueueManager admits native tool work; AgentWorkQueue remains the native work
  adapter. Registered operations and queue jobs have durable correlation and
  atomic claims. Neither queue independently creates TaskBoard tasks.
- ToolRunner executes native tools. MainAgent does not directly mutate files.
  External Codex retains its own inner tool loop and provider provenance.

An existing Autonomous Loop can project its already admitted task into a
coordination lane using the same supervisor attempt and lease. This creates no
second root execution. Synchronous children reuse the existing capacity-lending
contract, and the projection follows the supervisor when the controller returns.

## Knowledge model and retrieval

Workspace SQLite migration 2 adds evidence revisions, source and dependency
indexes, relationships, task links, and durable operation/job records. Existing
task rows gain a compare-and-set revision. Only locally changed TaskBoard rows
are saved. A stale writer receives an explicit conflict instead of replacing
newer state. Queue jobs also use version-checked publication.

Evidence records carry repository/workspace and checkout identity, sources and
symbols/ranges, content hashes, category, structured observations and
relationships, limitations/errors, discovery time, producing agent/backend,
task/attempt/generation, decision/invocation, and result provenance.

The category is extensible. Standard uses include repository structure, code
behavior, dependencies, entrypoints, integration wiring, API/configuration
contracts, errors, root causes, test results, security constraints, and existing
implementation decisions. No repository-specific filenames are encoded.

Observed, inferred, and hypothetical are separate classifications. Supported,
contradicted, rejected, and pending validation are separate from freshness.
Model confidence never promotes a claim into a verified observation. Only host
ingestion records actual observations. Findings without current supporting
evidence produce no board reference. Pending hypotheses cannot satisfy a
required fact or enter model context.

Queries filter by repository, task, paths, symbols, category, dependency, and
one-hop relationships. They default to 20 records and a conservative 4,000-byte
model-context budget, with pagination and explicit detail retrieval. Optional
memory providers do not own these records or become startup dependencies.

Pagination advances only past consumed rows. Oversized entries return an ID for
paged detail retrieval. Required tools are checked against actual observations,
including bounded supporting evidence. Equivalent concurrent finding submissions
share an identity while each producing task retains its publication receipt.

File stamps come from the bytes read. Bounded immediate-directory manifests can
support layout observations without recursive source scans. Searches and errors
without a source version remain available in tool results. The board skips
unstamped observations and unknown labels. Coding queries, detail retrieval
and retained context select current, supported records, including when the
workspace contains older rows with unknown freshness.

After a successful write, the host checks the mutation receipt's output digest
against the affected file and records the current version without claiming
line coverage. When an agent creates and switches to a branch at the same
commit, matching file digests preserve prior reads. Checkout changes still
require fresh verification.

Known mutations invalidate affected findings in that source view and derived
findings. Query/dispatch/completion also recheck sources to detect external
edits, deletions, renames, and changed checkout contents. Other worktrees can
reuse a finding only if its declared source/dependency versions match. Unknown
or oversized source coverage remains an explicit limitation.

### Pagination and source read regressions

The pagination fixtures populated the board by repeatedly reading the same
source. `record_observation` reuses the evidence identity for an equivalent
source-backed read, so the board contained one row. The first-page test failed
and the cursor test only exercised one page. The fixtures now observe distinct
paths, and the cursor test fits one summary per page and checks that every ID
appears exactly once. A separate test checks identity reuse and task links.

The protected-source test creates `public.py` as a symlink to `.env`. The
`read_source` path check rejects the symlink before opening the file and raises
`PermissionError`. The test now checks that denial. Direct protected paths
still fail repository-relative path validation.

**Do not reintroduce** repeated identical reads as pagination fixtures or
permit symlink aliases in file evidence reads.

```sh
venv/bin/python -m pytest -q tests/evidence/test_repository_evidence_board.py -k 'large_board_context or pagination_does_not_skip or equivalent_source_observations or symlink_to_protected_source'
```

The agent did not run these tests.

### UTF-8 detail fixture on Windows

On Windows with Python 3.12 using cp1252 as its default text encoding, the
detail pagination test raised `UnicodeEncodeError` while writing its Persian
source fixture. The failure occurred before the Evidence Board read the file.
UTF-8 defaults masked the fixture's dependency on the locale.

The fixture now writes UTF-8 with LF line endings and checks that the exact
source excerpt survives reconstruction from pages capped at 256 bytes. The
Evidence Board already reads UTF-8 source, and the fix is confined to the test.

**Do not reintroduce** locale-dependent encodings in Unicode source fixtures.

Run the focused test on Windows with Python's UTF-8 mode disabled.

```powershell
python -X utf8=0 -m pytest -q tests/evidence/test_repository_evidence_board.py::test_detail_pages_preserve_utf8_and_bound_source_context
```

The agent did not run this test.

## Dynamic tasks, engines, and missing evidence

An investigation/understanding task has its own objective, owner, bounded scope,
evidence requirements, acceptance criteria, dependencies, and output references.
Equivalent requests reuse a task; stale completed findings require new evidence.
Understanding may synthesize current evidence without another source search.
Reading a certain number of files is never a completion criterion.

The selected coding engine executes these tasks in read-only mode. Internal
execution uses registered scoped read tools. External Codex receives the typed
assignment, read-only sandbox, disabled network access, and a structured result
schema. An unavailable or incompatible selected engine fails explicitly; it does
not switch to a native investigator or another provider. Task-local facades keep
concurrent continuation and working-directory state separate.

Each assignment has a task-specific Codex continuation namespace and uses the
checkout already admitted by its lane. Parent cancellation reaches these workers.
Native operations reject assignments whose objective, scope, requirements, or
dependencies changed during execution; external turns are checked at their outer
boundary, preserving Codex's ownership of its inner loop.

Findings can cite existing current observations. New citations are validated
through exact registered reads selected by the submitted citation, and retain
their source revision. The finding remains an inference. Provider operation
details are not relabeled as native ToolRunner receipts.

### Compound decomposition missing evidence requirements

A reported `multi_task_decomposition` failure showed `MultiTaskPlan.tasks.1`
rejecting a diagnosis child with an empty `evidence_requirements` list. The
compound planner's JSON schema permitted empty scope and evidence lists for any
task kind. Only local validation knew that `investigation` and `understanding`
required both lists.
The generic evidence object schema also omitted the fields needed to describe
an evidence requirement. Existing graph tests covered dependency errors and
constructed valid investigation children directly.

The [compound planner](../../src/mana_agent/multi_agent/runtime/multi_task_orchestrator.py)
now exposes that conditional requirement to the provider with separate task
variants and typed `EvidenceRequirement` records. Its prompt keeps diagnosis
inside the requested repair and uses read-only children for separately
requested deliverables. Each read-only child supplies canonical repository paths
and concrete evidence criteria. Runtime validation still rejects invalid plans
before child creation, and TaskBoard continues to store requirements as JSON
objects. Existing tasks require no migration.

**Do not reintroduce** a provider schema that admits investigation or
understanding children with empty scope or evidence requirements.

The agent did not run the regression tests or retry a live model request.
The regression includes a compound request to create a branch, repair a failure,
and bump the version.

```sh
python -m pytest -q tests/gateway/test_multi_task_orchestration.py -k multi_task_decomposition_schema
```

### Finding classification regression

On 2026-11-18 at 22:15, internal investigation `task_20261118_000023`
completed `batch_read_files` and received its final model response. The shared
parser reported literal errors on the first two findings' `classification`
fields. The child checkpointed before publishing findings. The logs preserve
the affected fields and omit the submitted labels, so the exact inputs are
unknown.

The model saw two classification vocabularies in the assignment. A finding
can be `inferred` or `hypothetical`, while an evidence requirement can also
accept host-created `observed` records. The old prompt described the
distinction in prose, the parser required exact enum spelling, and the error
only said `literal error`. Existing decoder fixtures used exact valid labels.

The prompt now states the exact finding labels and explains how to reference
host observations. The shared investigation decoder handles whitespace and
capitalization and interprets `observed` on a model finding as `inferred`.
Normal citation and evidence checks still apply. Only registered host reads
can produce observations that satisfy an observed-only requirement. Other
invalid labels fail with the allowed choices and without the submitted values.
Codex also surfaces this diagnostic when its investigation result is invalid.
No data migration is needed.

Do not admit model-supplied observations to the Evidence Board or classify
unknown labels as inferences.

User verification uses the following command. The agent did not run it or
resume the affected live task.

```sh
venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py tests/test_codex_integration.py -k 'investigation_classification or observed_label'
```

### Architecture relationship output regression

On 2026-11-18 at 21:55, investigation `task_20261118_000018` completed
`batch_read_files` and received a final model response. The result parser then
rejected entries 0 and 1 in the eighth finding's `architecture_relationships`
with string-type errors. The child checkpointed and blocked before publishing
findings. The redacted journal preserves the field locations, so the exact
rejected values are unknown.

The earlier schema advertised each link as an open string map. The prompt
supplied no field names or example for representing multiple targets. Runtime
validation required string values and rejected the report when an entry used
another type. Earlier parser fixtures omitted architecture links.

The shared investigation prompt and schema now request one link per object with
string fields `source`, `relation`, and `target`. The local parser still accepts
earlier flat string maps and rejects nested values. Both shapes serialize to
the existing evidence format, so existing records need no migration. The
fixtures cover schema shape, round-trip parsing, publication, and redaction.

Do not reintroduce an open map in the model-facing architecture relationship
schema. Send multiple targets as separate links and keep invalid relationship
values out of public errors.

User verification uses the following command. The agent did not run it or
resume the affected live task.

```sh
venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py -k 'investigation_architecture_relationships or uses_selected_engine'
```

### Finding requirement binding regression

On 2026-11-18 at 22:08, investigation `task_20261118_000021` completed a
`repo_search` and received a structured report. The session journal recorded
five saved findings before the child checkpointed and blocked with
`Investigation requirement references an unknown finding`. The journal does
not retain the rejected index.

The earlier response contract used a separate map of requirement IDs to
zero-based finding positions. An out-of-range position passed type validation,
and the publisher checked the bounds only after saving the findings. The
selected-engine fixtures contained valid positions and missed the partial
publication path.

The shared schema now places `requirement_ids` on each finding. The publisher
validates these IDs against the assigned requirements before resolving citations
or saving findings, then applies the existing classification, category, and
evidence checks. The IDs belong to the report and stay out of reusable evidence
identity and storage. Existing evidence can still be bound by its board
reference. Older reports with valid positions remain usable. Invalid positions
are rejected before any report findings are published. No migration is needed.

Do not expose finding positions as references in the model-facing schema or
defer binding validation until after publishing the report.

User verification uses the following command. The agent did not run it or
resume the affected live task.

```sh
venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py -k 'uses_selected_engine or binds_requirements_on_each_finding'
```

### Unknown evidence requirement regression

The 2026-11-18 session at 22:22 reported
`Investigation report referenced an unknown evidence requirement`.
TaskBoard's admitted assignments for children `task_20261118_000025` and
`task_20261118_000026` each contained only `repository_finding`. The response
passed structural validation and failed the assignment membership check. The
session does not retain the rejected ID or the binding field that supplied it.

The response schema allowed arbitrary strings in `findings[].requirement_ids`
and arbitrary keys in `evidence_bindings`. The prompt also showed
`entrypoints` as a sample ID even when the assignment had no such
requirement. That example could have been copied. Earlier fixtures used known
IDs for successful responses and did not check the schema against the
assignment.

The prompt now refers to the assignment directly. The shared schema builder
lists the admitted IDs as the enum for each finding's requirement list and
as the only keys in `evidence_bindings`. Codex receives the same schema through
its output schema parameter. Native text responses still pass through the
publisher's exact membership check before citation reads or finding
publication. Valid legacy positional reports remain supported. Errors
identify the binding field and omit the rejected ID. No migration is needed.

Do not put sample requirement IDs into the prompt or accept arbitrary
binding IDs. Keep requirement selection tied to the admitted assignment.

User verification uses the following command. The agent did not run it or
replay the affected session.

```sh
venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py tests/test_codex_integration.py -k 'uses_selected_engine or investigation_schema'
```

### Source citation regression

NetPeek investigation `task_20261118_000011` completed its model turn and several
source reads, then failed during directory citation validation. The SHA-256
submitted for `src` matched the retained `repo_search` output artifact. The
registered listing of `src` produced a different digest. The old result schema
required a digest on every citation and exposed artifact references alongside
actual source stamps. Existing engine fixtures provided the correct digest in
advance and missed this distinction.

Both engines can return exact source locations without a SHA-256 or an
excerpt. The host reuses a matching current observation or runs the precise,
scope-checked read selected by the citation. New file citations specify
1-based inclusive start and end lines. The stored source version and bounded
excerpt come from the read. Earlier reports can still submit a digest or
excerpt, which the host validates against the selected source. No database
migration is needed.

Follow-up child attempts `task_20261118_000013`, `task_20261118_000015`, and
`task_20261118_000016` also failed citation validation after successful model
and tool calls. Their journals establish which selected reads finished. They
do not retain the rejected excerpt needed to identify each mismatch.

The advertised result schema leaves source hashes and revisions to the host.
Native batches attach per-file references to the first 20 result rows when
they contain complete, current, bounded reads. Each reference identifies the
file observation and exact line coverage from the registered batch receipt.
This allows a finding to reuse the same observation without reproducing file
text or a digest. New directory citations use the location and directory kind.
Matching legacy file excerpts allows indentation and blank-line differences
while preserving spaces within lines. Legacy directory excerpts can be
manifest text or a list of observed entry names, with every name required to
match.

#### Host-captured excerpts

At 22:30 on 2026-11-18, investigation `task_20261118_000028` stopped after a
successful validation reread of `scanner.c` lines 846–867. The saved initial
read covered lines 840–875. Both reads have the same file digest, and the
overlapping content is identical. The session retained the selected line range
but omitted the submitted excerpt and digest. The exact rejected value is
therefore unknown.

The result schema had still advertised model-written excerpts, and its
validator required an excerpt for hash-free file citations even when the
model supplied a complete range. This made exact source selection depend on
reproducing source text. The schema now leaves excerpt capture to the host.
The publisher saves the text from the selected lines and reports the failing
finding, source index, and safe reason on a mismatch. Earlier tests populated
the excerpt when testing hash-free citations. The updated fixtures cover a
range-only read, reuse of a broader observation, and rejection of a bad range
or invalid legacy quote or digest.

Do not require a model-written quote to resolve an exact source location.
Validate the path, source kind, line coverage, and any supplied legacy proof.

```sh
venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py -k 'uses_selected_engine or matches_multiline_code_citation or source_versions_host_owned or file_citation_requires'
```

The agent did not run this command or resume the failed live task.

#### Shallow layout citation regression

At 22:39 on 2026-11-18, investigation `task_20261118_000030` completed a
root listing, then stopped after the model returned its report. The transcript
and the parent execution journal recorded the failure as `'read_file'`.
The saved child assignment allowed only shallow root discovery. There was
no external file-read call or registered citation read in the journal.

ToolRunner correctly excluded `read_file` from shallow authority. The
report schema still advertised file citations, and the source validator
indexed the missing tool schema when resolving one. That lookup failed before
a ToolRunner request could enforce the scope. Earlier citation fixtures used
file-capable assignments.

The assignment now carries the shallow-layout restriction derived from the
same TaskBoard predicate as ToolRunner. The shared report schema and prompt
permit a direct citation only to the immediate root listing for that scope.
Report validation rejects file and nested directory citations before any
source validation read or finding publication. Citation resolution reports
a scope error if a required tool is unavailable. Explicit audit and scoped
file assignments retain their existing capabilities. No data migration is
needed.

Do not advertise file citations in a shallow-only assignment or register
a file-read capability to recover from an invalid citation.

```sh
venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py -k 'shallow or audit_file_citation or unavailable_read_tool'
```

The agent did not run the tests or replay the live task.

#### Investigation recovery after direct inspection

On 2026-11-20, an AUTO activity report showed direct repository observations
being saved before the workflow stopped with `Investigation recovery must
match the saved child, objective, and scope`. The excerpt did not contain the
rejected payload. A direct inspection creates observations on the parent.
It supplies no child or checkpoint for `investigate.recovery`.

The gateway previously checked investigation recovery only during dispatch,
after the native model's correction window. There was also a separate
dispatch mismatch. An investigation recovery that selected
`resume_checkpoint` reached the lane's `retry_task` entry point, which
requires an explicit `retry` decision.

The mode validator and gateway now share the saved-child check. If the
context offers no saved child with a durable attempt, the single correction
can select another allowed action or submit a fresh investigation with
`recovery` set to `null`. When a child exists, correction guidance identifies
which fields differ without echoing rejected values. The gateway reads the
saved assignment again before importing evidence and reports any changed
scope or checkpoint as a permission error. Older tasks without saved scope
text continue to use their saved objective, paths, kind, and audit scope.

Under the Coding-owned evidence workflow, an eligible recovery selection
links current, supported observations from the legacy child to its parent.
The evidence retains the child's provenance. The gateway requests
cancellation of the old execution where applicable and Coding can select
fresh reads for unresolved questions. The supervisor completion gate still
requires a verified child result when an old supervised child remains
attached to its parent.

**Do not reintroduce** gateway-only investigation recovery validation,
observation IDs as recovery targets, or rerunning an investigation backend
while importing its saved evidence.

```sh
venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/gateway/test_evidence_driven_orchestration.py -k 'corrects_investigation_recovery or investigation_recovery_checks_saved_assignment'
```

The fixtures cover correction into a draft after direct inspection,
cross-parent and stale checkpoint rejection, and source freshness when
importing evidence through saved retry and resume decisions. Test execution
and live replay remain pending.

#### Citation shape regression

At 23:16 on 2026-11-18, investigation `task_20261118_000042` saved four file
reads and two searches. The terminal report failed validation at several
source objects. The journal recorded each citation position with the same
`value error` label. It omitted the submitted objects and the validator's
reason, so the exact failed rule in that run remains unknown.

The published source schema reused the legacy decoder's optional line
fields for both files and directories. That schema allowed unbounded files,
half-specified ranges, and directory ranges that the typed decoder rejected.
The formatter hid the distinction between these failures. Existing fixtures
checked for field presence and did not exercise the schema's range rules.

The shared response schema now requires a file kind and two positive line
boundaries for file citations, and excludes line fields from directory
citations. The shallow schema still admits only the root directory. The
decoder interprets a single supplied file boundary as that exact line and
keeps the existing quote and digest checks for legacy reports. Missing file
ranges without legacy proof, reversed ranges, and directory ranges receive
specific messages. No change to stored source records or read scope is
needed.

Do not make a missing file boundary expand a read, or use the legacy
decoder's optional fields as the model-facing file citation contract.

```sh
venv/bin/python -m pytest -q tests/coding/test_investigation_engines.py tests/llm/test_engine.py -k 'investigation_citation or single_line_citation or investigation_report_uses_typed_validation'
```

The agent did not run the tests or replay the live task.

Mode, compound, and MainAgent investigation dispatch all register the same
supervisor verifier for durable evidence requirements. Saved investigations keep
their attempt identity and scope when recovered, while different parents can
reuse evidence through Board references.

Tests cover hash-free file and directory citations with both engines, reuse of a
current observation, a search artifact hash in place of the source hash,
wrong excerpts and out-of-range citations, and recovery with a changed scope.
The original NetPeek task was cancelled after it saved its checkpoint. The
later DEBUG parent `task_20261118_000014` is waiting with a saved checkpoint.
A successful live run of the latest citation path remains unverified.

MissingEvidenceRequest identifies the existing coding task, exact requirement,
reason, and continuation reference. The existing controller can create focused
work, retain completed patches/checkpoints, and resume the same authorized
assignment through a validated recovery decision. Only dependent work waits.
MultiTaskOrchestrator reads model-authorized additions to the live TaskBoard
graph while independent children run. A worker's completed message is rejected
without TaskBoard and supervisor verification.

## Modes, compatibility, and recovery

AUTO and DEBUG choose tasks dynamically. DEBUG retains reported evidence and its
causal repair requirement. Explicit PLAN can write task/evidence state but cannot
mutate repository files without the human inbox approval for the exact revision.
New plan revisions cite evidence. Older approved plan payloads retain their digest
when the new optional reference field is absent. Evidence updates do not expand
approved file operations or replace the user objective.

Old understanding/investigating labels decode to the active lifecycle when the
workflow persists again; new work does not emit those phases. Legacy narrative
evidence is not imported as confirmed knowledge without provenance and matching
source versions. Existing run caches remain optimizations.

Checkpoints retain assignment snapshots, evidence references, requirements, and
existing receipt/recovery context. Stale attempts cannot publish board or tool
results. An interrupted operation is reconciled from its durable record rather
than automatically replayed. Secret-bearing queued work must use credential
references, rather than persist inline secrets. Stop old runtime processes before
upgrading; do not run mixed binaries against the migrated workspace database.

The existing Activity and Coding Activity surfaces receive correlated updates.
This change adds no standalone board former web client, scheduler, external service,
dependency, release, or deployment.

### Optional evidence and verification recovery

The reported native coding turn spent roughly 300 seconds gathering evidence.
The recorded NetPeek trace separates a provider wait from executed reads and
failed report citations. The earlier 21-batch replay also demonstrated child
fan-out, which the base branch already removed from direct inspection. The
specific 300-second run has no reproduced provider timing.

A first-decision AUTO draft for a named file exposed a separate remaining
defect. ModeWorkflow rejected it when its observation list was empty, before
the scoped worker could propose a patch or read the file. Repeated Evidence
Board queries also consumed workflow decisions without sharing the inspection
no-progress threshold. A failed verification could trigger a single revision,
after which the presence of the repair scope forced a terminal block. A
resumed native worker restored its old message history and dropped the newly
supplied observations.

AUTO now records the validated scoped plan immediately when selected. The
existing controller advances the same task through implementation, evidence
decisions, and verification recovery. Recovery saves exact checkpoint IDs,
keeps completed patches, and supplies current evidence to the resumed worker.
Passing regression checks from the failed revision remain required after the
last repair. The configured no-progress threshold stops repeated evidence
requests and repeated verification diagnostics. Native provider time is
measured separately and a task deadline caps an in-flight native request.
No stored-task or evidence migration is needed.

Do not reintroduce an observation-count gate on AUTO drafts, a one-repair
limit, or a recovery path that discards newly bound evidence. Keep exact
approval, durable action receipts, and independently executed verification
authoritative.

```sh
venv/bin/python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py tests/test_internal_coding_engine_workflow.py tests/coding/test_investigation_engines.py tests/evidence/test_repository_evidence_board.py
venv/bin/python -m pytest -q tests/gateway tests/coding tests/execution tests/execution_supervisor tests/evidence tests/persistence tests/memory tests/test_coding_memory_service.py
npm --prefix apps/desktop run test:e2e
```

The broader local run passed 1,340 Python tests, and the former web client run passed
47 tests. A Docker smoke test used the locally available Alpine image and
recorded a failing command at exit 7 and the same command passing at exit 0
after a fixture edit. Each run returned its own sandbox receipt. The exact
reported live-provider turn remains unverified.

## Scoped Coding investigation budget

On November 20 at 01:24:57 Tehran time, investigation `task_20261120_000008`
failed while its parent `task_20261120_000007` was still collecting evidence.
The Internal engine logged “The requested tool group exceeds the remaining
coding tool budget.” It rejected the parallel batch before dispatch. The
investigation had its own backend invocation and reported that rejection as a
failed assignment, so the parent's next Coding decision could not use the
evidence and choose a narrower batch. The session was subsequently cancelled.

A focused Coding decision now records a question and bounded reads or searches
on the existing task. Current exact file reads are reused before fresh
operations are counted. A rejected batch reports the allowance and keeps the
current receipts available to Coding. Evidence integration filters and ranks
the current checkout's observations. For new runtime-capability plans, Coding
owns any wiring edits. The completion gate matches isolated verification
receipts for the approved command and current source versions and requires
review and supervisor confirmation. Legacy records retain their approval
digests and can supply current evidence during recovery.

**Do not reintroduce** an investigation backend run for a Coding-owned question
or throw away valid observations when a batch exceeds the shared allowance.
Do not treat a planned command or a model-reported edge as independent
execution evidence.

User-owned verification:

```sh
venv/bin/python -m pytest -q tests/coding/test_scoped_evidence_tools.py tests/test_internal_coding_engine_workflow.py tests/gateway/test_debug_plan_mode_contract.py tests/gateway/test_feature_integration_lifecycle.py tests/test_codex_integration.py tests/test_tui_approval_realtime.py
```

The agent did not run these checks or replay the live incident. Live Codex
requires an app-server build that supports dynamic tools. Versioned exact reads
can be reused across attempts. Searches over directories are reevaluated because
the set of matching sources can change.

## Do not reintroduce

- Never implement `INVESTIGATE → UNDERSTAND → PLAN → CODE` as required stages.
- Never require unrelated investigation tasks to finish before coding can run.
- Never create investigation work where selected current evidence is sufficient.
- Never treat a model assertion, confidence, source filename, planned check, or
  checked-off task as independent execution/verification evidence.
- Never force DONE after a rejected transition or manufacture executed subtasks.
- Never complete the Autonomous Loop from a pending escrow record or a missing
  subtask executor; project the verified supervisor receipt into TaskBoard.
- Never let queue jobs create duplicate tasks or disregard declared dependencies.
- Never overwrite another task from a stale whole-board cache.
- Never turn an evidence update into permission to broaden an approved objective.
- Keep artifact digests separate from source digests. Resolve source versions
  from registered observations and validate any explicitly supplied digest.
- Never insert Mana decisions into external Codex's inner tool loop or silently
  change the selected engine after failure.

## User-owned verification

Start with the new contracts and integration fixtures:

```sh
venv/bin/python -m pytest -q tests/evidence/test_repository_evidence_board.py tests/coding/test_investigation_engines.py tests/gateway/test_evidence_driven_orchestration.py
venv/bin/python -m pytest -q tests/llm/test_engine.py -k timeout_cancels_selected_request
```

Then run the affected compatibility surfaces:

```sh
venv/bin/python -m pytest -q tests/persistence/test_workspace_sqlite_repository.py tests/test_multi_agent_core.py tests/test_agent_work_queue.py tests/execution/test_autonomous_loop_taskboard.py tests/execution/test_coding_research_recovery.py tests/execution/test_unified_autonomous_loop.py tests/gateway/test_multi_task_orchestration.py tests/gateway/test_debug_plan_mode_contract.py tests/gateway/test_lane_coordinator.py tests/coding/test_tool_runner_execution.py tests/test_chat_planning_mode.py tests/execution_supervisor/test_supervisor_core.py
npm --prefix apps/desktop run test:e2e
```

The fixtures cover empty/reused evidence, distinct observations/inferences,
unsupported hypotheses, stale sources and dependent findings, contradictory
records, task/repository isolation, bounded retrieval, source security,
task/job version conflicts, selected-engine assignments, missing-evidence
handoffs, task-kind identity/deduplication, and dependency isolation.

For live acceptance, use disposable repositories with each configured engine:
start with an empty board, repeat a related request, introduce a missing evidence
requirement during coding, allow independent work to progress, change a cited
source, interrupt an attempt, resume it, and review actual task/tool traces and
verification receipts. Confirm PLAN remains read-only before approval and that
runtime feature integration cannot complete without its existing evidence gates.
Provider behavior, interactive UI, performance, migration from real persisted
sessions, and broad compatibility remain unverified until these checks run.
Several legacy mode fixtures still script the retired embedded investigator and
expect sequential `evidence-N` IDs. Those fixtures need migration to typed
selected-engine responses and revisioned board references.
