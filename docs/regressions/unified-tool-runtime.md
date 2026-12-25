# Unified Tool Runtime

Native routing, chat, and coding previously maintained independent lists of tool names, descriptions, schemas, and effects. This required synchronized edits across catalog and policy modules. Q&A could invoke retrieval bindings without activity context, and queue jobs could reach their handlers without ToolRunner when the execution registry was absent. MCP approval receipts bound provider configuration but omitted the advertised tool revision.

## Registration and execution

The trusted composition in `mana_agent.tool_runtime.providers` publishes a shared first-party snapshot. Domain registrations define the public contract. A scope can pair registrations with local bindings and restrict their availability without changing the first-party snapshot.

The composition covers repository and coding tools, shell, Git and GitHub,
search, documents and spreadsheets, conversation and memory, TaskBoard,
browser and computer control, APIs, email, automation, Teach, Canvas, media,
and enrolled servers. MCP supplies configured registrations on demand. The
former chat inventory, routing inventory, and policy group lists were removed.
Investigation restrictions, lane permissions, connector allowlists, and
benchmark isolation still apply at their policy boundaries.

```python
from mana_agent.llm.tools import ToolBinding
from mana_agent.tool_runtime import ToolRegistration, ToolRegistry

def count_items(items: list[str]) -> dict:
    return {"ok": True, "count": len(items)}

definition = ToolRegistration(
    name="count_items",
    description="Count the supplied items.",
    provider="example",
    category="data",
    capability="count",
    effect="read_only",
    schema={
        "type": "object",
        "properties": {"items": {"type": "array", "items": {"type": "string"}}},
        "required": ["items"],
        "additionalProperties": False,
    },
)

registry = ToolRegistry()
snapshot = registry.register(definition)
binding = ToolBinding.registered(
    name="count_items", definition=snapshot.resolve("count_items"), func=count_items,
)
```

Use a typed input model or a lazy schema factory where appropriate. Production providers supply registrations at the composition point and bind handlers within the authorized task or session. Wire adapters can select explicit input projections for established argument formats. Register changes atomically with a new revision. Use the gateway to invoke a model-selected, authorized binding. ToolRunner continues to own execution admission and receipts. TaskBoard records task evidence, the Execution Supervisor validates attempt and lease ownership, and ActionGateway checks exact transactional approvals.

MCP discovery caches credential-free tool metadata on demand. A binding checks provider settings at invocation, and the client revalidates the advertised schema and description on the same connection used for the call. Approval binds the provider, tool revision, and argument digest. Pending approvals created before tool-revision binding require fresh review. The API and Desktop inspectors expose registration metadata without loading complete schemas or connecting to configured servers.

The mixed native and MCP fixture caught a failure before approval when the MCP
key contained both full revisions and exceeded the durable key length. The
tool revision belongs in the approved intent. The logical call key remains
stable across schema changes, so the gateway can invalidate an unused approval
or stop a replay of a previously executed action. Oversized logical keys are
hashed. **Do not reintroduce** the tool schema revision into the idempotency key.

Coding research keeps its existing lease, budget, public-source checks, and checkpoint. Its sanitized searches and browser calls run as registered operations on the supervised task. The original decision ID and admitted arguments are available to the execution receipt.

Existing conversation models can still request the registered conversation lookup using the legacy text form. The compatibility path validates the same binding and writes a correlated result to history. The next model request starts from the updated history because the synthetic tool call changes the provider continuation prefix.

**Do not reintroduce** consumer-owned inventories or direct model-to-handler callbacks. A provider probe or successful registration grants no execution authority.

## Verification

```sh
python -m pytest -q tests/tool_runtime tests/test_auto_chat_tools_catalog.py tests/test_tool_policy.py tests/test_programmatic_tool_calling.py tests/test_parallel_tool_scheduler.py tests/test_tool_worker_process.py tests/test_tools_manager.py tests/test_mcp.py tests/coding/test_tool_runner_execution.py tests/transactional_actions
python -m pytest -q
npm --prefix apps/desktop run check
npm --prefix apps/desktop run test:e2e -- integrations.spec.ts settings.spec.ts workspace.spec.ts
python -m pytest -q tests/test_package_version.py
python -m build --outdir core-artifact/dist
python -m twine check --strict core-artifact/dist/*
```

The local pass used the repository virtual environment. The full suite used
eight xdist workers with a fixed hash seed because some existing fixtures
parameterize cases from unordered collections.

```sh
PYTHONHASHSEED=0 venv/bin/python -m pytest -q -n 8 --dist loadfile --tb=line -o faulthandler_timeout=120
venv/bin/python -m pytest -q tests/coding/test_bug_research.py tests/gateway/test_coding_bug_research.py tests/execution/test_coding_research_recovery.py tests/test_spirit.py tests/test_package_version.py
```

Use a fresh output directory and one verified local wheel for the macOS arm64
packages. The Desktop build and smoke ran from an isolated copy with `npm ci`
to match the lockfile. The copy must include the shared theme and logo from
the repository root.

```sh
python scripts/release/bundle.py tui --wheel "$wheel" --output "$package_dir/tui"
python scripts/release/bundle.py desktop --wheel "$wheel" --output "$package_dir/desktop-runtime"
MANA_DESKTOP_PACKAGE_RUNTIME="$package_dir/desktop-runtime" MANA_DESKTOP_PACKAGE_OUTPUT="$package_dir/desktop" npm --prefix apps/desktop run package
python scripts/release/desktop_release.py --version 0.5.0 --stage "$package_dir/desktop" --output "$package_dir/desktop-release" --runtime "$package_dir/desktop-runtime/mana-runtime.json"
python scripts/release/smoke_desktop.py --version 0.5.0 --artifacts "$package_dir/desktop-release"
```

The macOS arm64 Desktop DMG and ZIP each passed 11 packaged tests. The portable
TUI passed its extracted launcher smoke check. Both products reported the same
Core wheel SHA-256, `3522c952105b4b16abd3d006d12fd4e4aebc2c444865bccb15282ea21357a4f2`.
The focused Python pass covered 387 tests, the package version test covered six,
and the requested Desktop development checks passed type checking and all four
end-to-end tests. An instrumented API startup and both manifest projections
recorded zero MCP discoveries and zero schema materializations.

The full Python suite reported 4,224 passed and three skipped in 478 seconds.
It also reported 17 deprecation warnings. During fixture teardown, a supervisor
heartbeat reached a TaskBoard whose test database had already closed, and the
debug logger attempted to write to the closed capture stream. The suite
completed successfully. This teardown issue is outside the runtime changes.

## Local performance check

Use the same Python environment for both checkouts. The benchmark runs in fresh
child processes, isolates Mana configuration, serializes a simulated request
with two selected read tools, and dispatches a read of a temporary fixture. It
records Python allocations with `tracemalloc`. It contacts no model provider.

```sh
python scripts/benchmark_tool_runtime.py /path/to/baseline-checkout
python scripts/benchmark_tool_runtime.py .
```

Baseline `2122984f` and the candidate were measured on macOS arm64 with
Python 3.15.2 and 15 processes per checkout. The timer for registry initialization
starts after catalog construction and measures the active capability-set setup.

| Metric | Baseline median / p95 | Candidate median / p95 |
| --- | ---: | ---: |
| Cold imports, ms | 1,127 / 1,329 | 1,151 / 1,311 |
| Catalog listing, ms | 1,179 / 1,303 | 925 / 1,156 |
| Capability initialization, ms | 19.4 / 21.1 | 19.0 / 24.0 |
| First simulated request, ms | 2,322 / 2,614 | 2,109 / 2,488 |
| Manifest discovery, ms | 0.414 / 0.450 | 0.396 / 0.450 |
| Read dispatch, ms | 9.15 / 10.40 | 9.31 / 11.06 |
| Selected schema tokens | 666 / 666 | 666 / 666 |
| Peak Python allocations, MiB | 58.90 / 58.91 | 58.29 / 58.29 |

Catalog listing now loads configuration once and defers server executor
imports. The local dispatch median rose by 0.16 ms and the initialization p95
rose by 2.9 ms in this sample. These figures include tracing overhead and
describe a synthetic workflow.

## Compatibility

The public catalog formatter and existing CLI and TUI tool commands delegate
to the registry. Desktop protocol v2 adds a read-only `tools.catalog` method,
and the API exposes the same metadata at `GET /api/v1/tools` under the existing bearer-token policy.
An enabled tool in the inspector is available under current configuration.
Its invocation still requires the task's capabilities and authority.

Git aliases and legacy queue and chat arguments remain supported through
explicit projections. Host-supplied implementations can attach to an existing
definition while retaining the definition's policy. A legacy local queue can
submit against its own repository or the managed worktree recorded for its
task. Raw worker envelopes, unregistered tools without a trusted contract, and
previously approved MCP tools without a matching revision require fresh
admission.

Email, computer control, and Teach retain their domain contract factories. The
runtime adapts those contracts and the domain adapters still own their
credentials and specialized policy. The first-party API catalog shows
registered capabilities. Desktop shows external connection status and MCP tool
details after an explicit connection check. Codex continues to own its inner
tool loop.
