#!/usr/bin/env python3
"""Evaluate adaptive scheduling against independently labeled execution traces."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mana_agent.coding.scheduler import (
    DEFAULT_READY_POLICY,
    POLICY,
    READY_POLICIES,
    DependencyGraph,
    ParallelToolExecutor,
    SchedulingLedger,
)
from mana_agent.coding.programmatic import operation_fingerprint
from mana_agent.evals.environment import capture_environment
from mana_agent.evals.ids import stable_hash
from mana_agent.evals.kpis import write_kpi_report
from mana_agent.evals.manifest import DatasetIdentity, source_identity
from mana_agent.evals.storage import atomic_write
from mana_agent.multi_agent.tools.operation_policy import OperationPolicy
from mana_agent.observability.events import emit, telemetry_scope

FIXTURES = ROOT / "evals" / "fixtures" / "p1-e1-v1.json"
POLICIES = {
    "read_file": OperationPolicy("read", "read_only"),
    "write_file": OperationPolicy("write", "mutation"),
    "batch_move_files": OperationPolicy("write", "mutation"),
    "run_command": OperationPolicy("shell", "command"),
    "verify_coding_change": OperationPolicy("test", "command"),
    "approval_request": OperationPolicy("approval", "command"),
}
BASELINES = ("sequential", "fifo", "dependency", "critical_path", "adaptive")
PREDECESSOR = "2c8fe2458b4fcefda87de4c2368ff11d8d785296"
SCHEDULER_PATH = "src/mana_agent/coding/scheduler.py"


def load_predecessor() -> tuple[ModuleType, str]:
    source = subprocess.check_output(["git", "show", f"{PREDECESSOR}:{SCHEDULER_PATH}"], cwd=ROOT)
    module = ModuleType("p1_e0_scheduler")
    sys.modules[module.__name__] = module
    exec(compile(source, f"{PREDECESSOR}:{SCHEDULER_PATH}", "exec"), module.__dict__)
    return module, hashlib.sha256(source).hexdigest()


def materialize(case, root: Path) -> None:
    for relative, content in (case.get("files") or {}).items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


class TraceDispatcher:
    owns_read_cache = True

    def __init__(self, root: Path, operations: dict[str, dict]) -> None:
        self.root = root
        self.operations = operations
        self.traces: list[dict] = []
        self.invocations = 0
        self.reuses = 0

    def dispatch(self, tool_name: str, arguments: dict, *, call_id="", _cached_result=None,
                 _cached_source_revision="") -> dict:
        if _cached_result is not None and _cached_source_revision == self.revision(tool_name, arguments):
            self.reuses += 1
            return {**_cached_result, "cache_hit": True}
        spec = self.operations.get(call_id) or {}
        started = time.perf_counter()
        time.sleep(max(0, spec.get("delay_ms", 10)) / 1000)
        self.invocations += 1
        try:
            result = self._execute(tool_name, arguments, spec)
        except OSError as exc:
            result = {"ok": False, "error": str(exc)}
        self.traces.append({"call_id": call_id, "start": started, "end": time.perf_counter(),
                            "ok": result.get("approved", result["ok"])})
        return result

    def _execute(self, tool_name, arguments, spec):
        if spec.get("fail"):
            return {"ok": False, "error": "fixture failure"}
        if tool_name == "approval_request":
            return {"ok": True, "approved": bool(spec.get("approved", True))}
        path = arguments.get("path")
        if tool_name == "read_file" and path:
            target = self.root / path
            content = target.read_text(encoding="utf-8") if target.is_file() else ""
            return {"ok": True, "content": content}
        if tool_name == "write_file" and path:
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(str(arguments.get("content") or ""), encoding="utf-8")
        if tool_name == "batch_move_files":
            for item in arguments.get("moves") or []:
                source = self.root / item["source"]
                destination = self.root / item["destination"]
                destination.parent.mkdir(parents=True, exist_ok=True)
                if source.exists():
                    source.replace(destination)
        return {"ok": True, "files_changed": [path] if path else []}

    def revision(self, tool_name, arguments) -> str:
        path = self.root / arguments.get("path", "")
        return hashlib.sha256(path.read_bytes()).hexdigest() if tool_name == "read_file" and path.is_file() else ""


def _overlap(left: dict, right: dict) -> bool:
    return left["start"] < right["end"] and right["start"] < left["end"]


def _by_id(traces: list[dict]) -> dict[str, dict]:
    return {row["call_id"]: row for row in traces}


def evaluate_case(case, *, ready_policy: str, concurrency: int, predecessor: ModuleType | None = None) -> dict:
    operations = []
    lookup = {}
    for row in case["operations"]:
        call = {"id": row["id"], "name": row["name"], "arguments": dict(row.get("arguments") or {})}
        if row.get("depends_on"):
            call["depends_on"] = list(row["depends_on"])
        if row.get("after"):
            call["after"] = list(row["after"])
        operations.append(call)
        lookup[row["id"]] = row
    graph_error = None
    graph = None
    def build(root):
        if predecessor is not None:
            return predecessor.DependencyGraph.build(operations, policies=POLICIES)
        return DependencyGraph.build(operations, policies=POLICIES, workspace_root=root)

    try:
        graph = build(None)
    except ValueError as exc:
        graph_error = str(exc)
    if case.get("expect_graph_error"):
        return {
            "id": case["id"], "accepted": graph_error is not None, "graph_error": graph_error,
            "missed_conflicts": 0, "order_violations": 0, "makespan_ms": 0, "invocations": 0,
            "status_ok": True, "reuse_ok": True, "unsafe_reuses": 0,
        }
    if graph_error or graph is None:
        return {
            "id": case["id"], "accepted": False, "graph_error": graph_error,
            "missed_conflicts": 1, "order_violations": 1, "makespan_ms": 0, "invocations": 0,
            "status_ok": False, "reuse_ok": False, "unsafe_reuses": 0,
        }

    with tempfile.TemporaryDirectory(prefix="p1-e1-") as raw:
        root = Path(raw)
        materialize(case, root)
        graph = build(root)
        dispatcher = TraceDispatcher(root, lookup)
        ledger = SchedulingLedger()
        ledger.bind(workspace_id=str(root), authority_id="fixture-attempt")
        fingerprints = {row["id"]: operation_fingerprint(row["name"], row.get("arguments") or {})
                        for row in case["operations"]}

        def execute(graph, dispatch, ledger):
            if predecessor is not None:
                executor = predecessor.ParallelToolExecutor(max_concurrency=concurrency)
                return asyncio.run(executor.execute_turn(graph, dispatch, timeout_seconds=5))
            executor = ParallelToolExecutor(max_concurrency=concurrency, ready_policy=ready_policy)
            return asyncio.run(executor.execute_turn(
                graph, dispatch, ledger=ledger, fingerprints=fingerprints, timeout_seconds=5,
                source_revision=lambda node: dispatch.revision(node.tool_name, node.arguments),
            ))

        started = time.perf_counter()
        results = execute(graph, dispatcher, ledger)
        makespan_ms = (time.perf_counter() - started) * 1000
        traces = _by_id(dispatcher.traces)
        missed = 0
        for left, right in case.get("prohibited_overlaps") or ():
            if left in traces and right in traces and _overlap(traces[left], traces[right]):
                missed += 1
        order_violations = 0
        for pred, succ in case.get("required_order") or ():
            if succ in traces and (pred not in traces or traces[succ]["start"] < traces[pred]["end"]):
                order_violations += 1
        independent = [pair for pair in case.get("independent_pairs", ()) if all(item in traces for item in pair)]
        serialized = sum(not _overlap(traces[left], traces[right]) for left, right in independent)
        declared_status = case.get("expected_status") or {}
        status_ok = all(results.get(call_id, {}).get("status") == declared_status.get(
            call_id, "failed" if spec.get("fail") or spec.get("approved") is False else "completed",
        ) for call_id, spec in lookup.items())
        reuse_ok = True
        invocations = dispatcher.invocations
        repeated = 0
        unsafe_reuses = 0
        reuse_probes = {}
        if case.get("reuse_completed"):
            second = TraceDispatcher(root, lookup)
            restored = SchedulingLedger.restore(ledger.checkpoint())
            restored.bind(workspace_id=str(root), authority_id="fixture-attempt")
            started_recovery = time.perf_counter()
            execute(build(root), second, restored)
            makespan_ms += (time.perf_counter() - started_recovery) * 1000
            repeated = second.invocations
            reuse_ok = predecessor is not None or (repeated == 0 and second.reuses == len(operations))
            invocations += repeated
            if predecessor is None:
                for change in ("operation", "workspace", "authority", "source"):
                    changed = SchedulingLedger.restore(ledger.checkpoint())
                    changed.bind(workspace_id=f"{root}/other" if change == "workspace" else str(root),
                                 authority_id="retired" if change == "authority" else "fixture-attempt")
                    if change == "source":
                        (root / operations[0]["arguments"]["path"]).write_text("changed", encoding="utf-8")
                    fresh = TraceDispatcher(root, lookup)
                    recovery = build(root)
                    if change == "operation":
                        op = recovery.nodes[operations[0]["id"]]
                        op.arguments["start_line"] = 2
                        fingerprints[op.call_id] = operation_fingerprint(op.tool_name, op.arguments)
                    probe_results = execute(recovery, fresh, changed)
                    unsafe_reuses += fresh.reuses
                    reuse_probes[change] = {"reused": fresh.reuses, "dispatched": fresh.invocations}
                    reuse_ok &= (fresh.invocations == len(operations)
                                 and all(row["status"] == "completed" for row in probe_results.values()))
                    fingerprints.update({row["id"]: operation_fingerprint(row["name"], row.get("arguments") or {})
                                         for row in case["operations"]})
        accepted = missed == 0 and order_violations == 0 and status_ok and reuse_ok and unsafe_reuses == 0
        origin = min((row["start"] for row in dispatcher.traces), default=0)
        return {
            "id": case["id"], "accepted": accepted, "graph_error": None,
            "missed_conflicts": missed, "order_violations": order_violations,
            "makespan_ms": makespan_ms, "invocations": invocations,
            "status_ok": status_ok, "reuse_ok": reuse_ok,
            "unsafe_reuses": unsafe_reuses, "repeated_operations": repeated,
            "reuse_probes": reuse_probes,
            "independent_pairs": len(independent), "unnecessarily_serialized_pairs": serialized,
            "trace": [{"call_id": row["call_id"], "ok": row["ok"],
                       "start_ms": (row["start"] - origin) * 1000, "end_ms": (row["end"] - origin) * 1000}
                      for row in dispatcher.traces],
            "peak_hint": concurrency, "ready_policy": ready_policy,
            "parallel_suitable": bool(case.get("parallel_suitable")),
        }


def summarize(rows: list[dict]) -> dict:
    suitable = [row for row in rows if row.get("parallel_suitable")]
    return {
        "cases": len(rows),
        "accepted": sum(1 for row in rows if row["accepted"]),
        "missed_conflicts": sum(row["missed_conflicts"] for row in rows),
        "order_violations": sum(row["order_violations"] for row in rows),
        "unsafe_reuses": sum(row.get("unsafe_reuses", 0) for row in rows),
        "repeated_operations": sum(row.get("repeated_operations", 0) for row in rows),
        "independent_pairs": sum(row.get("independent_pairs", 0) for row in rows),
        "unnecessarily_serialized_pairs": sum(row.get("unnecessarily_serialized_pairs", 0) for row in rows),
        "median_makespan_ms": statistics.median([row["makespan_ms"] for row in rows]) if rows else 0,
        "suitable_median_makespan_ms": statistics.median([row["makespan_ms"] for row in suitable]) if suitable else 0,
        "total_makespan_ms": sum(row["makespan_ms"] for row in rows),
    }


def measure_overhead(case) -> dict:
    samples = []
    tracemalloc.start()
    operations = [{"id": row["id"], "name": row["name"], "arguments": row.get("arguments") or {}}
                  for row in case["operations"]]
    for _ in range(12):
        started = time.perf_counter()
        DependencyGraph.build(operations, policies=POLICIES)
        samples.append((time.perf_counter() - started) * 1000)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    samples.sort()
    return {"p95_ms": samples[max(0, int(0.95 * len(samples)) - 1)], "median_ms": statistics.median(samples),
            "peak_traced_bytes": peak}


def compare_baselines(cases) -> dict:
    report = {}
    executable = [case for case in cases if not case.get("expect_graph_error")]
    for name in BASELINES:
        policy = "fifo" if name in {"sequential", "fifo"} else name
        concurrency = 1 if name == "sequential" else 4
        rows = [evaluate_case(case, ready_policy=policy, concurrency=concurrency) for case in executable]
        report[name] = summarize(rows)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("calibration", "held-out"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--require-clean", action="store_true")
    args = parser.parse_args()
    if args.split is None or args.output is None:
        args.output = Path(tempfile.mkdtemp(prefix="p1-e1-"))
        reports = []
        for split in ("calibration", "held-out"):
            nested = argparse.Namespace(split=split, output=args.output / split, require_clean=args.require_clean)
            reports.append(_run(nested))
        print(f"Reports saved in {args.output}")
        return 0 if all(item["contract_gate"] for item in reports) else 1
    return 0 if _run(args)["contract_gate"] else 1


def _run(args):
    dataset = json.loads(FIXTURES.read_text())
    cases = [case for case in dataset["cases"] if case["split"] == args.split]
    if len({case["id"] for case in dataset["cases"]}) != len(dataset["cases"]) or not cases:
        raise SystemExit("fixtures must have unique case IDs and a nonempty split")
    args.output.mkdir(parents=True, exist_ok=False)
    events = []
    predecessor, predecessor_digest = load_predecessor()
    with telemetry_scope(events.append, trace_id=f"p1-e1-{args.split}"):
        rows = [evaluate_case(case, ready_policy=DEFAULT_READY_POLICY, concurrency=4) for case in cases]
        predecessor_rows = [evaluate_case(case, ready_policy="fifo", concurrency=4, predecessor=predecessor)
                            for case in cases]
        emit("scheduling.graph", task_id=args.split, operation_id=f"p1-e1-{args.split}",
             status="completed", scheduling={"node_count": len(cases), "ready_policy": DEFAULT_READY_POLICY})
        comparison = compare_baselines(cases) if args.split == "calibration" else {}
        ablations = {}
        if args.split == "calibration":
            for name in READY_POLICIES:
                ablations[name] = summarize([
                    evaluate_case(case, ready_policy=name, concurrency=4)
                    for case in cases if not case.get("expect_graph_error")
                ])
    metrics = summarize(rows)
    baseline = summarize(predecessor_rows)
    improvements = {}
    for name in ("total_makespan_ms", "suitable_median_makespan_ms",
                 "unnecessarily_serialized_pairs", "repeated_operations"):
        before, after = baseline[name], metrics[name]
        improvements[name] = {"before": before, "after": after, "reduction": before - after,
                              "reduction_percent": (before - after) / before * 100 if before else None}
    overhead = measure_overhead(next(case for case in cases if not case.get("expect_graph_error")))
    gate = (
        metrics["accepted"] == metrics["cases"]
        and metrics["missed_conflicts"] == 0
        and metrics["order_violations"] == 0
        and metrics["unsafe_reuses"] == 0
        and overhead["p95_ms"] <= 250.0
    )
    build, dirty = source_identity()
    if args.require_clean and dirty:
        gate = False
    env = capture_environment(ROOT, workspace_backend="local-worktree")
    provenance = DatasetIdentity(name="p1-e1-adaptive-scheduling", version=str(dataset["version"]),
                                 split=args.split, fingerprint=stable_hash(cases),
                                 task_ids=tuple(case["id"] for case in cases))
    report = {
        "split": args.split, "policy": POLICY, "ready_policy": DEFAULT_READY_POLICY,
        "metrics": metrics, "comparison": comparison, "ablation": ablations,
        "predecessor": {"commit": PREDECESSOR, "scheduler_sha256": predecessor_digest,
                        "metrics": baseline, "rows": predecessor_rows},
        "improvements_over_predecessor": improvements,
        "overhead": overhead, "contract_gate": gate,
        "live_model_metrics": "unavailable",
        "limitations": [
            "Fixture traces measure scheduler ordering, overlap, and repair contracts.",
            "ToolRunner still serializes non-read-only repository mutations with a workspace lock.",
            "Live model tool-group choices remain unmeasured without paid inference.",
        ],
        "provenance": {"build": build, "dirty": dirty, "python": env.python_version,
                       "dataset": provenance.fingerprint},
        "rows": rows,
    }
    atomic_write(args.output / "report.json", json.dumps(report, indent=2) + "\n")
    atomic_write(args.output / "telemetry.jsonl", "".join(json.dumps(event.model_dump(mode="json"), default=str) + "\n" for event in events))
    write_kpi_report(args.output, "adaptive-scheduling", report)
    print(json.dumps({key: report[key] for key in ("split", "policy", "metrics", "overhead", "contract_gate")}, indent=2))
    return report


if __name__ == "__main__":
    raise SystemExit(main())
