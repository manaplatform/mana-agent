# Coding Intelligence Part 4 integration and release evaluation

The feature branch starts at Part 3, `8c1cabe2c483f8d5d656d6008add7718fcb5c1ea`.
The original main revision is `e0e65345a3b49ba802b8bb9219ad14b9760243fa`.
The Part 4 candidate is the local changeset on the feature branch. Use the
candidate's eventual commit ID for hosted CI and the release comparison.

## Runtime integration

The main route supplies the approved assignment to native Coding. Coding
chooses direct edits, scoped evidence, diagnostic operations, checks, recovery,
or completion in the same adaptive model-tool loop. The TaskBoard holds
durable progress and the Execution Supervisor enforces the attempt, lease,
approval, and cancellation boundaries. AUTO and DEBUG use the realtime native
assignment. PLAN preserves read-only drafting and exact approval before
execution. The external backend, explicit Batch, and supported programmatic
calling remain selectable.

Tool definitions now come from the contracts admitted by ToolRunner. The
actual verifier description and schema reach the coding model. Identifier
search results can point to scoped declaration tools. Parsing and LSP startup
remain on demand. The gateway caches each recent result's source stamps and
rechecks file bytes across boundaries. The engine reuses serialized history
records within an assignment and fingerprints parsed tool observations once.
The scheduler advances direct dependents as nodes settle and limits active
workers while retaining effect, approval, and success dependencies.

Checkout commands now carry task-scoped action keys. Before using an exact
approval the runtime compares the bound source and check inputs with current
file versions. An earlier settled prerequisite can reuse its receipt.
Production wiring completion requires a check beyond recognized static
analysis and continues to require source-backed wiring evidence. The host
can validate receipt identity and version, while the selected project tests
establish which behavior was exercised.

The Desktop terminal guard forwards host shutdown to the shell and retains
the workspace writer lock until that shell exits. The regression was observed
after all theme assertions had passed, during native PTY cleanup.

[Runtime guide](adaptive-coding-runtime.md) · [Repository intelligence](repository-intelligence.md)
· [Regression details](regressions/unified-adaptive-coding.md#part-4-approval-identity-and-tool-contract-integration)

## Security and execution lifecycle

Local regression coverage includes ToolRunner capability admission, protected
paths, source provenance, provider call/result pairing, exact grant and denial
paths, file drift during approval, cancellation and timeout settlement,
stale patch recovery, retained output, and no replay of settled setup. AUTO,
DEBUG, PLAN, Batch, provider and accounting contracts use the existing
gateway fixtures. The Docker verification smoke retrieved an early compiler
diagnostic from retained output, rejected foreign-session artifact access,
and cleaned up its container. This is focused execution-path evidence.
The Docker language-server fixture waited for its exact launch approval,
resolved the selected file, reused the session, and closed it when finished.

SWE-bench uses default transactional approvals with a fresh benchmark profile.
It requires a dedicated provider key. The disposable fixture comparison
can explicitly grant its fixed verifier using the existing ActionGateway and
one-time approval registry. Only that literal argv is admitted. The host
checks scoped file contents directly and never executes model-supplied code
during this fixture check. This scope does not extend to SWE-bench project
commands, language-server startup, remote services, or operator credentials.

## Paired fixture evaluation

Five repetitions across the same nine fixtures on macOS ARM64 and Python
3.12 used the same scripted actions and exact fixture approval policy. Both
objective file comparisons and the Coding engine's terminal status were
recorded. Source data include a localized config edit, Python and TypeScript
changes, a caller failure, scoped monorepo work, and an ambiguous method in
a large file. Scheduler, patch, approval, context, and provider failure
scenarios are exercised separately in production-path regression tests.

| Scripted text-navigation measurement | Original main | Part 3 | Part 4 |
| --- | ---: | ---: | ---: |
| Objective passes and runtime completions | 45/45 | 45/45 | 45/45 |
| Selected model turns / executed tools | 215 / 170 | 215 / 170 | 215 / 170 |
| Serialized input message bytes | 9,534,990 | 3,002,115 | 3,037,450 |
| Offered schema bytes | 1,414,270 | 3,097,795 | 3,121,660 |
| Source lines delivered | 5,200 | 5,200 | 5,200 |
| Median time to first edit | 209.4 ms | 203.7 ms | 212.8 ms |
| Median assignment wall time | 224.5 ms | 219.4 ms | 229.0 ms |

There were no observed false completions or false blockers in this fixture
set. The scripted text actions read only the target files, leaving no
unnecessary reads to reduce in this sample. The candidate's separate
structural comparison completed 45/45 and delivered 75 source lines. Its
scripted actions used qualified names for the large and ambiguous symbols.
Actual model adoption, provider tokens, and behavioral gains require a paired
live run. Previous Part 3 live results reported 8/8 objective edits, 0/8
verified completions, 525,946 provider input tokens, and 28.20 s median wall
time. The preceding Part 2 live sample reported 610,523 input tokens and
19.42 s. The cause of that live latency difference remains unisolated.

Run the same harness against each source checkout with `PYTHONPATH` set to
the absolute path of its `src` directory. Run from the candidate checkout
with one common Python environment.

```sh
python scripts/benchmark_repository_intelligence.py --variant candidate --navigation text \
  --rounds 5 --approve-fixture-checks --output /tmp/mana-coding-paired.json
python scripts/benchmark_repository_intelligence.py --variant candidate --navigation structure \
  --case ambiguous-method --rounds 5 --approve-fixture-checks --output /tmp/mana-coding-symbol.json
python scripts/benchmark_verification_intelligence.py --split calibration --output /tmp/p1-e0-calibration
```

For an authorized live comparison, use the fixture runner's `--live` option,
a separately budgeted evaluation profile, identical model settings and
`--approve-fixture-checks` on each revision. Compare resolved work, offered
schemas, actual provider usage, and elapsed time. Interpret waiting,
environment failures, and incomplete patches independently of resolution.

## Internal performance and startup

An identical eight-test gateway profile showed schema construction dropping
from 104.3 ms to 1.7 ms total and history refresh from 4.4 ms to 2.1 ms. The
two runs spent 839 ms and 914 ms in mode persistence respectively. These
are cumulative profiler times over the same selected paths. Persistence
and verification dominated this sample. The full profiled suite timing
rose from 14.36 s to 14.77 s, so the 20% runtime overhead target remains
open. The exact approval checks add their own input validation.

A separate 96-message history probe with 2.38 MB of prior results measured
warm reconciliation at 1.47 ms for Part 3 and 0.06 ms for Part 4. The first
probe took 1.70 ms and 2.23 ms respectively. Both detected a subsequent
change to the file. The projection cache is capped at 128 messages per
assignment. These are local cost measurements. No retained-memory growth
or long live-session soak has been established.

A scoped repository-intelligence probe examined one eight-file package in
both an eight-file repository and a 1,024-file monorepo. With the target
already cached, seven additional files were parsed in each scope. Repeated
reads of the 7,502-line target took about 4.2 ms, and an edit produced a
different source hash on the next read. The first cold parse and import
took 65.9 ms. Scoped text search took about 6.4 ms and only reported text
matches. The separate local Docker language-server fixture took 190 ms
for approved startup and the first query, then 2 ms with the reused session.

Five alternating fresh-process runs on macOS ARM64 and Python 3.12 gave
these process medians.

| Startup probe | Part 3 | Part 4 |
| --- | ---: | ---: |
| CLI import | 941 ms | 965 ms |
| Desktop Python sidecar hello and exit | 831 ms | 829 ms |
| TUI setup frame, fresh profile | 988 ms | 989 ms |
| TUI setup frame, repeated profile | 956 ms | 959 ms |

The CLI probe loaded neither the structural parser module nor the language
server module on either revision. These startup probes used local component
boundaries. First live chat, provider discovery, network overhead, and
long-session resource use still require measured acceptance.

## SWE-bench

The selected dataset was `princeton-nlp/SWE-bench_Verified`, test split,
revision `c104f840cc67f8b6eec6f759ebc8b2693d585d4a`. The format smoke selected
`astropy__astropy-12907` from 500 dataset rows, checked out its base commit,
and produced one correctly identified empty prediction using `--skip-agent`.
Attempted live assignments, verified completions, and scored resolutions
were all zero. Resolution rates, false completion and blocker rates,
provider usage and cost are unavailable. The empty output is a format record.

Both paid smoke and full scoring require an authorized budget and dedicated
provider credential. Compare identical dataset revision, instance set,
model, environment, tool budget and timeout against the original main
and a committed Part 4 candidate. Preserve prediction JSONL and official
harness output for every selected instance. The current comparison cannot
support a claim of benchmark improvement.

```sh
python scripts/swe_bench/runner.py --dataset-revision c104f840cc67f8b6eec6f759ebc8b2693d585d4a \
  --instance-ids astropy__astropy-12907 --skip-agent \
  --work-dir /tmp/mana-swe-format --output /tmp/mana-swe-format/predictions.jsonl
```

[Dataset](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified/tree/c104f840cc67f8b6eec6f759ebc8b2693d585d4a)
· [Runner and grading commands](swe-bench.md#run-the-panel)

## CI and release gate

The earlier Linux Python 3.15 run failed in two TUI fixtures. One assumed
an operation row had already rendered and the other changed tabs before
initial focus settled. The corrections are present at Part 3 and its Linux
Python 3.15 rerun passed. Earlier Eval Regression runs failed before any
jobs started. The older workflow used the `secrets` context directly in
step conditions. The current workflow checks credentials in a step and
uses its Boolean output in conditions. The Part 4 workflow includes
changes in Coding and context cost in its path filters. Hosted live
evaluation remains a separate gate.

Part 3's hosted Linux Python 3.10 through 3.15 and macOS Python 3.12 jobs
passed. Its Desktop jobs passed on Linux, macOS, and Windows. Windows
Python 3.12 was still in the pytest step at review time. These jobs
belong to Part 3. Locally, the candidate's targeted Debian ARM64 Python
3.12 run passed 47 tests, including the optional grammars and terminal
guard. The optional macOS Python 3.12 run passed 24 tests. The preliminary
Alpine image lacked the compiler needed for its parser source builds.
Debian matches the glibc Linux release environment more closely.

The full candidate macOS Python 3.15 base run passed 4,146 tests with
26 skips. Additional focused checks covered the terminal hangup guard,
the runner preflight and path restrictions, and cancellation of queued
scheduler work. A separate Python 3.15 suite with optional parsers and
execution, transaction, context, Eval Lab, and Fleet coverage passed
366 tests. Workflow lint and source compilation passed.

These Part 4 package checks used Core and standalone TUI 0.17.3 and
Desktop 0.1.4 before the final manifest bump.
The local wheel and sdist passed Twine's metadata checks. An isolated
environment upgraded from published PyPI package 0.17.2 to the locally
built 0.17.3 wheel and passed `pip check`. The existing version metadata
and release validation passed.
The macOS ARM64 TUI archive passed checksum and launcher smoke verification.
Both Desktop installer formats built locally and passed checksum and
signature validation. The packaged DMG smoke timed out in two shell cases.
The process sample places the helper in macOS `ttyname` → `devname_r` →
`lstat` before the Python shell guard started. The source Desktop suite
passed all nine tests after the separate guard shutdown fix. The packaged
ZIP's embedded runtime imported successfully. Its full application smoke
was blocked by the DMG failure in the sequential release check. A clean
macOS runner must confirm the packaged Desktop shell and full native
installer suite. Test signing and provenance rules remain in force.
The Coding Intelligence manifests now specify Core and standalone TUI
0.18.0 and Desktop 0.2.0. Release readiness still depends on candidate CI,
the complete native package matrix, and authorized paired live evaluation.

### Final version preflight

The committed Part 4 source passed the hosted Ubuntu Python 3.15 base and
optional parser steps. Part 3's full hosted matrix also passed. The version
bump was checked locally on top of that source. The same 0.18.0 wheel passed
the Core install checks and supplied both ARM64 TUI archives and the macOS
ARM64 Desktop packages. The Desktop 0.2.0 DMG and ZIP checksums matched.
The ZIP's embedded Core reported 0.18.0 with sidecar protocol 1. Its seven
focused model selector, Settings, and update tests passed.

The 0.2.0 DMG repeated the packaged terminal stall on macOS 27.2 ARM64.
The native helper was blocked in `ttyname`, `devname_r`, and `lstat`
before Python started. Signature, metadata, and build checks do not
establish shell functionality. The local test run was interrupted after the
stall was sampled. Keep the packaged shell check required on a clean
native runner. [Part 4 hosted CI](https://github.com/manaplatform/mana-agent/actions/runs/47658434771)

[Part 2 Python 3.15 failure](https://github.com/manaplatform/mana-agent/actions/runs/47563531743/job/145810021796)
· [Part 3 hosted CI](https://github.com/manaplatform/mana-agent/actions/runs/47651768964)
· [Earlier Eval Regression admission failure](https://github.com/manaplatform/mana-agent/actions/runs/47558278927)
· [Published upgrade source](https://pypi.org/project/mana-agent/0.17.2/)
· [Draft release notes](coding-intelligence-release-notes.md)

```sh
python -m pytest -q
python -m pip install '.[repository-intelligence]'
python -m pytest -q tests/coding/test_repository_intelligence.py tests/coding/test_language_server.py
python -m pytest -q tests/test_package_version.py tests/test_publish_pypi_workflow.py
npm --prefix apps/desktop run check
npm --prefix apps/desktop run build
npm --prefix apps/desktop run test:e2e
```

## Files changed

| Area | Files |
| --- | --- |
| Native loop and tool admission | `coding/adaptive.py`, `coding/internal_engine.py`, `coding/programmatic.py`, `llm/engine.py` under `src/mana_agent/` |
| Verification and scheduling | `coding/scheduler.py`, `coding/verification_evidence.py`, `gateway/mode_workflow.py` under `src/mana_agent/` |
| Desktop terminal runtime | `src/mana_agent/runtime/terminal.py` |
| Evaluations | `scripts/benchmark_repository_intelligence.py`, `scripts/swe_bench/runner.py`, `.github/workflows/eval-regression.yml` |
| Regression tests | `tests/gateway/test_debug_plan_mode_contract.py`, `tests/runtime/test_desktop_protocol.py`, `tests/test_parallel_tool_scheduler.py`, `tests/test_swe_bench_runner_config.py` |
| Repository guidance | `AGENTS.md`, `CHANGELOG.md`, `README.md` |
| Guides and reports | Tool system, release, adaptive runtime, Electron Desktop, repository intelligence, SWE-bench, two regression notes, this report, and the draft release notes under `docs/` |

Suggested commit message `Integrate native coding verification and release checks`.
