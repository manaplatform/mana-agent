#!/usr/bin/env python3
"""Replay independently labeled native progress receipts without a provider."""

from __future__ import annotations

import argparse
import builtins
import hashlib
import json
import statistics
import subprocess
import sys
import time
import tracemalloc
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mana_agent.coding.adaptive_progress import AdaptiveProgress, CHECKPOINT_BYTES, PROGRESS_THRESHOLD, SCORING_POLICY
from mana_agent.coding.models import ISOLATED_CHECK_TOOL
from mana_agent._version import get_version
from mana_agent.evals.environment import capture_environment
from mana_agent.evals.ids import stable_hash
from mana_agent.evals.kpis import build_report, compare_trials, load_trial, record_stop_assessment, write_kpi_report
from mana_agent.evals.manifest import (
    DatasetIdentity, EvaluationInputs, EvaluationManifest, ManifestOutcome, RuntimeIdentity, artifact_digests,
    source_identity,
)
from mana_agent.evals.storage import atomic_write
from mana_agent.observability.events import emit, telemetry_scope

BASELINE = "8bacdc1ea2843d11706caf8c7228435f0bb94518"
FIXTURES = ROOT / "evals" / "fixtures" / "p0-e1-v1.json"
POLICY_PATH = "src/mana_agent/coding/adaptive_progress.py"
STALL_WINDOW = 2  # Trace configuration, shared by both algorithms.
THRESHOLDS = (0.5, 0.75, 1.0)


def baseline_progress():
    # The original policy imports constants removed or expanded in the live
    # adaptive module. Bind that import to the module from the same revision.
    historical_adaptive, _ = _load_baseline_module("src/mana_agent/coding/adaptive.py", "p0_e1_adaptive")

    def baseline_import(name, globals=None, locals=None, fromlist=(), level=0):
        if level == 0 and name == "mana_agent.coding.adaptive" and fromlist:
            return historical_adaptive
        return builtins.__import__(name, globals, locals, fromlist, level)

    module, source = _load_baseline_module(
        POLICY_PATH, "p0_e1_baseline", namespace={"__builtins__": {**vars(builtins), "__import__": baseline_import}},
    )
    return module.AdaptiveProgress, hashlib.sha256(source).hexdigest()


def _load_baseline_module(path, name, *, namespace=None):
    source = subprocess.check_output(["git", "show", f"{BASELINE}:{path}"], cwd=ROOT)
    module = ModuleType(name)
    module.__dict__.update(namespace or {})
    sys.modules[name] = module
    try:
        exec(compile(source, f"{BASELINE}:{path}", "exec"), module.__dict__)
    except BaseException:
        del sys.modules[name]
        raise
    return module, source


def source_read(path, first, last):
    content = "".join(f"local observation at line {line}\n" for line in range(first, last + 1))
    return {"ok": True, "content": content, "source_evidence": {
        "path": path, "sha256": "v1", "start_line": first, "end_line": last}}


def receipt(event):
    kind, *data = event
    if kind == "read":
        first, last = data
        return "read_file", {"path": "service.py", "start_line": first, "end_line": last}, source_read("service.py", first, last)
    if kind == "other":
        path, = data
        return "read_file", {"path": path}, source_read(path, 1, 1)
    if kind == "edge":
        caller, callee, path = data
        source = source_read(path, 10, 10)
        return "call_graph", {"symbol": callee}, {"ok": True, "edges": [
            {**source, "caller": caller, "callee": callee, "kind": "call"}]}
    if kind == "empty":
        query, path = data
        return "repo_search", {"query": query, "paths": [path]}, {"ok": True, "search_status": "no_matches"}
    if kind == "match":
        name, query, line, limit = data
        selection = {"query": query, "paths": ["service.py"], "limit": limit}
        result = {"ok": True, "matches": [{"file": "service.py", "line": line, "text": f"return {query}"}]}
        if name == "batch_search_files":
            return name, {"patterns": [selection]}, {"ok": True, "results": [result]}
        return name, selection, result
    if kind == "edit":
        before, after = data
        return "apply_patch", {}, {"ok": True, "mutations": [
            {"path": "service.py", "before_sha256": before, "after_sha256": after}]}
    if kind in {"fail", "pass"}:
        command, version, *failure = data
        failed, duration = failure if failure else ([], "1ms")
        args = {"argv": ["pytest", "-v", command]}
        passed = kind == "pass"
        result = {"ok": passed, "passed": passed, "exit_code": 0 if passed else 1,
                  "output": f"test results after {duration}", "environment_identity": "fixture-python",
                  "verification_progress_digest": stable_hash(event), "command_identity": stable_hash(args),
                  "source_versions": {"service.py": version}, "input_versions": {},
                  "diagnostics": [{"id": stable_hash(test), "category": "test"} for test in failed],
                  "failure_coverage": {"inventory": stable_hash([command, "abcdefgh"]),
                                       "count": 8, "failed": [stable_hash(test) for test in failed]}}
        return ISOLATED_CHECK_TOOL, args, result
    if kind == "fault":
        tool, reason = data
        result = {"ok": False, "error_code": reason}
        if reason == "invalid_pattern":
            result["search_status"] = reason
        return tool, {"path": "service.py"}, result
    if kind == "status":
        status, = data
        return "read_file", {"path": "service.py"}, {"ok": False, status: True,
                                                     "execution": {"status": status}}
    raise ValueError(f"unknown fixture event {kind}")


def replay(case, policy, *, threshold, legacy):
    progress = policy()
    rows = []
    outcome = "continue"
    saw_replan = False
    last_decision = None
    state = "v1"
    durations = []
    reached = []
    for index, event in enumerate(case["events"]):
        kind, *data = event
        if kind == "boundary":
            outcome = data[0]
            break
        if kind == "restore":
            progress = policy.restore(json.loads(json.dumps(progress.checkpoint())))
            continue
        other_task = kind == "concurrent"
        if other_task:
            kind, *data = data
        tool, args, result = receipt([kind, *data[: -2 if kind in {"fault", "status"} else -1]])
        expected = data[-2] if kind in {"fault", "status"} else data[-1]
        expected_recovery = data[-1] if kind in {"fault", "status"} else None
        subject = policy() if other_task else progress
        started = time.perf_counter_ns()
        if legacy:
            positive = subject.observe(tool, args, result, goal=case["goal"], targets=set())
            assessment = {"classification": "positive" if positive else "no_progress"}
            decision = subject.advance(positive, STALL_WINDOW)
        else:
            observation = subject.assess(tool, args, result, goal=case["goal"], targets=set())
            assessment = observation.storage()
            decision = subject.advance([observation], STALL_WINDOW, threshold=threshold)
        durations.append(time.perf_counter_ns() - started)
        rows.append({"index": index, "tool": tool, "expected_classification": expected,
                     "expected_recovery": expected_recovery, "assessment": assessment, "decision": decision})
        if not other_task:
            last_decision = decision
            reached.append(kind)
            if kind == "edit":
                state = data[1]
            if decision == "replan":
                saw_replan = True
            if decision == "exhausted":
                outcome = "stalled"
                break
    if outcome == "continue":
        if reached and reached[-1] == "pass":
            outcome = "complete"
        elif last_decision == "replan":
            outcome = "replan"
    acceptance = case.get("acceptance", {})
    verified = (outcome == case["outcome"] and state == acceptance.get("final_source", state)
                and saw_replan == acceptance.get("replanned", saw_replan))
    return {"case": case["id"], "outcome": outcome, "expected_outcome": case["outcome"],
            "accepted": verified, "rows": rows, "durations_ns": durations,
            "replanned": saw_replan,
            "checkpoint_bytes": len(json.dumps(progress.checkpoint()).encode())}


def metrics(reports):
    positive_classes = {"MEANINGFUL_PROGRESS", "INVESTIGATION_PROGRESS", "DIAGNOSTIC_PROGRESS",
                        "VERIFICATION_PROGRESS", "RECOVERY_PROGRESS"}
    rows = [row for report in reports for row in report["rows"]]
    legacy = bool(rows) and rows[0]["assessment"]["classification"] in {"positive", "no_progress"}

    def expected_positive(row):
        return row["expected_classification"] in positive_classes

    def positive(row):
        return row["assessment"]["classification"] in positive_classes | {"positive"}

    timings = sorted(value for report in reports for value in report["durations_ns"])
    stop = [row for row in reports if row["outcome"] == "stalled"]
    stalls = [row for row in reports if row["expected_outcome"] == "stalled"]
    return {
        "independently_accepted": sum(report["accepted"] for report in reports), "trials": len(reports),
        "false_stops": sum(report["expected_outcome"] != "stalled" for report in stop),
        "observed_stops": len(stop),
        "missed_stalls": sum(report["outcome"] != "stalled" for report in stalls), "expected_stalls": len(stalls),
        "replanning_on_other_traces": sum(report["replanned"] and report["expected_outcome"] not in {"stalled", "replan"}
                                          for report in reports),
        "positive_recognition": sum(expected_positive(row) and positive(row) for row in rows),
        "expected_positive": sum(map(expected_positive, rows)),
        "unexpected_progress": sum(not expected_positive(row) and positive(row) for row in rows),
        "classification_matches": None if legacy else sum(
            row["expected_classification"] == row["assessment"]["classification"] for row in rows),
        "classified_events": len(rows),
        "repetition_matches": None if legacy else sum(
            row["expected_classification"] == row["assessment"]["classification"] == "REPETITIVE_ACTION" for row in rows),
        "repetition_labels_observed": sum(row["expected_classification"] == "REPETITIVE_ACTION" for row in rows),
        "recovery_matches": None if legacy else sum(
            row["expected_recovery"] == row["assessment"].get("recovery") for row in rows if row["expected_recovery"]),
        "recovery_labels_observed": sum(bool(row["expected_recovery"]) for row in rows),
        "recovery_positive_matches": None if legacy else sum(
            row["expected_classification"] == row["assessment"]["classification"] == "RECOVERY_PROGRESS" for row in rows),
        "recovery_positive_expected": sum(row["expected_classification"] == "RECOVERY_PROGRESS" for row in rows),
        "p50_us": statistics.median(timings) / 1000,
        "p95_us": timings[(95 * len(timings) + 99) // 100 - 1] / 1000,
        "max_checkpoint_bytes": max(report["checkpoint_bytes"] for report in reports),
    }


def measure_overhead(cases, legacy):
    variants = {"baseline": legacy, "candidate": AdaptiveProgress}

    def sample(label):
        started = time.perf_counter_ns()
        cpu = time.process_time_ns()
        for case in cases:
            replay(case, variants[label], legacy=label == "baseline", threshold=PROGRESS_THRESHOLD)
        return {"wall_us": (time.perf_counter_ns() - started) / 1000,
                "cpu_us": (time.process_time_ns() - cpu) / 1000}

    for label in variants:
        sample(label)
    measurements = {label: [] for label in variants}
    for pair in range(7):
        for label in (variants if pair % 2 == 0 else reversed(variants)):
            measurements[label].append(sample(label))
    result = {}
    for label, samples in measurements.items():
        tracemalloc.start()
        sample(label)
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        result[label] = {"median_wall_us": statistics.median(row["wall_us"] for row in samples),
                         "median_cpu_us": statistics.median(row["cpu_us"] for row in samples),
                         "peak_traced_bytes": peak, "pairs": len(samples)}
    return result


def seal(output, case, result, *, dataset, build, dirty, policy_digest, env):
    run_dir = output / case["id"]
    run_dir.mkdir(parents=True)
    files = ("fixture.json", "outcome.json", "policy.json", "telemetry.jsonl", "telemetry-health.json")
    identity = stable_hash([build, policy_digest, dataset.fingerprint, case["id"]])
    events = []
    with telemetry_scope(events.append, trace_id=identity, task_id=case["id"], engine="scripted"):
        emit("task.started")
        for row in result["rows"]:
            assessment = row["assessment"]
            emit("progress.assessed", operation_id=f"observation-{row['index']}", tool_name=row["tool"],
                 progress_classification=assessment["classification"], progress_score=assessment.get("score"),
                 progress_confidence=assessment.get("confidence"), progress_reason=assessment.get("reason"))
        emit("task.completed", status="success" if result["accepted"] else "failed")
    atomic_write(run_dir / files[0], json.dumps(case, ensure_ascii=False, indent=2) + "\n")
    atomic_write(run_dir / files[1], json.dumps(result, indent=2) + "\n")
    atomic_write(run_dir / files[2], json.dumps({"sha256": policy_digest}, indent=2) + "\n")
    atomic_write(run_dir / files[3], "".join(event.model_dump_json() + "\n" for event in events))
    atomic_write(run_dir / files[4], json.dumps({"scripted": {"drained": True, "dropped": 0, "sink_errors": 0}}))
    manifest = EvaluationManifest(
        kind="eval-lab", run_id=identity, experiment_id=dataset.fingerprint, task_id=case["id"],
        variant_id="receipt-replay", trial=1,
        inputs=EvaluationInputs(dataset=dataset, engine="scripted", mode="native-receipt-replay",
            runtime=RuntimeIdentity(mana_version=get_version(), mana_commit=build, mana_dirty=dirty,
                repository_commit=BASELINE, workspace_dirty=False, workspace_fingerprint=dataset.fingerprint,
                os=env.operating_system, architecture=env.architecture, python=env.python_version,
                git=env.git_version, packages=tuple(env.packages), lockfiles=env.lockfile_hashes),
            models={}, prompt_fingerprints={}, tool_policy_fingerprint=stable_hash("recorded-native-receipts"),
            budgets={"scheduled_trials": 1, "no_progress_cycles": STALL_WINDOW},
            configuration_fingerprint=stable_hash([dataset.version, STALL_WINDOW]),
            acceptance_fingerprint=stable_hash(case),
            grading_harness=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            isolation_policy="in-process-recorded-receipts", measurement_profile="scripted"),
        validity="valid" if dirty is False and build else "unverified",
        outcome=ManifestOutcome(status=result["outcome"], task_success=result["accepted"],
                                verified_success=result["accepted"]),
        artifacts=artifact_digests(run_dir, list(files)))
    manifest_path = run_dir / "manifest.json"
    atomic_write(manifest_path, manifest.model_dump_json(indent=2) + "\n")
    if result["outcome"] == "stalled":
        record_stop_assessment(manifest_path, status="ruled_out" if result["accepted"] else "confirmed",
                               evidence_refs=["fixture.json", "outcome.json"])
    return load_trial(manifest_path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("calibration", "held-out"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    dataset = json.loads(FIXTURES.read_text())
    cases = [case for case in dataset["cases"] if case["split"] == args.split]
    if len({case["id"] for case in dataset["cases"]}) != len(dataset["cases"]) or not cases:
        parser.error("fixtures must have unique case IDs and a nonempty split")
    legacy, old_digest = baseline_progress()
    new_digest = hashlib.sha256((ROOT / POLICY_PATH).read_bytes()).hexdigest()
    old = [replay(case, legacy, legacy=True, threshold=PROGRESS_THRESHOLD) for case in cases]
    thresholds = THRESHOLDS if args.split == "calibration" else (PROGRESS_THRESHOLD,)
    candidates = {threshold: [replay(case, AdaptiveProgress, legacy=False, threshold=threshold) for case in cases]
                  for threshold in thresholds}
    summaries = {threshold: metrics(results) for threshold, results in candidates.items()}

    def preference(threshold):
        stats = summaries[threshold]
        return (stats["independently_accepted"], -stats["false_stops"], -stats["missed_stalls"],
                stats["classification_matches"], threshold == PROGRESS_THRESHOLD)

    selected = max(thresholds, key=preference)
    candidate = candidates[PROGRESS_THRESHOLD]
    args.output.mkdir(parents=True, exist_ok=False)
    provenance = DatasetIdentity(name="p0-e1-semantic-progress", version=str(dataset["version"]), split=args.split,
                                 fingerprint=stable_hash(cases), task_ids=tuple(case["id"] for case in cases))
    build, dirty = source_identity()
    env = capture_environment(ROOT, workspace_backend="local-worktree")
    manifests = []
    for label, reports, commit, uncommitted, digest in (
        ("baseline", old, BASELINE, False, old_digest), ("candidate", candidate, build, dirty, new_digest)
    ):
        manifests.append([seal(args.output / label, case, result, dataset=provenance, build=commit,
                               dirty=uncommitted, policy_digest=digest, env=env)
                          for case, result in zip(cases, reports)])
    baseline_metrics = metrics(old)
    candidate_metrics = summaries[PROGRESS_THRESHOLD]
    failures = [row for result in candidate for row in result["rows"] if
                row["assessment"]["classification"] != row["expected_classification"]
                or row["expected_recovery"] and row["assessment"].get("recovery") != row["expected_recovery"]]
    paired = compare_trials(*manifests)
    gate = (all(report["accepted"] for report in candidate) and not failures and
            candidate_metrics["max_checkpoint_bytes"] <= CHECKPOINT_BYTES and
            selected == PROGRESS_THRESHOLD and
            (dirty is not False or paired["compatible"] and not paired["regression"]))
    report = {"split": args.split, "policy": SCORING_POLICY, "threshold": PROGRESS_THRESHOLD,
              "calibration_choice": selected if args.split == "calibration" else None,
              "baseline": baseline_metrics, "candidate": candidate_metrics, "thresholds": summaries,
              "assessment_overhead": measure_overhead(cases, legacy), "contract_gate": gate, "mismatches": failures,
              "paired_kpis": paired, "candidate_kpis": build_report(manifests[1])}
    write_kpi_report(args.output, "semantic-progress", report)
    print(json.dumps({key: report[key] for key in ("split", "baseline", "candidate", "contract_gate", "mismatches")}, indent=2))
    return 0 if gate else 1


if __name__ == "__main__":
    raise SystemExit(main())
