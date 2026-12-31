# Repository intelligence for native Coding

Realtime Internal AUTO and DEBUG can inspect repository structure using tools selected in the current coding assignment. The model can start with a direct read or edit, use text search, or request symbol navigation. Starting TUI, Desktop, or a simple coding turn performs no structural parsing or language-server discovery. Repository reads, commands, edits, and verification still pass through the existing capabilities, ToolRunner, and Supervisor.

## Structural navigation

Python and Python stubs use the standard-library AST. Install the optional extra to parse JavaScript, JSX, TypeScript, TSX, Go, Rust, Java, PHP, C, and C++.

```sh
python -m pip install 'mana-agent[repository-intelligence]'
# From this checkout
python -m pip install '.[repository-intelligence]'
```

The extra selects Tree-sitter 0.26 on Python 3.10–3.14 and 0.27 on Python 3.15. It uses individual upstream grammar wheels. Coding loads its grammars and initializes parsers on the first relevant structural call. Textual can independently import the shared optional binding for its editor. A file's grammar is selected by extension. The C adapter handles `.h` files by default. Syntax errors can yield partial results, and missing packages produce a structured limitation. Model-selected `repo_search` and `navigate_symbol` with `backend: "text"` remain available.

| Tool | Example selection |
| --- | --- |
| `find_symbols` | `{"paths":["packages/shared"],"query":"StorageAreaUsage","kind":"interface"}` |
| `read_symbol` | `{"path":"packages/shared/src/settings.ts","symbol":"StorageAreaUsage"}` |
| `navigate_symbol` | `{"operation":"references","path":"packages/shared/src/settings.ts","symbol":"StorageAreaUsage"}` |
| `call_graph` | `{"paths":["packages/desktop"],"query":"storageAreaUsage"}` |
| `repository_map` | `{"paths":["packages/shared"],"include_relationships":true}` |

Return fields include a repository-relative path, qualified name, parent, kind, line range, content hash, and analysis backend where available. Structural definitions, inheritance, imports, exports, references, and calls reflect syntax, with language-specific limitations. Use a configured server for semantic resolution. A known path and line can go straight to a bounded source read. Disambiguate equal names using the qualified name and file. A map returns observed package markers, entry and test candidates, language counts, and optional import and export candidates for the selected scope.

Scope validation rejects protected paths, symlinks, and attempts to leave the worktree. One structural call examines up to 128 selected files and reports truncation. The parser cache is local to the coding dispatcher, uses deterministic least-recently-used eviction, and limits retained source and structural data. Set `MANA_STRUCTURAL_CACHE_FILES` to 0–128 in `~/.mana/config.toml` (default 32). Exact source hashes validate reuse. Tree-sitter can reuse an edited tree when the old and new bytes establish an exact changed line range. Edits, renames, deletions, external changes, and checkout changes are reflected when the selected files are next observed. Relationships are computed from current selected files. The runtime discards superseded observations when a source version or live assignment changes.

## Optional language servers

Configure a **locally installed Docker image** with the desired language server already inside it. Add a language entry to `~/.mana/config.toml`.

```toml
[MANA_LANGUAGE_SERVERS.typescript]
image = "local-typescript-language-server:approved"
argv = ["/usr/local/bin/typescript-language-server", "--stdio"]
```

The application uses the local Docker socket and a pinned image ID. It performs no image pulls or installs. Native writable Coding assignments with command authority can request `navigate_symbol` with `backend: "lsp"`, a file, and a one-based line and Unicode character column. Use `paths` to include additional explicit source files, up to 32 in total. Actual operation availability follows the server's negotiated capabilities. Definition, references, implementation, type definition, hover, document/workspace symbols, diagnostics, and call hierarchy use validated protocol replies. The following selection requests a definition.

```json
{"backend":"lsp","operation":"definition","path":"packages/desktop/src/usage.ts","line":24,"column":14,"paths":["packages/shared/src/settings.ts"]}
```

Startup goes through the existing exact command approval, with the image, fixed launch profile, and initial document hashes bound to the approval. Repository configuration, ignored dependency trees, host environment variables, the real checkout, and unrelated repositories are outside the admitted snapshot. The container is non-root with network disabled, a read-only root and source mount, capped resources, and bounded scratch space. Server indexing and resolution are limited to the snapshot and may be incomplete for projects that depend on build metadata or external libraries. This backend is unavailable in read-only assignments.

A compatible session reuses the same language, image configuration, checkout, and document set. Source updates are versioned. The host filters returned URIs and positions, rejects edit and command requests, and discards results if admitted source bytes changed during the request. Initialization and requests expire separately. Sessions shut down when idle for 60 seconds, on cancellation, or when the assignment ends. If the Docker daemon goes away, cleanup confirmation is unavailable until it returns.

## Working Context and retrieval

Select `retrieve_repository_evidence` to rank source ranges in a named scope.
Text mode combines literal occurrences, BM25, and available declarations.
For a known path, use `{"mode":"exact_path","query":"src/settings.py"}`.
Use `exact_symbol` for a known identifier or qualified name. Regex mode uses
the bounded lexical backend. For reverse dependencies, select
`channels: ["graph"]`, a `seed_path` or `seed_symbol`, and `direction: "reverse"`.
Use the candidate's relative path, line range, and SHA-256 to select source
for a follow-up read. The result describes the searched scope, incomplete
coverage, and any unsupported resolution. [P0-E2 evaluation and limits](evals/p0-e2.md)

When a literal identifier search returns several occurrences, the result can
point to declaration tools already available in the assignment. Use package
scope and declaration kind with `find_symbols`. Use a qualified name with
`read_symbol` for an ambiguous method or a large source file. Text search and
direct reads remain available.

The active task and provider messages retain the user's goal, requirements, acceptance criteria, exact approvals, and continuation. Coding projects useful file identities, current edits, recent check state, and recovery status from the existing assignment checkpoint into the next decision. No additional conversation store is required. Source versions stay tied to file evidence under `~/.mana/repository/<repo-id>/evidence/` and retained result artifacts. Evidence Board writes are disabled.

Use `context_read_artifact` with the returned artifact ID, evidence ID, operation, diagnostic text, path and line range, qualified symbol, or a same-conversation prior task. Artifact reads recheck the conversation, checkout scope and source identity. Historical retrieval is explicit after a content mismatch. A retained range can satisfy only the lines actually present, and a symbol truncated by the tool budget remains partial. A structurally located symbol can be read separately with `read_symbol`.

Source-aware projections retain declarations and line ranges, diagnostic excerpts, failing assertions, and diff and search locations, with omitted ranges or counts. The underlying authorized output stays available through its artifact reference. Projection runs on new tool results before provider acceptance, and window recovery can reduce only the unaccepted suffix. Provider call/result identities and accepted messages remain intact. Read reuse and layout growth do not replenish progress or budget. A fresh structural discovery counts when the source supports a relevant target, diagnostic, symbol, or task behavior.

Part 3 can consume these existing source stamps, diagnostic projections, and operation receipts for verification and repair. The existing completion and exact approval contracts govern that work.

The gateway caches only the parsed stamp projection for recent result
messages. Every reconciliation still validates the observed content hashes
against the checkout. Stale excerpts are removed before reselection, with
provider continuation invalidated when source observations change.

## Scoped test discovery

Use `repository_map` with one package or directory and an optional
`test_symbol`. Package manifests identify where to look for test configuration.
Test names supply discovery candidates. With a symbol, the map also reports
candidate test calls and imports observed in the selected scope. Read the
specific test or assertion to establish its relationship to the changed
behavior. A model can also use `navigate_symbol` for references and callers in
known files, or `repo_search` for identifier occurrences when no grammar is
available. Parse limits, missing grammars and partial findings remain visible.
See [verification and repair](adaptive-coding-runtime.md#verification-diagnostics-and-repair)
for how current check results establish completion.

## Verification

```sh
python -m pytest -q tests/coding/test_repository_intelligence.py tests/coding/test_language_server.py
python -m pytest -q tests/gateway/test_debug_plan_mode_contract.py -k scoped_structural
python -m pytest -q tests/coding tests/context_cost tests/evidence tests/gateway tests/evals tests/test_repository_tools.py tests/test_intent_driven_discovery.py tests/test_adaptive_coding_runtime.py tests/test_internal_coding_engine_workflow.py
```

The mock-server regression exercises the wire protocol offline. For an actual language server, use a locally available fixture image, approve the launch in an assigned worktree, and check that definition and reference responses stay inside the admitted source files. Run the repository benchmark against the same Python environment and fixtures with the Part 1 source pinned at `90507e47`.

```sh
PYTHONPATH=/path/to/part-1/src python scripts/benchmark_repository_intelligence.py --variant baseline --output /tmp/mana-part2-baseline.json
PYTHONPATH=src python scripts/benchmark_repository_intelligence.py --variant candidate --output /tmp/mana-part2-candidate.json
```

## Part 2 evaluation

The immediate baseline is Part 1 at `90507e47`, which contains the three fixture fixes after the reviewed `0a42a2d1`. Console and tool budgets and fixture inputs were held constant. The scripted and live comparisons use separate records. The fixture checker verifies the expected narrow patch and unchanged companion files. It does not stand in for a full project build or SWE-bench.

| Scripted measurement, three runs across eight cases | Part 1 | Part 2 |
| --- | ---: | ---: |
| Objective passes and runtime completions | 24/24 | 24/24 |
| Full source lines delivered | 1,002 | 39 |
| Serialized input message bytes | 1,509,861 | 1,539,413 |
| Model selections / executed tool calls | 114 / 90 | 114 / 90 |
| Median time to first relevant observation | 63.1 ms | 65.1 ms |
| Median time to first edit | 91.5 ms | 93.5 ms |
| Median assignment runtime | 94.8 ms | 96.8 ms |
| Unnecessary source reads / stale results / false blockers | 0 / 0 / 0 | 0 / 0 / 0 |

The large-symbol case sent two source lines instead of 323 and reduced serialized input from about 91.6 KB to 67.8 KB per run. Across the fixture set, extra structural metadata increased serialized messages by about 2%. Scripted byte counts are distinct from provider token usage.

In a separate macOS ARM64 probe, five alternating fresh-process imports had medians of 722 ms for Part 1 and 717 ms for Part 2. The CLI imported neither the new structural module nor the LSP client. A focused Python lookup took 27.5 ms cold and 4.17 ms warm with Part 1 text search, and 14.0 ms cold and 0.10 ms warm with Part 2 structural navigation. The latter reused parsed data 30 times. These small-fixture timings measure individual tool behavior, while the table measures a full scripted assignment.

In the initial live comparison, both variants made all eight objective edits. Part 1 recorded one completed assignment, five approval waits, and two other failures. Part 2 recorded five approval waits and three other failures. The model did not select a structural backend in those eight Part 2 runs. Median time to first relevant evidence was 7.43 s for Part 1 and 6.52 s for Part 2, and median time to first edit was 12.28 s and 11.08 s. Part 1 used 637,646 input tokens and 6,587 output tokens. Part 2 used 694,215 input tokens and 8,270 output tokens. Both used 56 executed tool operations. This comparison does not establish an end-to-end live completion or token improvement.

A paired follow-up used the final navigation guidance on the TypeScript and large-symbol cases. Each variant made both expected edits and stopped at exact command approval. Part 2 sent 11 source lines in the large-symbol case versus 101 in Part 1. Combined provider input was 152,952 tokens for Part 2 versus 153,648 for Part 1. The model used ordinary reads and search in both follow-up cases as well. Scripted runs and the Docker smoke exercise the structural and semantic paths independently of those live selections.

The portable macOS ARM64 TUI and Desktop's embedded Python launch with Core `0.17.3` and without the optional parser extra. The structural and mock LSP tests passed with the extra on Python 3.12 and 3.15. Upstream wheel tags matched the checked macOS, Linux, and Windows release architectures. The Core CI matrix runs the default tests first and then installs the extra for the grammar and mock LSP regressions. A local Docker smoke test required an exact approval, resolved a definition, reused the server, and confirmed the source mount, network isolation, non-root user, environment filtering, and cleanup.

## Change inventory

| Area | Files |
| --- | --- |
| Structural tools | `tools/structural_analysis.py`, `tools/repository.py`, `tools/contracts.py`, `tools/catalog.py` |
| Native execution and progress | `coding/adaptive.py`, `coding/adaptive_progress.py`, `coding/internal_engine.py`, `coding/programmatic.py`, `coding/scheduler.py` |
| Language servers | `coding/language_server.py`, `execution/providers/local_docker.py`, `config/settings.py`, `config/user_config.py` |
| Working Context and evidence | `coding/working_context.py`, `context_cost/artifact_store.py`, `context_cost/compression.py`, `repository_evidence/observations.py` |
| Execution authority and source reconciliation | `gateway/lanes.py`, `gateway/mode_workflow.py`, `multi_agent/agents/tool_runner_agent.py`, `multi_agent/tools/operation_policy.py` |
| Packaging, CI, and evaluation | `pyproject.toml`, `.github/workflows/ci.yml`, `.github/workflows/eval-regression.yml`, `scripts/benchmark_repository_intelligence.py` |
| Regression coverage | `tests/coding/test_language_server.py`, `tests/coding/test_repository_intelligence.py`, `tests/gateway/test_debug_plan_mode_contract.py`, `tests/test_coding_tool_system.py` |
| Repository documentation | `AGENTS.md`, `CHANGELOG.md`, `docs/adaptive-coding-runtime.md`, `docs/regressions/unified-adaptive-coding.md`, `docs/repository-intelligence.md` |

Application paths in the first five rows are under `src/mana_agent/`. The
Part 2 checks used Core and portable TUI `0.17.3` and Desktop `0.1.4`.
The [release notes](coding-intelligence-release-notes.md) describe the
versions that collect all four parts.
