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
- Do not look up shared coverage without the consumer authorization identity.
- Do not broadcast full source content in coverage deltas.

## Verification

User-owned:

```bash
python -m pytest -q tests/coding/test_source_coverage.py tests/coding/test_read_share.py tests/coding/test_tool_runner_execution.py -k 'reuse or coverage or overlap'
python -m pytest -q tests/test_git_tools.py tests/coding/test_adaptive_progress.py tests/test_prompts_contract.py
python -m pytest -q tests/gateway/test_coding_performance_regressions.py tests/gateway/test_coding_loop_replay.py
```

These commands were not run by the implementing agent.
