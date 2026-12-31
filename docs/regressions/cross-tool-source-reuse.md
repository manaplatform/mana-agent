# Cross-tool source reuse and redundant investigation

## Symptom

Realtime AUTO and DEBUG coding loops repeatedly requested the same source
through different tools. A recorded sequence included `git diff`, `git show`,
full-file `read_file`, a contained range, and `context_read_artifact`, followed
by another model wait. Cached tool execution still spent a model round trip
because the model was told to recover retained text instead of receiving it.

## Root cause

Assignment-local range reuse existed for realtime `read_file`, but several
production gaps remained:

- Realtime admitted reads returned before `SharedReadCache.reuse_or_run`.
- Shared keys used a constant `repository_read` authorization string.
- `read_symbol`, investigation, artifact retrieval and shell inspection did
  not consult the same revision-aware coverage.
- Context compaction removed source and recommended `context_read_artifact`
  even when the runtime still held the exact range.
- Git wrappers recollected repository root and metadata after read-only
  commands.

Tool names were treated as the identity of source knowledge. Compression
could also present a preview as if it were exact coverage.

## Permanent fix

A revision-aware source coverage index now sits on the existing read-share,
operation cache, ToolRunner admission and evidence observation path. Source
identity uses workspace, repository, worktree, canonical path, source view,
revision, digest, authorization scope and conversation. Equivalent current
ranges are reconstructed without another physical read. Partial overlap
reuses covered lines and reads only missing coverage when a fresh snapshot is
required.

Each consumer still receives its own ToolRunner receipt. Shared reuse
revalidates path authorization. Invalidation increments a generation so a
completed stale read cannot repopulate the current cache.

Before the next model request, retained authorized ranges are restored into
the selected context when compression omitted them. The coding prompt and
Main supervision observations now treat a tool change as insufficient reason
to reread unchanged source.

Git root resolution is cached. Read-only Git metadata is reused only inside
the current admitted operation. Mutations still refresh Git state. An
unchanged HEAD is not treated as proof that the working tree is unchanged.

`read_symbol` and structural navigation reuse a current retained snapshot
before another physical read. Investigation lookup revalidates the
consumer's authorization identity. Compact `coding.source_coverage` deltas
are ingested by eligible coding dispatchers without broadcasting file
content. Git history and diffs remain distinct source views.

## Do not reintroduce

- Do not key source reuse on tool name alone.
- Do not skip `SharedReadCache` for realtime admitted reads.
- Do not use a constant `repository_read` string as the complete
  authorization identity.
- Do not recommend `context_read_artifact` when retained current source can
  be restored automatically.
- Do not treat Git history, diffs, staged files and working-tree source as
  the same view.
- Do not let a stale in-flight read refill the current cache after
  invalidation.
- Do not grant progress credit for equivalent cross-tool source requests.
- Do not let `read_symbol` take a fresh physical snapshot when current
  retained coverage already holds the file.
- Do not drop the retained snapshot from the coverage index after the
  admitted read operation has ended.
- Do not look up shared coverage without the consumer authorization identity.
- Do not broadcast full source content in coverage deltas.
- Do not return an identical current source cache hit without `reused`.
- Do not skip coverage ingestion for nested `investigate_repository` reads.
- Do not reject `read_symbol` `query` when the implementation already accepts
  that alias.
- Do not classify argv-form `git show` or `git diff` as mutating observations.
- Do not treat a `max_chars` budget that consumes an entire requested line as
  truncated coverage.
- Do not skip checkout snapshots for argv `rg` or `grep` search exits.
- Do not create a broadcast hub, register a repository, or walk the checkout
  while ingesting coverage for a localized read.
- Do not drop the engineering `progress_notice` when a recovering reused read
  also needs retained-source guidance.

## Scoped search exits and localized coverage ingest

Argv `rg` and `grep` stayed classified as read-only, so ToolRunner skipped
before-and-after snapshots. Invalid patterns, no-match exits, and unexpected
writes then settled as `FAILED` instead of `RECONCILED` or `OUTCOME_UNKNOWN`.
Coverage ingest also called `hub_for()`, which registered the repository and
walked `.` during a localized `read_file`.

The permanent fix keeps Git inspections snapshot-free, still observes scoped
search commands, and ingests coverage only from an already created hub.
Identical recovering reads attach retained-source guidance without replacing
the engineering notice.

User-owned verification:

```bash
python -m pytest -q tests/coding/test_tool_runner_execution.py -k scoped_search_exit_reconciliation
python -m pytest -q tests/test_intent_driven_discovery.py -k 'localized_read or sudo_feature'
python -m pytest -q tests/coding/test_source_coverage.py::test_investigation_then_direct_read_reuses_coverage
```

## Identical cache hits omitted `reused`

A second identical `read_file` of an unchanged working-tree file returned
`cache_hit` without `reused`. Git history and diff coverage tests then treated
the working-tree reread as a fresh observation. Nested investigation reads
also skipped shared-coverage ingestion at the compound-tool boundary, so a
later direct read could miss retained rows. `read_symbol` fixtures selected
`query`, while the registered schema allowed only `symbol`. Argv Git
inspections were classified as mutating because the read-only observer ignored
`argv`.

The permanent fix marks identical current source hits as reused, ingests
nested investigation source rows, registers `query` on `read_symbol`, and
classifies argv read-only commands with the same host checker used for string
commands. After the admitted operation ends, coverage ingestion also keeps
the snapshot already stored on the assignment read cache so a later
`read_symbol` can reuse it.

## Python 3.10 through 3.13 imports

The retained-source context variable referenced `SourceSnapshot` before the
class was defined. Python 3.10 through 3.13 evaluated that annotation during
import, interrupting pytest collection and the Desktop Registered Tools
request. Define the snapshot class before registering the context variable.
Verify the import and the registered tool response with
`python3.12 -m pytest -q tests/coding/test_source_coverage.py tests/runtime/test_desktop_protocol.py`.

## Windows CRLF source reuse

The Windows Python 3.12 job reported ten failures. ToolRunner had stripped
carriage returns from its sanitized result, so comparisons between retained
LF text and the current CRLF source missed valid coverage. Two fixtures also
used text-mode writes where their assertions depended on the exact newline
bytes. [Failed Windows job](https://github.com/manaplatform/mana-agent/actions/runs/52520594140/job/162488769984)

The reader and receipt-backed artifact lookup recognize the CRLF-to-LF
projection when comparing current source and retained text. The reader selects
and budgets the original lines. The range caches carry the observed byte count
so a resumed read can reopen the current snapshot if a projection changed the
byte count or the retained range lacks it. Reconstructed full snapshots must
match the raw source digest. Regressions write explicit LF and CRLF bytes on
every platform and check overlap, resumed reads, byte limits and artifact
freshness.

Do not treat a projected range as raw source when its byte count differs from
the read receipt. Check coverage against the current revision and use the
checkout bytes for source digests and budgets.

## Supervisor-only source reuse

A supervised Coding execution without a TaskBoard could read a file but hit
an attribute error when restoring the same content through an artifact or a
read-only shell inspection. Validate the retained receipt's actor, tool
registration and attempt against the live ToolRunner operation. The TaskBoard
continues to authorize reuse across assignments. The cached artifact and
repeated shell tests in `tests/coding/test_source_coverage.py` cover the
Supervisor-only path.

**Do not reintroduce** a TaskBoard dependency for reuse within one live
attempt. A sibling receipt still requires its TaskBoard grant.

## Verification

User-owned:

```bash
python -m pytest -q tests/coding/test_source_coverage.py tests/coding/test_read_share.py tests/coding/test_tool_runner_execution.py -k 'reuse or coverage or overlap or truncated or git_history or admitted_shell_search or scoped_search_exit'
python -m pytest -q tests/test_git_tools.py tests/coding/test_adaptive_progress.py tests/test_prompts_contract.py
python -m pytest -q tests/gateway/test_coding_performance_regressions.py tests/gateway/test_coding_loop_replay.py
```

These commands were not run by the implementing agent.
