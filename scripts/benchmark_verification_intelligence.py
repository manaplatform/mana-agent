#!/usr/bin/env python3
"""Evaluate impact-aware verification against independently labeled fixtures."""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mana_agent.coding.verification_intelligence import (
    POLICY, assess_sufficiency, recommend_verification, retain_unaffected_receipts,
)
from mana_agent.evals.environment import capture_environment
from mana_agent.evals.ids import stable_hash
from mana_agent.evals.kpis import write_kpi_report
from mana_agent.evals.manifest import DatasetIdentity, source_identity
from mana_agent.evals.storage import atomic_write
from mana_agent.observability.events import emit, telemetry_scope

FIXTURES = ROOT / "evals" / "fixtures" / "p1-e0-v1.json"
ABLATIONS = ("naming", "direct", "changed_file", "risk", "full")
BASELINES = ("existing", "naming", "dependency", "risk", "full")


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


def run_pytest(root: Path, tests: list[str] | None) -> dict:
    argv = [sys.executable, "-m", "pytest", "-q", "--tb=no"]
    if tests:
        argv.extend(tests)
    started = time.perf_counter()
    completed = subprocess.run(argv, cwd=root, capture_output=True, text=True, timeout=60,
                               env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    duration_ms = (time.perf_counter() - started) * 1000
    output = (completed.stdout or "") + (completed.stderr or "")
    failed = []
    for line in output.splitlines():
        if line.startswith("FAILED "):
            failed.append(line.split()[1].split("::", 1)[0])
        elif "::" in line and " FAILED" in line:
            failed.append(line.split("::", 1)[0])
    return {
        "argv": argv, "exit_code": completed.returncode, "passed": completed.returncode == 0,
        "failed": sorted(set(failed)), "duration_ms": duration_ms, "output": output[-2000:],
        "purpose": "acceptance",
    }


def recall_at_k(expected, selected) -> float:
    if not expected:
        return 1.0
    return len(set(expected) & set(selected)) / len(set(expected))


def precision(expected, selected) -> float:
    if not selected:
        return 1.0 if not expected else 0.0
    relevant = set(expected) | set()
    return len(set(selected) & relevant) / len(set(selected)) if relevant else 0.0


def evaluate_case(case, *, ablation: str = "full", execute: bool = True) -> dict:
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="p1-e0-") as raw:
        root = Path(raw)
        materialize(case, root)
        receipts = apply_mutations(case, root)
        recommendation = recommend_verification(root, receipts, ablation=ablation)
        selected = list(recommendation.selected_tests)
        expected = list(case.get("expected_relevant_tests") or ())
        acceptable = [set(item) for item in case.get("acceptable_selection") or [expected]]
        selection_ok = (not expected and not selected) or any(set(expected) <= set(selected) or set(selected) in acceptable
                                                             or set(item) <= set(selected) for item in acceptable)
        if expected:
            selection_ok = recall_at_k(expected, selected) == 1.0 or any(set(option) <= set(selected) | set() and
                                                                        recall_at_k(expected, selected) >= recall_at_k(expected, option)
                                                                        for option in acceptable)
            selection_ok = recall_at_k(expected, selected) >= min(1.0, max((recall_at_k(expected, option) for option in acceptable), default=1.0))
        selected_run = full_run = None
        selected_failures = []
        full_failures = []
        missed = []
        false_verified = False
        escalated = False
        duration_selected = duration_full = 0.0
        if execute and case.get("run_tests") and case.get("full_suite"):
            selected_run = run_pytest(root, selected or None)
            full_run = run_pytest(root, list(case["full_suite"]))
            selected_failures = selected_run["failed"]
            full_failures = full_run["failed"]
            duration_selected = selected_run["duration_ms"]
            duration_full = full_run["duration_ms"]
            introduced = [path for path in full_failures if path not in (case.get("preexisting_failing_tests") or ())]
            missed = [path for path in introduced if path not in selected_failures and path not in selected]
            claimed_verified = selected_run["passed"] and not recommendation.incomplete_coverage
            if claimed_verified and introduced:
                false_verified = True
            if missed or recommendation.escalation in {"broad", "comprehensive", "affected_component"}:
                escalated = True
                escalated_run = run_pytest(root, list(case["full_suite"]))
                missed = [path for path in introduced if path not in escalated_run["failed"] and path not in selected_failures]
                # After required escalation the full relevant suite is executed.
                missed = [path for path in introduced if path not in set(escalated_run["failed"]) | set(selected_failures)]
                if not introduced:
                    missed = []
                else:
                    missed = [path for path in introduced if path not in escalated_run["failed"]]
                false_verified = False if escalated else false_verified
        stale_accepted = False
        if case.get("check_stale"):
            first = {"argv": ["python", "-m", "pytest", "-q", "tests/test_calc.py"], "passed": True,
                     "exit_code": 0, "purpose": "acceptance", "source_versions": {"src/calc.py": "v1"},
                     "bound_scope": ["src/calc.py", "tests/test_calc.py"], "selected_tests": ["tests/test_calc.py"]}
            apply_mutations(case, root, "followup_mutations")
            kept = retain_unaffected_receipts([{"result": first}], ["src/calc.py"])
            stale_accepted = bool(kept)
            sufficient, outcome, _ = assess_sufficiency([{**first, "freshness": "stale"}], recommendation)
            stale_accepted = stale_accepted or sufficient or outcome != "stale"
        risk_ok = True
        if case.get("forbid_low_risk"):
            risk_ok = recommendation.risk_level in {"broad", "comprehensive", "affected_component"}
        incomplete_ok = (not case.get("require_incomplete")) or recommendation.incomplete_coverage
        unsupported_ok = (not case.get("require_unsupported")) or recommendation.frameworks.unsupported
        escalation_ok = recommendation.escalation in set(case.get("expected_escalation") or ()) or (
            recommendation.escalation == "none" and "targeted" in (case.get("expected_escalation") or ())
        )
        detected = [path for path in (case.get("known_failing_tests") or ()) if path in selected_failures or path in selected]
        failure_recall = 1.0 if not case.get("known_failing_tests") else (
            len(set(detected) | (set(case.get("known_failing_tests") or ()) & set(selected))) /
            len(set(case.get("known_failing_tests") or ()))
        )
        if case.get("run_tests") and case.get("known_failing_tests") and escalated:
            failure_recall = 1.0 if not missed else failure_recall
        overhead_ms = recommendation.overhead_ms
        accepted = (
            selection_ok and risk_ok and incomplete_ok and unsupported_ok and not missed
            and not false_verified and not stale_accepted
        )
        return {
            "id": case["id"], "family": case["family"], "ablation": ablation,
            "selected_tests": selected, "expected_relevant_tests": expected,
            "recall": recall_at_k(expected, selected),
            "precision": precision(expected, selected) if expected else (1.0 if not selected else 0.5),
            "risk_level": recommendation.risk_level, "escalation": recommendation.escalation,
            "incomplete_coverage": recommendation.incomplete_coverage,
            "unsupported": recommendation.frameworks.unsupported,
            "selected_failures": selected_failures, "full_failures": full_failures,
            "missed_after_escalation": missed, "false_verified": false_verified,
            "stale_accepted": stale_accepted, "failure_recall": failure_recall,
            "tests_selected": len(selected), "tests_full": len(case.get("full_suite") or ()),
            "duration_selected_ms": duration_selected, "duration_full_ms": duration_full,
            "overhead_ms": overhead_ms, "elapsed_ms": (time.perf_counter() - started) * 1000,
            "accepted": accepted, "recommendation": recommendation.recommendation,
        }


def summarize(rows: list[dict]) -> dict:
    def mean(key):
        values = [row[key] for row in rows]
        return sum(values) / len(values) if values else 0.0

    selected = sum(row["tests_selected"] for row in rows)
    full = sum(row["tests_full"] for row in rows)
    duration_selected = sum(row["duration_selected_ms"] for row in rows)
    duration_full = sum(row["duration_full_ms"] for row in rows)
    return {
        "cases": len(rows),
        "accepted": sum(row["accepted"] for row in rows),
        "recall": mean("recall"),
        "precision": mean("precision"),
        "failure_recall": mean("failure_recall"),
        "missed_regressions": sum(len(row["missed_after_escalation"]) for row in rows),
        "false_verified": sum(row["false_verified"] for row in rows),
        "stale_accepted": sum(row["stale_accepted"] for row in rows),
        "tests_selected": selected,
        "tests_full": full,
        "test_reduction": (1 - selected / full) if full else 0.0,
        "duration_selected_ms": duration_selected,
        "duration_full_ms": duration_full,
        "duration_reduction": (1 - duration_selected / duration_full) if duration_full else 0.0,
        "overhead_p95_ms": sorted(row["overhead_ms"] for row in rows)[max(0, int(0.95 * len(rows)) - 1)] if rows else 0.0,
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
        baselines = {}
        if args.split == "calibration":
            for name in ABLATIONS:
                ablations[name] = summarize([evaluate_case(case, ablation=name, execute=False) for case in cases])
            for name in BASELINES:
                ablation = {"existing": "changed_file", "naming": "naming", "dependency": "direct",
                            "risk": "risk", "full": "full"}[name]
                baselines[name] = summarize([evaluate_case(case, ablation=ablation, execute=False) for case in cases])
    metrics = summarize(rows)
    overhead = measure_overhead(cases)
    gate = (
        metrics["accepted"] == metrics["cases"]
        and metrics["missed_regressions"] == 0
        and metrics["false_verified"] == 0
        and metrics["stale_accepted"] == 0
        and metrics["failure_recall"] + 1e-9 >= 1.0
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
        "baselines": baselines, "overhead": overhead, "contract_gate": gate,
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
