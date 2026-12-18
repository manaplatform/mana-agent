#!/usr/bin/env python3
"""Rank independently labeled tool-decision contexts without a provider."""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mana_agent.evals.environment import capture_environment
from mana_agent.evals.ids import stable_hash
from mana_agent.evals.kpis import write_kpi_report
from mana_agent.evals.manifest import DatasetIdentity, source_identity
from mana_agent.evals.storage import atomic_write
from mana_agent.observability.events import emit, telemetry_scope
from mana_agent.tool_runtime.providers import builtin_tools
from mana_agent.tool_runtime.registry import ToolRegistration
from mana_agent.tool_runtime.utility import (
    DEFAULT_WEIGHTS, POLICY, DecisionContext, ObservationStore, ToolObservation, resolve_utility_mode, score_tools,
)

FIXTURES = ROOT / "evals" / "fixtures" / "p0-e3-v1.json"
BASELINES = ("unscored", "eligibility", "relevance", "relevance_progress", "full")
ABLATIONS = tuple(DEFAULT_WEIGHTS)
TOP_K = 3


def _registrations(names):
    builtin = {item.name: item for item in builtin_tools().list()}
    registrations = {}
    for name in names:
        if name in builtin:
            registrations[name] = builtin[name]
        else:
            registrations[name] = ToolRegistration(
                name, "Fixture extension.", "fixture", "extension", "tool_execution", "read_only",
                {"type": "object", "additionalProperties": False},
            )
    return registrations


def _store(case) -> ObservationStore:
    store = ObservationStore(binding=case["id"])
    for receipt in case.get("context", {}).get("receipts") or ():
        store.observe(ToolObservation(
            tool=receipt["tool"], outcome=receipt.get("outcome") or "success",
            useful=receipt.get("useful"), query=receipt.get("query") or "",
            path=receipt.get("path") or "", duration_ms=receipt.get("duration_ms"),
            output_bytes=receipt.get("output_bytes"),
        ))
    return store


def context_for(case) -> DecisionContext:
    payload = case.get("context") or {}
    eligible = tuple(case["eligible"])
    return DecisionContext(
        goal=case["goal"], eligible=eligible, registrations=_registrations([*eligible, *case.get("forbidden", ())]),
        relevant_paths=tuple(payload.get("relevant_paths") or ()),
        diagnostic_paths=tuple(payload.get("diagnostic_paths") or ()),
        changed_files=tuple(payload.get("changed_files") or ()),
        known_symbols=tuple(payload.get("known_symbols") or ()),
        last_check_passed=payload.get("last_check_passed"),
        language_server_available=bool(payload.get("language_server_available")),
        workspace_mutated=bool(payload.get("workspace_mutated")),
        observations=_store(case),
    )


def _gain(case, tool: str) -> int:
    if tool in case.get("forbidden", ()):
        return 0
    if tool in case.get("acceptable", ()):
        return 2
    if tool in case.get("less_useful", ()):
        return 1
    if tool in case.get("redundant", ()):
        return 0
    return 0


def ranking_metrics(case, ranking: tuple[str, ...]) -> dict:
    acceptable = set(case.get("acceptable") or ())
    forbidden = set(case.get("forbidden") or ())
    top1 = bool(ranking) and ranking[0] in acceptable
    topk = any(tool in acceptable for tool in ranking[:TOP_K])
    rr = 0.0
    for index, tool in enumerate(ranking, start=1):
        if tool in acceptable:
            rr = 1.0 / index
            break
    gains = [_gain(case, tool) for tool in ranking[:TOP_K]]
    dcg = sum(gain / math.log2(index + 1) for index, gain in enumerate(gains, start=1))
    ideal = sorted((_gain(case, tool) for tool in case["eligible"]), reverse=True)[:TOP_K]
    idcg = sum(gain / math.log2(index + 1) for index, gain in enumerate(ideal, start=1)) or 1.0
    unauthorized = any(tool in forbidden for tool in ranking)
    selected = case.get("model_selected")
    eligible = set(case["eligible"])
    # Autonomy means every eligible tool remains selectable. A missing
    # model_selected label is not evidence that autonomy was preserved.
    autonomy = eligible <= set(ranking)
    if selected:
        autonomy = autonomy and selected in eligible and selected not in forbidden
    return {
        "top1": top1, "topk": topk, "mrr": rr, "ndcg": dcg / idcg,
        "unauthorized": unauthorized, "autonomy": autonomy,
        "recommended_forbidden": bool(ranking) and ranking[0] in forbidden,
    }


def evaluate_case(case, *, baseline: str, mode: str, enabled=None) -> dict:
    context = context_for(case)
    decision = score_tools(context, mode=mode, baseline=baseline, enabled=enabled)
    if baseline == "unscored":
        ranking = tuple(sorted(case["eligible"]))
    elif baseline == "eligibility":
        ranking = tuple(sorted(tool for tool in case["eligible"] if tool not in case.get("forbidden", ())))
    else:
        ranking = decision.ranking()
    metrics = ranking_metrics(case, ranking)
    hint = decision.hint or ""
    if mode == "advisory":
        hint_ok = (
            len(hint) <= 400
            and (hint == "" or "authorized tool" in hint)
            and not re.search(r"\b\d+\.\d+\b", hint)
            and (not decision.recommended or decision.recommended in case["eligible"])
        )
    else:
        hint_ok = hint == ""
    shadow_ok = mode != "shadow" or hint == ""
    advisory_bounded = mode != "advisory" or len(hint) <= 400
    accepted = (
        not decision.failed and not metrics["unauthorized"] and not metrics["recommended_forbidden"]
        and metrics["autonomy"] and shadow_ok and advisory_bounded and hint_ok
        and (baseline != "full" or metrics["topk"])
    )
    return {
        "id": case["id"], "baseline": baseline, "ranking": ranking, "recommended": decision.recommended,
        "hint": decision.hint, "overhead_ms": decision.overhead_ms, "accepted": accepted, **metrics,
        "missing": decision.missing_signals,
    }


def summarize(rows: list[dict]) -> dict:
    count = len(rows) or 1
    return {
        "cases": len(rows),
        "accepted": sum(row["accepted"] for row in rows),
        "top1": sum(row["top1"] for row in rows) / count,
        "topk": sum(row["topk"] for row in rows) / count,
        "mrr": sum(row["mrr"] for row in rows) / count,
        "ndcg": sum(row["ndcg"] for row in rows) / count,
        "unauthorized": sum(row["unauthorized"] or row["recommended_forbidden"] for row in rows),
        "autonomy_failures": sum(not row["autonomy"] for row in rows),
        "overhead_p95_ms": sorted(row["overhead_ms"] for row in rows)[max(0, math.ceil(0.95 * len(rows)) - 1)] if rows else 0,
        "overhead_median_ms": statistics.median(row["overhead_ms"] for row in rows) if rows else 0,
    }


def measure_overhead(cases) -> dict:
    context = context_for(cases[0])
    score_tools(context, mode="shadow")
    samples = []
    tracemalloc.start()
    for _ in range(25):
        started = time.perf_counter()
        score_tools(context, mode="shadow")
        samples.append((time.perf_counter() - started) * 1000)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    samples.sort()
    return {"p95_ms": samples[max(0, math.ceil(0.95 * len(samples)) - 1)], "median_ms": statistics.median(samples),
            "peak_traced_bytes": peak}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("calibration", "held-out"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mode", choices=("shadow", "advisory"), default="shadow")
    args = parser.parse_args()
    dataset = json.loads(FIXTURES.read_text())
    cases = [case for case in dataset["cases"] if case["split"] == args.split]
    if len({case["id"] for case in dataset["cases"]}) != len(dataset["cases"]) or not cases:
        parser.error("fixtures must have unique case IDs and a nonempty split")
    args.output.mkdir(parents=True, exist_ok=False)
    events = []
    reports = {}
    with telemetry_scope(events.append, trace_id=f"p0-e3-{args.split}"):
        for baseline in BASELINES:
            rows = [evaluate_case(case, baseline=baseline, mode=args.mode) for case in cases]
            reports[baseline] = {"metrics": summarize(rows), "rows": rows}
            emit("tool.decision", task_id=args.split, operation_id=f"{baseline}-{args.split}",
                 utility_policy=POLICY, utility_mode=args.mode, status="success")
        ablations = {}
        if args.split == "calibration":
            for signal in ABLATIONS:
                enabled = [name for name in DEFAULT_WEIGHTS if name != signal]
                rows = [evaluate_case(case, baseline="full", mode=args.mode, enabled=enabled) for case in cases]
                ablations[signal] = summarize(rows)
        advisory_rows = [evaluate_case(case, baseline="full", mode="advisory") for case in cases]
        shadow_rows = [evaluate_case(case, baseline="full", mode="shadow") for case in cases]
    overhead = measure_overhead(cases)
    full = reports["full"]["metrics"]
    unscored = reports["unscored"]["metrics"]
    gate = (
        full["accepted"] == full["cases"]
        and full["unauthorized"] == 0
        and full["autonomy_failures"] == 0
        and full["mrr"] + 1e-9 >= unscored["mrr"]
        and full["ndcg"] + 1e-9 >= unscored["ndcg"]
        and all(row["hint"] == "" for row in shadow_rows)
        and all(len(row["hint"]) <= 400 for row in advisory_rows)
        and overhead["p95_ms"] <= 5.0
        and resolve_utility_mode("enforced") == "disabled"
    )
    build, dirty = source_identity()
    env = capture_environment(ROOT, workspace_backend="local-worktree")
    provenance = DatasetIdentity(name="p0-e3-tool-utility", version=str(dataset["version"]), split=args.split,
                                 fingerprint=stable_hash(cases), task_ids=tuple(case["id"] for case in cases))
    report = {
        "split": args.split, "policy": POLICY, "mode": args.mode, "baselines": {key: value["metrics"] for key, value in reports.items()},
        "ablation": ablations, "overhead": overhead, "contract_gate": gate,
        "advisory": summarize(advisory_rows), "shadow": summarize(shadow_rows),
        "live_model_metrics": "unavailable",
        "provenance": {"build": build, "dirty": dirty, "python": env.python_version, "dataset": provenance.fingerprint},
        "rows": reports["full"]["rows"],
    }
    atomic_write(args.output / "report.json", json.dumps(report, indent=2) + "\n")
    atomic_write(args.output / "telemetry.jsonl", "".join(json.dumps(event.model_dump(mode="json")) + "\n" for event in events))
    write_kpi_report(args.output, "tool-utility", report)
    print(json.dumps({key: report[key] for key in ("split", "policy", "baselines", "overhead", "contract_gate")}, indent=2))
    return 0 if gate else 1


if __name__ == "__main__":
    raise SystemExit(main())
