from __future__ import annotations

import asyncio
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from threading import Event
from typing import Any

import pytest

from mana_agent.coding.scheduler import (
    DependencyGraph,
    NativeToolWorkers,
    OperationKind,
    OperationReadCache,
    ParallelToolExecutor,
    classify_tool_operation,
    extract_target_paths,
)


def test_shared_worker_refills_while_sibling_is_pending() -> None:
    workers = NativeToolWorkers(2)
    slow_started, release_slow, fast_observed = Event(), Event(), Event()
    results = []

    def slow():
        slow_started.set()
        assert release_slow.wait(5)
        return "slow"

    def fast():
        assert slow_started.wait(5)
        return "fast"

    def collect():
        jobs = {workers.submit(operation): index for index, operation in enumerate((slow, fast))}
        for job in as_completed(jobs):
            result = (jobs[job], job.result())
            results.append(result)
            if result[1] == "fast":
                fast_observed.set()

    try:
        with ThreadPoolExecutor(max_workers=2) as coordinators:
            batch = coordinators.submit(collect)
            try:
                assert fast_observed.wait(5)
                independent = coordinators.submit(workers.run, lambda: "independent")
                assert independent.result(timeout=5) == "independent"
                assert not batch.done()
                assert workers.status()["peak"] == 2
            finally:
                release_slow.set()
            batch.result(timeout=5)
        assert results == [(1, "fast"), (0, "slow")]
        assert workers.status()["queued"] == workers.status()["active"] == 0
    finally:
        workers.shutdown()


class MockDispatcher:
    def __init__(self, execution_delays: dict[str, float] | None = None) -> None:
        self.delays = execution_delays or {}
        self.invocations: list[tuple[str, dict[str, Any]]] = []
        self.fail_tools: set[str] = set()

    def dispatch(self, tool_name: str, arguments: dict[str, Any], *, call_id="", _cached_result=None,
                 _cached_source_revision="") -> dict[str, Any]:
        if _cached_result is not None:
            return {**_cached_result, "cache_hit": True}
        self.invocations.append((tool_name, arguments))
        delay = self.delays.get(tool_name, 0.01)
        time.sleep(delay)
        if tool_name in self.fail_tools:
            return {"ok": False, "error": f"Simulated failure in {tool_name}"}
        return {"ok": True, "result": f"Executed {tool_name}", "files_changed": [arguments.get("path")] if "path" in arguments else []}


def test_rejected_inspection_preserves_ordering_and_requires_success() -> None:
    graph = DependencyGraph.build([
        {"id": "first", "name": "read_file", "args": {"path": "first.py"}},
        {"id": "rejected", "name": "repo_search", "args": {"query": "missing", "after": ["first"]}},
        {"id": "ordered", "name": "read_file", "args": {"path": "ordered.py", "after": ["rejected"]}},
        {"id": "dependent", "name": "read_file", "args": {"path": "dependent.py", "depends_on": ["rejected"]}},
    ])
    graph.nodes["rejected"].status = "rejected"
    graph.nodes["rejected"].result = {"ok": False, "executed": 0, "error_code": "SCOPED_EVIDENCE_REQUIRED"}
    dispatcher = MockDispatcher()
    events = []

    def record(event, data):
        if "call_id" in data:
            events.append((event, data["call_id"]))

    results = asyncio.run(ParallelToolExecutor(max_concurrency=2).execute_turn(graph, dispatcher, on_event=record))

    assert [args["path"] for _, args in dispatcher.invocations] == ["first.py", "ordered.py"]
    assert events.index(("tool.completed", "first")) < events.index(("tool.started", "ordered"))
    assert ("tool.started", "rejected") not in events
    assert json.loads(results["rejected"]["output"])["error_code"] == "SCOPED_EVIDENCE_REQUIRED"
    assert json.loads(results["dependent"]["output"])["error_code"] == "DEPENDENCY_FAILED"


def test_dependency_graph_independent_reads_have_no_dependencies() -> None:
    tool_calls = [
        {"id": "call_1", "name": "read_file", "arguments": {"path": "src/a.py"}},
        {"id": "call_2", "name": "read_file", "arguments": {"path": "src/b.py"}},
        {"id": "call_3", "name": "repo_search", "arguments": {"query": "auth"}},
    ]
    graph = DependencyGraph.build(tool_calls)

    assert len(graph.nodes) == 3
    assert len(graph.nodes["call_1"].dependencies) == 0
    assert len(graph.nodes["call_2"].dependencies) == 0
    assert len(graph.nodes["call_3"].dependencies) == 0


def test_dependency_graph_conflicting_writes_serialized() -> None:
    tool_calls = [
        {"id": "call_w1", "name": "write_file", "arguments": {"path": "src/main.py", "content": "v1"}},
        {"id": "call_w2", "name": "edit_file", "arguments": {"path": "src/main.py", "old_string": "v1", "new_string": "v2"}},
    ]
    graph = DependencyGraph.build(tool_calls)

    assert len(graph.nodes["call_w1"].dependencies) == 0
    assert "call_w1" in graph.nodes["call_w2"].dependencies
    assert "call_w2" in graph.nodes["call_w1"].dependents


def test_dependency_graph_disjoint_writes_parallel() -> None:
    tool_calls = [
        {"id": "call_w1", "name": "write_file", "arguments": {"path": "src/module1.py", "content": "1"}},
        {"id": "call_w2", "name": "write_file", "arguments": {"path": "src/module2.py", "content": "2"}},
    ]
    graph = DependencyGraph.build(tool_calls)

    # Disjoint paths => independent writes can run in parallel
    assert len(graph.nodes["call_w1"].dependencies) == 0
    assert len(graph.nodes["call_w2"].dependencies) == 0


def test_dependency_graph_execute_after_write() -> None:
    tool_calls = [
        {"id": "call_w", "name": "write_file", "arguments": {"path": "src/module.py", "content": "new"}},
        {"id": "call_t", "name": "verify_project", "arguments": {}},
    ]
    graph = DependencyGraph.build(tool_calls)

    assert "call_w" in graph.nodes["call_t"].dependencies


def test_parallel_executor_concurrent_execution() -> None:
    # 4 independent reads with 0.05s delay each
    dispatcher = MockDispatcher(execution_delays={"read_file": 0.05})
    executor = ParallelToolExecutor(max_concurrency=4)

    tool_calls = [
        {"id": f"call_{i}", "name": "read_file", "arguments": {"path": f"file_{i}.txt"}}
        for i in range(4)
    ]
    graph = DependencyGraph.build(tool_calls)

    observed_concurrency: list[int] = []

    def _event_handler(event_name: str, payload: dict[str, Any]) -> None:
        if event_name == "tool.started" and "active_concurrency" in payload:
            observed_concurrency.append(payload["active_concurrency"])

    t0 = time.perf_counter()
    results = asyncio.run(executor.execute_turn(graph, dispatcher, on_event=_event_handler))
    elapsed = time.perf_counter() - t0

    assert len(results) == 4
    for res in results.values():
        assert res["status"] == "completed"

    # Concurrency verification: verify multiple tasks were running concurrently
    assert any(c > 1 for c in observed_concurrency)

    # In parallel, total elapsed should not exceed serial time (with CI timing tolerance)
    assert elapsed < 0.35


def test_parallel_executor_read_caching_and_write_invalidation() -> None:
    dispatcher = MockDispatcher()
    executor = ParallelToolExecutor(max_concurrency=4, cache_enabled=True)

    # Read 1
    graph1 = DependencyGraph.build([{"id": "c1", "name": "read_file", "arguments": {"path": "cached.py"}}])
    asyncio.run(executor.execute_turn(graph1, dispatcher))
    assert len(dispatcher.invocations) == 1

    # Read 2: same path => should hit cache, not invoke dispatcher
    graph2 = DependencyGraph.build([{"id": "c2", "name": "read_file", "arguments": {"path": "cached.py"}}])
    asyncio.run(executor.execute_turn(graph2, dispatcher))
    assert len(dispatcher.invocations) == 1  # No additional dispatcher invocation

    # Write: should invalidate cached.py
    graph3 = DependencyGraph.build([{"id": "c3", "name": "write_file", "arguments": {"path": "cached.py", "content": "updated"}}])
    asyncio.run(executor.execute_turn(graph3, dispatcher))
    assert len(dispatcher.invocations) == 2

    # Read 3: after write invalidation => invokes dispatcher again
    graph4 = DependencyGraph.build([{"id": "c4", "name": "read_file", "arguments": {"path": "cached.py"}}])
    asyncio.run(executor.execute_turn(graph4, dispatcher))
    assert len(dispatcher.invocations) == 3


def test_parallel_executor_partial_failure_isolation() -> None:
    dispatcher = MockDispatcher()
    dispatcher.fail_tools.add("fail_tool")

    tool_calls = [
        {"id": "c_fail", "name": "fail_tool", "arguments": {"path": "bad.txt"}},
        {"id": "c_ok", "name": "read_file", "arguments": {"path": "good.txt"}},
        {"id": "c_child", "name": "edit_file", "arguments": {"path": "bad.txt", "old_string": "a", "new_string": "b"}},
    ]
    graph = DependencyGraph.build(tool_calls)

    results = asyncio.run(ParallelToolExecutor().execute_turn(graph, dispatcher))

    # Independent sibling c_ok must succeed
    assert results["c_ok"]["status"] == "completed"

    # c_fail must fail
    assert results["c_fail"]["status"] == "failed"

    # Downstream dependent c_child must be skipped due to upstream failure
    assert results["c_child"]["status"] == "skipped"


def test_dependency_graph_approval_request_gates_subsequent_mutations() -> None:
    tool_calls = [
        {"id": "call_appr", "name": "approval_request", "arguments": {"command": "git commit -m fix"}},
        {"id": "call_exec", "name": "run_command", "arguments": {"command": "git commit -m fix"}},
        {"id": "call_read", "name": "read_file", "arguments": {"path": "README.md"}},
    ]
    graph = DependencyGraph.build(tool_calls)

    # run_command must depend on approval_request
    assert "call_appr" in graph.nodes["call_exec"].dependencies
    assert "call_exec" in graph.nodes["call_appr"].dependents

    # read_file is read-only and does not depend on approval_request
    assert "call_appr" not in graph.nodes["call_read"].dependencies


def test_parallel_executor_approval_denied_skips_downstream_action() -> None:
    class ApprovalDispatcher:
        def __init__(self, approved: bool) -> None:
            self.approved = approved
            self.executed_tools: list[str] = []

        def dispatch(self, tool_name: str, arguments: dict[str, Any], *, call_id="", _cached_result=None) -> dict[str, Any]:
            self.executed_tools.append(tool_name)
            if tool_name == "approval_request":
                return {
                    "ok": True,
                    "approved": self.approved,
                    "status": "approved" if self.approved else "denied",
                    "message": "Approved" if self.approved else "Denied by user",
                }
            return {"ok": True, "output": "success"}

    # Case 1: Denied approval skips downstream execution
    disp_denied = ApprovalDispatcher(approved=False)
    graph1 = DependencyGraph.build([
        {"id": "appr1", "name": "approval_request", "arguments": {"command": "git commit"}},
        {"id": "exec1", "name": "run_command", "arguments": {"command": "git commit"}},
    ])
    results1 = asyncio.run(ParallelToolExecutor().execute_turn(graph1, disp_denied))
    assert results1["appr1"]["status"] == "failed"
    assert results1["exec1"]["status"] == "skipped"
    assert "run_command" not in disp_denied.executed_tools

    # Case 2: Granted approval allows downstream execution
    disp_granted = ApprovalDispatcher(approved=True)
    graph2 = DependencyGraph.build([
        {"id": "appr2", "name": "approval_request", "arguments": {"command": "git commit"}},
        {"id": "exec2", "name": "run_command", "arguments": {"command": "git commit"}},
    ])
    results2 = asyncio.run(ParallelToolExecutor().execute_turn(graph2, disp_granted))
    assert results2["appr2"]["status"] == "completed"
    assert results2["exec2"]["status"] == "completed"
    assert "run_command" in disp_granted.executed_tools


def test_effect_scopes_include_search_directories_and_renames():
    from mana_agent.multi_agent.tools.operation_policy import OperationPolicy

    policy = {
        "repo_search": OperationPolicy("read", "read_only"),
        "batch_move_files": OperationPolicy("write", "mutation"),
        "read_file": OperationPolicy("read", "read_only"),
    }
    graph = DependencyGraph.build([
        {"id": "find", "name": "repo_search", "args": {"query": "token", "paths": ["src"]}},
        {"id": "move", "name": "batch_move_files", "args": {"moves": [{"source": "src/item.py", "destination": ".tmp/item.py"}]}},
        {"id": "observe", "name": "read_file", "args": {"path": ".tmp/item.py"}},
        {"id": "unknown", "name": "read_custom_unsafe", "args": {"path": "elsewhere"}},
    ], policies=policy)
    assert graph.nodes["move"].dependencies == {"find"}
    assert graph.nodes["observe"].dependencies == {"move"}
    assert graph.nodes["unknown"].dependencies == {"find", "move", "observe"}
    assert graph.nodes["observe"].success_dependencies == set()


def test_explicit_ordering_dependency_does_not_require_success():
    dispatcher = MockDispatcher()
    dispatcher.fail_tools.add("write_file")
    graph = DependencyGraph.build([
        {"id": "edit", "name": "write_file", "args": {"path": "src/a.py"}},
        {"id": "check", "name": "verify_coding_change", "args": {}},
        {"id": "inspect", "name": "read_file", "args": {"path": "src", "after": "edit"}},
        {"id": "dependent", "name": "read_file", "args": {"path": "README.md"}, "depends_on": ["edit"]},
    ])
    results = asyncio.run(ParallelToolExecutor().execute_turn(graph, dispatcher))
    assert {key: row["status"] for key, row in results.items()} == {
        "edit": "failed", "check": "skipped", "inspect": "completed", "dependent": "skipped",
    }


@pytest.mark.parametrize(("dependency", "message"), [("other", "Unresolved"), ("b", "Cyclic")])
def test_scheduler_rejects_invalid_dependency_graph(dependency, message):
    with pytest.raises(ValueError, match=message):
        DependencyGraph.build([
            {"id": "a", "name": "read_file", "after": dependency},
            {"id": "b", "name": "read_file", "after": "a"},
        ])


@pytest.mark.parametrize("stop_reason", ["CANCELLED", "TOOL_GROUP_TIMEOUT"])
def test_executor_signals_running_thread_and_waits_before_returning(stop_reason):
    import json
    import threading

    from mana_agent.coding.scheduler import dispatch_stopping

    started, settled = threading.Event(), threading.Event()

    class Dispatcher:
        def dispatch(self, name, args, **kwargs):
            assert name == "write_file"
            started.set()
            while not dispatch_stopping():
                time.sleep(0.001)
            settled.set()
            return {"ok": True, "late": True}

    graph = DependencyGraph.build([
        {"id": "running", "name": "write_file", "args": {"path": "x.py"}},
        {"id": "pending", "name": "read_file", "args": {"path": "x.py"}},
        {"id": "queued", "name": "read_file", "args": {"path": "independent.py"}},
    ])
    async def exercise():
        cancel = asyncio.Event()
        timeout = 0.2 if stop_reason == "TOOL_GROUP_TIMEOUT" else 30
        turn = asyncio.create_task(ParallelToolExecutor(max_concurrency=1).execute_turn(
            graph, Dispatcher(), cancel_ev=cancel, timeout_seconds=timeout))
        assert await asyncio.to_thread(started.wait, 3)
        if stop_reason == "CANCELLED":
            cancel.set()
        return await asyncio.wait_for(turn, 3)

    results = asyncio.run(exercise())
    assert settled.is_set()
    assert [row["status"] for row in results.values()] == ["cancelled", "cancelled", "cancelled"]
    assert all(json.loads(row["output"])["error_code"] == stop_reason for row in results.values())
    assert json.loads(results["running"]["output"])["reconciliation_required"]
    assert not json.loads(results["pending"]["output"])["reconciliation_required"]
    assert not json.loads(results["queued"]["output"])["reconciliation_required"]


def test_typed_edges_preserve_ordering_and_success_provenance() -> None:
    graph = DependencyGraph.build([
        {"id": "edit", "name": "write_file", "args": {"path": "src/a.py"}},
        {"id": "inspect", "name": "read_file", "args": {"path": "src/a.py", "after": "edit"}},
        {"id": "need", "name": "read_file", "args": {"path": "README.md"}, "depends_on": ["edit"]},
    ])
    kinds = {(edge.predecessor, edge.successor): edge for edge in graph.edges}
    assert kinds[("edit", "inspect")].requires_success is False
    assert kinds[("edit", "need")].kind == "success"
    assert kinds[("edit", "need")].provenance == "explicit_depends_on"


def test_host_read_only_command_can_overlap_independent_reads() -> None:
    from mana_agent.multi_agent.tools.operation_policy import OperationPolicy

    policy = {
        "run_command": OperationPolicy("shell", "command"),
        "read_file": OperationPolicy("read", "read_only"),
    }
    graph = DependencyGraph.build([
        {"id": "status", "name": "run_command", "args": {"argv": ["git", "status"]}},
        {"id": "read", "name": "read_file", "args": {"path": "README.md"}},
    ], policies=policy)
    assert graph.nodes["status"].read_only_effect is True
    assert graph.nodes["status"].effect == "read_only_command"
    assert "status" not in graph.nodes["read"].dependencies


def test_unknown_shell_and_verification_remain_repository_scoped() -> None:
    from mana_agent.multi_agent.tools.operation_policy import OperationPolicy

    policy = {
        "run_command": OperationPolicy("shell", "command"),
        "write_file": OperationPolicy("write", "mutation"),
        "verify_coding_change": OperationPolicy("test", "command"),
        "read_file": OperationPolicy("read", "read_only"),
    }
    graph = DependencyGraph.build([
        {"id": "write", "name": "write_file", "args": {"path": "src/a.py", "content": "x"}},
        {"id": "shell", "name": "run_command", "args": {"command": "make all"}},
        {"id": "check", "name": "verify_coding_change", "args": {"argv": ["pytest", "-q"]}},
        {"id": "read", "name": "read_file", "args": {"path": "src/b.py"}},
    ], policies=policy)
    assert graph.nodes["shell"].target_paths == {"."}
    assert graph.nodes["check"].target_paths == {"."}
    assert "write" in graph.nodes["shell"].dependencies
    assert "shell" in graph.nodes["check"].dependencies
    assert graph.nodes["check"].success_dependencies


def test_parent_child_and_case_alias_paths_conflict() -> None:
    graph = DependencyGraph.build([
        {"id": "dir", "name": "write_file", "args": {"path": "Src/App.py", "content": "a"}},
        {"id": "file", "name": "write_file", "args": {"path": "src/app.py", "content": "b"}},
        {"id": "child", "name": "read_file", "args": {"path": "src/pkg/mod.py"}},
        {"id": "parent", "name": "write_file", "args": {"path": "src/pkg", "content": "c"}},
    ])
    assert "dir" in graph.nodes["file"].dependencies
    assert "child" in graph.nodes["parent"].dependencies or "parent" in graph.nodes["child"].dependencies


def test_local_repair_preserves_unaffected_completed_work() -> None:
    graph = DependencyGraph.build([
        {"id": "a", "name": "read_file", "args": {"path": "a.py"}},
        {"id": "b", "name": "write_file", "args": {"path": "b.py", "content": "1"}},
        {"id": "c", "name": "read_file", "args": {"path": "c.py"}},
        {"id": "d", "name": "write_file", "args": {"path": "b.py", "content": "2"}},
    ])
    graph.nodes["a"].status = "completed"
    graph.nodes["b"].status = "failed"
    graph.nodes["c"].status = "completed"
    report = graph.repair(failed="b", supersede_pending=True)
    assert "a" in report["preserved"]
    assert "c" in report["preserved"]
    assert "d" in report["affected"]
    assert graph.nodes["d"].status == "superseded"
    assert graph.nodes["a"].status == "completed"


@pytest.mark.parametrize("changed", [None, "operation", "revision", "workspace", "authority", "dependency"])
def test_ledger_reuses_current_completed_receipt(changed) -> None:
    from mana_agent.coding.programmatic import operation_fingerprint
    from mana_agent.coding.scheduler import SchedulingLedger

    ledger = SchedulingLedger()
    ledger.bind(workspace_id="workspace", authority_id="owner")
    args = {"path": "a.py"}
    original = DependencyGraph.build([{"id": "original", "name": "read_file", "args": args}])
    original.nodes["original"].status = "completed"
    original.nodes["original"].result = {"ok": True, "content": "cached"}
    ledger.record(original.nodes["original"], fingerprint=operation_fingerprint("read_file", args),
                  source_revision="rev1")
    ledger = SchedulingLedger.restore(ledger.checkpoint())
    ledger.bind(workspace_id="other" if changed == "workspace" else "workspace",
                authority_id="other" if changed == "authority" else "owner")
    if changed == "operation":
        args = {**args, "start_line": 2}
    operations = [{"id": "r1", "name": "read_file", "args": args}]
    if changed == "dependency":
        operations[0]["depends_on"] = ["r2"]
        operations.append({"id": "r2", "name": "read_file", "args": {"path": "b.py"}})
    resumed = DependencyGraph.build(operations)
    dispatcher = MockDispatcher()
    results = asyncio.run(ParallelToolExecutor().execute_turn(
        resumed, dispatcher, ledger=ledger, fingerprints={"r1": operation_fingerprint("read_file", args)},
        source_revision=lambda node: "rev2" if changed == "revision" else "rev1",
    ))
    assert results["r1"]["status"] == "completed"
    assert resumed.nodes["r1"].reused == (changed is None)
    assert ("read_file", args) in dispatcher.invocations if changed else not dispatcher.invocations


def test_cache_identity_and_capacity_bounds() -> None:
    cache = OperationReadCache(ttl_seconds=300, max_entries=2, workspace_id="ws-a", task_id="task-a")
    cache.put("read_file", {"path": "a.py"}, {"ok": True, "n": 1}, {"a.py"})
    cache.put("read_file", {"path": "b.py"}, {"ok": True, "n": 2}, {"b.py"})
    cache.put("read_file", {"path": "c.py"}, {"ok": True, "n": 3}, {"c.py"})
    assert cache.get("read_file", {"path": "a.py"}) is None
    cache.bind(workspace_id="ws-b", task_id="task-a")
    assert cache.get("read_file", {"path": "c.py"}) is None


def test_recovery_evidence_keeps_versioned_ranges_past_cache_ttl(monkeypatch) -> None:
    now = 0
    monkeypatch.setattr("mana_agent.coding.scheduler.time.time", lambda: now)
    cache = OperationReadCache(ttl_seconds=1, workspace_id="ws-a", task_id="task-a")
    path = {"path": "a.py"}
    cache.put("read_file", path, {"ok": True}, {"a.py"})
    cache.put("source_snapshot", path, {"ok": True}, {"a.py"})
    cache.remember_source({"ok": True, "content": "value = 1\n",
                           "source_evidence": {**path, "sha256": "0" * 64, "start_line": 1, "end_line": 1}})

    now = 2
    assert cache.get("read_file", path) is None
    assert cache.get("source_snapshot", path)
    assert cache.source_ranges("a.py")[0]["content"] == "value = 1\n"
    cache.invalidate_paths({"a.py"})
    assert cache.get("source_snapshot", path) is None
    assert not cache.source_ranges("a.py")


def test_critical_path_ready_policy_prefers_longer_chain() -> None:
    dispatcher = MockDispatcher(execution_delays={"read_file": 0.01, "write_file": 0.01})
    graph = DependencyGraph.build([
        {"id": "short", "name": "read_file", "args": {"path": "short.py"}},
        {"id": "long1", "name": "write_file", "args": {"path": "chain.py", "content": "1"}},
        {"id": "long2", "name": "write_file", "args": {"path": "chain.py", "content": "2"}},
    ])
    started: list[str] = []

    def _event(name: str, payload: dict[str, Any]) -> None:
        if name == "tool.started":
            started.append(payload["call_id"])

    asyncio.run(ParallelToolExecutor(max_concurrency=1, ready_policy="critical_path").execute_turn(
        graph, dispatcher, on_event=_event, ready_policy="critical_path",
    ))
    assert started[0] == "long1"
    fifo_started: list[str] = []

    def _fifo(name: str, payload: dict[str, Any]) -> None:
        if name == "tool.started":
            fifo_started.append(payload["call_id"])

    asyncio.run(ParallelToolExecutor(max_concurrency=1, ready_policy="fifo").execute_turn(
        DependencyGraph.build([
            {"id": "short", "name": "read_file", "args": {"path": "short.py"}},
            {"id": "long1", "name": "write_file", "args": {"path": "chain.py", "content": "1"}},
            {"id": "long2", "name": "write_file", "args": {"path": "chain.py", "content": "2"}},
        ]),
        dispatcher, on_event=_fifo, ready_policy="fifo",
    ))
    assert fifo_started[0] == "short"


def test_scheduling_telemetry_projection_omits_arguments() -> None:
    from mana_agent.observability.events import EventType, project_event

    event = project_event("scheduling.graph", {
        "task_id": "task1",
        "operation_id": "task1:schedule:1",
        "status": "completed",
        "scheduling": {"node_count": 3, "dependency_count": 2, "ready_policy": "critical_path", "reused_count": 1},
        "arguments": {"path": "secret.py"},
    })
    assert event is not None
    assert event.event_type == EventType.SCHEDULING_GRAPH
    assert event.scheduling["node_count"] == 3
    assert "secret.py" not in json.dumps(event.model_dump(mode="json"))

