#!/usr/bin/env python3
"""Evaluate impact-aware verification against independently labeled fixtures."""

from __future__ import annotations

import argparse
import json
import os
import statistics
from hashlib import sha256
import subprocess
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mana_agent.coding.verification_intelligence import (
    POLICY, assess_sufficiency, discover_tests, recommend_verification, verification_assessment,
)
from mana_agent.coding.verification_evidence import pytest_arguments, pytest_input_paths, pytest_observation
from mana_agent.evals.environment import capture_environment
from mana_agent.evals.ids import stable_hash
from mana_agent.evals.kpis import write_kpi_report
from mana_agent.evals.manifest import DatasetIdentity, source_identity
from mana_agent.evals.storage import atomic_write
from mana_agent.observability.events import emit, telemetry_scope

FIXTURES = ROOT / "evals" / "fixtures" / "p1-e0-v2.json"
ABLATIONS = ("naming", "direct", "changed_file", "risk", "full")


def materialize(case, root: Path) -> None:
    for relative, content in (case.get("repository") or {}).items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def apply_mutations(case, root: Path, key: str = "mutations") -> list[dict]:
    receipts = []
    for row in case.get(key) or ():
        path = root / row["path"]
        before = path.read_text(encoding="utf-8") if path.is_file() else ""
        if row.get("delete"):
            target = root / row["delete"]
            if target.exists():
                target.unlink()
        if row.get("status") == "deleted":
            if path.exists():
                path.unlink()
            receipts.append({"path": row["path"], "status": "deleted", "before_sha256": "present",
                             "after_sha256": "missing", "old_path": row.get("old_path", "")})
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        if "content" in row:
            path.write_text(row["content"], encoding="utf-8")
        receipts.append({
            "path": row["path"], "status": row.get("status") or "modified",
            "old_path": row.get("old_path", ""),
            "before_sha256": "missing" if not before else "before",
            "after_sha256": "missing" if row.get("status") == "deleted" else "after",
        })
    return receipts


def run_pytest(root: Path, command: tuple[str, ...], mutations: list[dict]) -> dict:
    args = pytest_arguments(command)
    assert args is not None
    argv = [sys.executable, "-m", "pytest", *args, "--tb=no", "--color=no"]
    inputs = pytest_input_paths(root, argv, ".", discover_tests(root, limit=4096))
    paths = inputs | {row["path"] for row in mutations}
    versions = {path: sha256((root / path).read_bytes()).hexdigest() if (root / path).is_file() else "missing"
                for path in paths}
    started = time.perf_counter()
    env = {key: value for key, value in os.environ.items() if not key.startswith("PYTEST_")}
    completed = subprocess.run(argv, cwd=root, capture_output=True, text=True, timeout=60,
                               env={**env, "PYTHONDONTWRITEBYTECODE": "1", "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"})
    duration_ms = (time.perf_counter() - started) * 1000
    output = (completed.stdout or "") + (completed.stderr or "")
    report = pytest_observation(argv, ".", output, truncated=False)
    return {
        "argv": list(command), "exit_code": completed.returncode, "passed": completed.returncode == 0,
        "verification_available": not bool(report["collection_errors"]),
        "test_execution": report, "source_versions": {row["path"]: versions[row["path"]] for row in mutations},
        "input_versions": {path: versions[path] for path in inputs},
        "duration_ms": duration_ms, "output": output[-2000:], "purpose": "acceptance",
    }


def execute_candidate(root: Path, recommendation, mutations: list[dict]) -> dict:
    """Finalize the candidate using its own policy and observations before the oracle runs."""
    commands = [cmd for cmd in recommendation.selected_commands if pytest_arguments(cmd) is not None]
    primary = commands[-1:] if recommendation.escalation in {"broad", "comprehensive"} else commands[:1]
    runs = [run_pytest(root, command, mutations) for command in primary]
    assessment = verification_assessment(runs, recommendation)
    return {**assessment, "runs": runs, "escalation": recommendation.escalation,
            "disposition": assessment["outcome_classification"]}


def recall_at_k(expected, selected) -> float:
    if not expected:
        return 1.0
    return len(set(expected) & set(selected)) / len(set(expected))


def precision(expected, selected) -> float:
    if not selected:
        return 1.0 if not expected else 0.0
    relevant = set(expected)
    return len(set(selected) & relevant) / len(set(selected)) if relevant else 0.0


def evaluate_case(case, *, ablation: str = "full", execute: bool = True) -> dict:
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="p1-e0-candidate-") as raw:
        root = Path(raw)
        materialize(case, root)
        mutations = apply_mutations(case, root)
        recommendation = recommend_verification(root, mutations, ablation=ablation)
        selected = list(recommendation.selected_tests)
        expected = case.get("expected_relevant_tests") or []
        acceptable = case.get("acceptable_selection") or [expected]
        selection_ok = any(set(option) <= set(selected) for option in acceptable)
        candidate = reference = None
        stale_accepted = False
        if execute and case.get("run_tests"):
            candidate = execute_candidate(root, recommendation, mutations)
        if candidate and case.get("check_stale"):
            apply_mutations(case, root, "followup_mutations")
            versions = {path: sha256((root / path).read_bytes()).hexdigest() if (root / path).is_file() else "missing"
                        for run in candidate["runs"] for path in run["source_versions"] | run["input_versions"]}
            stale_accepted = assess_sufficiency(candidate["runs"], recommendation, source_versions=versions)[0]

    missed = []
    false_verified = False
    mandatory_covered = None
    failure_recall = None
    oracle_ok = True
    candidate_count = reference_count = 0
    if candidate is not None:
        with tempfile.TemporaryDirectory(prefix="p1-e0-reference-") as raw:
            root = Path(raw)
            materialize(case, root)
            mutations = apply_mutations(case, root)
            reference_run = run_pytest(root, ("python", "-m", "pytest", "-v", *case["full_suite"]), mutations)
            reference = {**verification_assessment([reference_run], None), "runs": [reference_run]}
        candidate_collection_errors = {path for run in candidate["runs"]
                                       for path in run["test_execution"]["collection_errors"]}
        reference_collection_errors = set(reference_run["test_execution"]["collection_errors"])
        detected = set(candidate["failed_tests"]) | candidate_collection_errors
        reference_failures = set(reference["failed_tests"]) | reference_collection_errors
        introduced = reference_failures - set(case.get("preexisting_failing_tests") or ())
        missed = sorted(introduced - detected)
        false_verified = candidate["sufficient"] and bool(introduced)
        known_failures = set(case.get("known_failing_tests") or ())
        failure_recall = recall_at_k(known_failures | introduced, detected)
        required = set(case.get("mandatory_scope") or ())
        verified = set(candidate["verified_scope"])
        blocked_paths = set(case.get("expected_collection_errors") or ())
        observed_required = verified | set(candidate["failed_tests"])
        if candidate["disposition"] == "blocked":
            observed_required |= candidate_collection_errors & blocked_paths
        mandatory_covered = required <= observed_required and required <= set(candidate["required_tests"])
        oracle_ok = (known_failures <= reference_failures and blocked_paths == reference_collection_errors
                     and set(case["full_suite"]) - blocked_paths <= set(reference["executed_tests"]))
        candidate_count = sum(sum(sum(counts.get(status, 0) for status in ("passed", "failed", "xpassed"))
                                  for counts in run["test_execution"]["files"].values()) for run in candidate["runs"])
        reference_count = sum(sum(counts.get(status, 0) for status in ("passed", "failed", "xpassed"))
                              for counts in reference_run["test_execution"]["files"].values())
    elif not case.get("run_tests"):
        # Discovery-only cases can test the policy requirement, without claiming execution.
        mandatory_covered = set(case.get("mandatory_scope") or ()) <= set(recommendation.mandatory_tests)

    risk_ok = not case.get("forbid_low_risk") or recommendation.risk_level != "targeted"
    incomplete_ok = not case.get("require_incomplete") or recommendation.incomplete_coverage
    unsupported_ok = not case.get("require_unsupported") or recommendation.frameworks.unsupported
    expected_escalation = set(case.get("expected_escalation") or ())
    escalation_ok = (recommendation.escalation in expected_escalation
                     or recommendation.escalation == "none" and "targeted" in expected_escalation)
    accepted = (selection_ok and risk_ok and incomplete_ok and unsupported_ok and escalation_ok and not missed
                and not false_verified and not stale_accepted and oracle_ok and mandatory_covered is not False
                and failure_recall in (None, 1.0)
                and (not case.get("expected_disposition") or candidate is None
                     or candidate["disposition"] in case["expected_disposition"]))
    return {
        "id": case["id"], "family": case["family"], "ablation": ablation,
        "selected_tests": selected, "expected_relevant_tests": expected,
        "recall": recall_at_k(expected, selected), "precision": precision(expected, selected),
        "risk_level": recommendation.risk_level, "escalation": recommendation.escalation,
        "incomplete_coverage": recommendation.incomplete_coverage,
        "unsupported": recommendation.frameworks.unsupported, "selection_ok": selection_ok,
        "escalation_ok": escalation_ok, "mandatory_scope_ok": mandatory_covered, "oracle_ok": oracle_ok,
        "candidate": candidate, "reference": reference,
        "missed_regressions": missed, "false_verified": false_verified, "stale_accepted": stale_accepted,
        "failure_recall": failure_recall, "candidate_tests_executed": candidate_count,
        "reference_tests_executed": reference_count, "overhead_ms": recommendation.overhead_ms,
        "elapsed_ms": (time.perf_counter() - started) * 1000, "accepted": accepted,
    }


def summarize(rows: list[dict]) -> dict:
    def mean(key):
        values = [row[key] for row in rows if row[key] is not None]
        return statistics.mean(values) if values else None

    executed = [row for row in rows if row["candidate"] is not None]
    selected = sum(row["candidate_tests_executed"] for row in executed)
    full = sum(row["reference_tests_executed"] for row in executed)
    duration_selected = sum(run["duration_ms"] for row in executed for run in row["candidate"]["runs"])
    duration_full = sum(run["duration_ms"] for row in executed for run in row["reference"]["runs"])
    return {
        "cases": len(rows), "executed_cases": len(executed), "accepted": sum(row["accepted"] for row in rows),
        "recall": mean("recall"), "precision": mean("precision"), "failure_recall": mean("failure_recall"),
        "missed_regressions": sum(len(row["missed_regressions"]) for row in rows),
        "false_verified": sum(row["false_verified"] for row in rows),
        "stale_accepted": sum(row["stale_accepted"] for row in rows),
        "escalation_mismatches": sum(not row["escalation_ok"] for row in rows),
        "mandatory_scope_misses": sum(row["mandatory_scope_ok"] is False for row in rows),
        "candidate_tests_executed": selected, "reference_tests_executed": full,
        "test_reduction": (1 - selected / full) if full else None,
        "duration_candidate_ms": duration_selected, "duration_reference_ms": duration_full,
        "duration_reduction": (1 - duration_selected / duration_full) if duration_full else None,
        "overhead_median_ms": statistics.median(row["overhead_ms"] for row in rows) if rows else 0.0,
    }


def measure_overhead(cases) -> dict:
    samples = []
    tracemalloc.start()
    with tempfile.TemporaryDirectory(prefix="p1-e0-overhead-") as raw:
        root = Path(raw)
        materialize(cases[0], root)
        receipts = apply_mutations(cases[0], root)
        for _ in range(8):
            started = time.perf_counter()
            recommend_verification(root, receipts)
            samples.append((time.perf_counter() - started) * 1000)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    samples.sort()
    return {"p95_ms": samples[max(0, int(0.95 * len(samples)) - 1)], "median_ms": statistics.median(samples),
            "peak_traced_bytes": peak}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("calibration", "held-out"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--require-clean", action="store_true")
    args = parser.parse_args()
    if args.split is None or args.output is None:
        args.output = Path(tempfile.mkdtemp(prefix="p1-e0-"))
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
    with telemetry_scope(events.append, trace_id=f"p1-e0-{args.split}"):
        rows = [evaluate_case(case) for case in cases]
        emit("tool.verification", task_id=args.split, operation_id=f"p1-e0-{args.split}",
             status="success")
        ablations = {}
        if args.split == "calibration":
            for name in ABLATIONS:
                ablations[name] = summarize([evaluate_case(case, ablation=name, execute=False) for case in cases])
    metrics = summarize(rows)
    overhead = measure_overhead(cases)
    gate = (
        metrics["accepted"] == metrics["cases"]
        and metrics["missed_regressions"] == 0
        and metrics["false_verified"] == 0
        and metrics["stale_accepted"] == 0
        and metrics["mandatory_scope_misses"] == metrics["escalation_mismatches"] == 0
        and metrics["failure_recall"] == 1.0
        and overhead["p95_ms"] <= 250.0
    )
    build, dirty = source_identity()
    if args.require_clean and dirty:
        gate = False
    env = capture_environment(ROOT, workspace_backend="local-worktree")
    provenance = DatasetIdentity(name="p1-e0-verification-intelligence", version=str(dataset["version"]),
                                 split=args.split, fingerprint=stable_hash(cases),
                                 task_ids=tuple(case["id"] for case in cases))
    report = {
        "split": args.split, "policy": POLICY, "metrics": metrics, "ablation": ablations,
        "overhead": overhead, "contract_gate": gate,
        "live_model_metrics": "unavailable",
        "limitations": [
            "Fixture repositories measure selection, escalation, and selected-versus-full-suite contracts.",
            "Live model verification choices remain unavailable without paid inference.",
            "P0-E3 ranking metrics are not live model quality.",
        ],
        "provenance": {"build": build, "dirty": dirty, "python": env.python_version,
                       "dataset": provenance.fingerprint},
        "rows": rows,
    }
    atomic_write(args.output / "report.json", json.dumps(report, indent=2) + "\n")
    atomic_write(args.output / "telemetry.jsonl", "".join(json.dumps(event.model_dump(mode="json")) + "\n" for event in events))
    write_kpi_report(args.output, "verification-intelligence", report)
    print(json.dumps({key: report[key] for key in ("split", "policy", "metrics", "overhead", "contract_gate")}, indent=2))
    return report


if __name__ == "__main__":
    raise SystemExit(main())
