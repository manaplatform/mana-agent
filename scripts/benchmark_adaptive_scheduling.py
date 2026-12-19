#!/usr/bin/env python3
"""Evaluate adaptive scheduling against independently labeled execution traces."""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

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


def materialize(case, root: Path) -> None:
    for relative, content in (case.get("files") or {}).items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


class TraceDispatcher:
    def __init__(self, root: Path, operations: dict[str, dict]) -> None:
        self.root = root
        self.operations = operations
        self.traces: list[dict] = []
        self.invocations = 0

    def dispatch(self, tool_name: str, arguments: dict, *, call_id="", _cached_result=None) -> dict:
        spec = self.operations.get(call_id) or {}
        started = time.perf_counter()
        time.sleep(max(0, spec.get("delay_ms", 10)) / 1000)
        self.invocations += 1
        if spec.get("fail"):
            ended = time.perf_counter()
            self.traces.append({"call_id": call_id, "start": started, "end": ended, "ok": False})
            return {"ok": False, "error": "fixture failure"}
        if tool_name == "approval_request":
            ended = time.perf_counter()
            approved = bool(spec.get("approved", True))
            self.traces.append({"call_id": call_id, "start": started, "end": ended, "ok": approved})
            return {"ok": True, "approved": approved}
        path = arguments.get("path")
        if tool_name == "read_file" and path:
            target = self.root / path
            content = target.read_text(encoding="utf-8") if target.is_file() else ""
            ended = time.perf_counter()
            self.traces.append({"call_id": call_id, "start": started, "end": ended, "ok": True})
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
        ended = time.perf_counter()
        self.traces.append({"call_id": call_id, "start": started, "end": ended, "ok": True})
        return {"ok": True, "files_changed": [path] if path else []}


def _overlap(left: dict, right: dict) -> bool:
    return left["start"] < right["end"] and right["start"] < left["end"]


def _by_id(traces: list[dict]) -> dict[str, dict]:
    return {row["call_id"]: row for row in traces}


def evaluate_case(case, *, ready_policy: str, concurrency: int) -> dict:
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
    try:
        graph = DependencyGraph.build(operations, policies=POLICIES)
    except ValueError as exc:
        graph_error = str(exc)
    if case.get("expect_graph_error"):
        return {
            "id": case["id"], "accepted": graph_error is not None, "graph_error": graph_error,
            "missed_conflicts": 0, "order_violations": 0, "makespan_ms": 0, "invocations": 0,
            "status_ok": True, "reuse_ok": True,
        }
    if graph_error or graph is None:
        return {
            "id": case["id"], "accepted": False, "graph_error": graph_error,
            "missed_conflicts": 1, "order_violations": 1, "makespan_ms": 0, "invocations": 0,
            "status_ok": False, "reuse_ok": False,
        }

    with tempfile.TemporaryDirectory(prefix="p1-e1-") as raw:
        root = Path(raw)
        materialize(case, root)
        dispatcher = TraceDispatcher(root, lookup)
        ledger = SchedulingLedger(source_revision="fixture")
        fingerprints = {row["id"]: row["id"] for row in case["operations"]}
        started = time.perf_counter()
        results = asyncio.run(ParallelToolExecutor(max_concurrency=concurrency, ready_policy=ready_policy).execute_turn(
            graph, dispatcher, ledger=ledger, fingerprints=fingerprints, ready_policy=ready_policy, timeout_seconds=5,
        ))
        makespan_ms = (time.perf_counter() - started) * 1000
        traces = _by_id(dispatcher.traces)
        missed = 0
        for left, right in case.get("prohibited_overlaps") or ():
            if left in traces and right in traces and _overlap(traces[left], traces[right]):
                missed += 1
        order_violations = 0
        for pred, succ in case.get("required_order") or ():
            if pred in traces and succ in traces and traces[succ]["start"] + 1e-6 < traces[pred]["end"]:
                order_violations += 1
        status_ok = True
        for call_id, expected in (case.get("expected_status") or {}).items():
            status_ok = status_ok and results.get(call_id, {}).get("status") == expected
        reuse_ok = True
        invocations = dispatcher.invocations
        if case.get("reuse_completed"):
            resumed = DependencyGraph.build(operations, policies=POLICIES)
            second = TraceDispatcher(root, lookup)
            asyncio.run(ParallelToolExecutor(max_concurrency=concurrency, ready_policy=ready_policy).execute_turn(
                resumed, second, ledger=ledger, fingerprints=fingerprints, timeout_seconds=5,
            ))
            reuse_ok = second.invocations == 0
            invocations += second.invocations
        accepted = missed == 0 and order_violations == 0 and status_ok and reuse_ok
        return {
            "id": case["id"], "accepted": accepted, "graph_error": None,
            "missed_conflicts": missed, "order_violations": order_violations,
            "makespan_ms": makespan_ms, "invocations": invocations,
            "status_ok": status_ok, "reuse_ok": reuse_ok,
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
        "median_makespan_ms": statistics.median([row["makespan_ms"] for row in rows]) if rows else 0,
        "suitable_median_makespan_ms": statistics.median([row["makespan_ms"] for row in suitable]) if suitable else 0,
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
        print(json.dumps({"policy": POLICY, "splits": reports}, indent=2))
        return 0 if all(item["contract_gate"] for item in reports) else 1
    return 0 if _run(args)["contract_gate"] else 1


def _run(args):
    dataset = json.loads(FIXTURES.read_text())
    cases = [case for case in dataset["cases"] if case["split"] == args.split]
    if len({case["id"] for case in dataset["cases"]}) != len(dataset["cases"]) or not cases:
        raise SystemExit("fixtures must have unique case IDs and a nonempty split")
    args.output.mkdir(parents=True, exist_ok=False)
    events = []
    with telemetry_scope(events.append, trace_id=f"p1-e1-{args.split}"):
        rows = [evaluate_case(case, ready_policy=DEFAULT_READY_POLICY, concurrency=4) for case in cases]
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
    overhead = measure_overhead(next(case for case in cases if not case.get("expect_graph_error")))
    gate = (
        metrics["accepted"] == metrics["cases"]
        and metrics["missed_conflicts"] == 0
        and metrics["order_violations"] == 0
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
