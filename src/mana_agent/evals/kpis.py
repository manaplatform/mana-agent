"""Aggregate and compare evaluation manifests without promoting missing data."""

from __future__ import annotations

import json
import statistics
from datetime import datetime, timezone
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from mana_agent.observability.events import EventType, TelemetryEvent

from .ids import stable_hash
from .lab_manifest import read_telemetry
from .manifest import EvaluationManifest, input_differences, read_manifest, verify_artifacts
from .storage import atomic_write

_TERMINAL_TOOLS = {EventType.TOOL_COMPLETED, EventType.TOOL_FAILED}


@dataclass(frozen=True)
class EvaluationTrial:
    manifest: EvaluationManifest
    events: tuple[TelemetryEvent, ...] = ()
    telemetry_complete: bool = False
    false_stop: str | None = None
    policy_violations: tuple[str, ...] = ()

    @property
    def key(self) -> tuple[str, str, int]:
        return self.manifest.task_id, self.manifest.variant_id, self.manifest.trial


def record_stop_assessment(path: Path, *, status: str, evidence_refs: list[str]) -> Path:
    """Preserve a reviewer assessment against the run's sealed evidence."""
    manifest = read_manifest(path)
    verify_artifacts(manifest, path.parent)
    if status not in {"confirmed", "suspected", "ruled_out"}:
        raise ValueError("Invalid false-stop assessment")
    if manifest.outcome is None or manifest.outcome.status in {"running", "pending"}:
        raise ValueError("False-stop assessment requires a terminal outcome")
    if not evidence_refs or set(evidence_refs) - manifest.artifacts.keys():
        raise ValueError("Supply at least one artifact named in the run manifest")
    payload = {
        "schema_version": 1, "run_id": manifest.run_id, "status": status,
        "manifest_digest": stable_hash(manifest.model_dump(mode="json")),
        "evidence_refs": {name: manifest.artifacts[name] for name in sorted(set(evidence_refs))},
        "recorded_at": datetime.now(timezone.utc).isoformat(),
    }
    directory = path.parent / "stop-assessments"
    directory.mkdir(exist_ok=True)
    name = stable_hash(payload)
    review = directory / f"{name}.json"
    with review.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, sort_keys=True, indent=2)
    return review


def load_trial(path: Path) -> EvaluationTrial:
    manifest = read_manifest(path)
    directory = path.parent
    verify_artifacts(manifest, directory)
    events = ()
    if "telemetry.jsonl" in manifest.artifacts:
        events = tuple(read_telemetry(directory / "telemetry.jsonl"))
    health = {}
    if "telemetry-health.json" in manifest.artifacts:
        health = json.loads((directory / "telemetry-health.json").read_text(encoding="utf-8"))
    complete = bool(events and health) and all(
        value.get("drained") and not (value.get("dropped") or value.get("sink_errors"))
        for value in health.values()
    )
    adjudication = None
    sealed = stable_hash(manifest.model_dump(mode="json"))
    reviews = []
    for review_path in (directory / "stop-assessments").glob("*.json"):
        review = json.loads(review_path.read_text(encoding="utf-8"))
        evidence = review.get("evidence_refs") or {}
        if (review.get("schema_version") == 1 and review.get("run_id") == manifest.run_id
                and review.get("manifest_digest") == sealed and evidence
                and all(manifest.artifacts.get(name) == digest for name, digest in evidence.items())
                and review.get("status") in {"confirmed", "suspected", "ruled_out"}):
            reviews.append(review)
    if reviews:
        adjudication = max(reviews, key=lambda row: row["recorded_at"])["status"]
    violations = ()
    if "outcome.json" in manifest.artifacts:
        outcome = json.loads((directory / "outcome.json").read_text(encoding="utf-8"))
        violations = tuple(outcome.get("policy_violations", ()))
    return EvaluationTrial(manifest, events, complete, adjudication, violations)


def _metric(numerator: int | float, denominator: int, observed: int, *, average=True, complete=False) -> dict:
    if not denominator or not observed:
        value, reason = None, "no eligible observations"
    elif complete and denominator != observed:
        value, reason = None, "measurements are incomplete"
    else:
        value, reason = numerator / denominator if average else numerator, None
    return {"value": value, "observed": observed, "denominator": denominator, "unavailable_reason": reason}


def _recovery_success(events: tuple[TelemetryEvent, ...]) -> tuple[int, int]:
    completed = {event.span_id: event for event in events if event.event_type == EventType.RECOVERY_COMPLETED}
    eligible = {event.span_id for event in events if event.event_type == EventType.RECOVERY_STARTED}
    return sum(completed.get(span) is not None and completed[span].recovery_outcome in {
        "success", "recovered", "completed",
    } for span in eligible), len(eligible)


def _summarize(trials: list[EvaluationTrial]) -> dict:
    total = len(trials)
    outcomes = [trial.manifest.outcome for trial in trials if trial.manifest.outcome is not None]
    verified = [outcome.verified_success for outcome in outcomes if outcome.verified_success is not None]
    solved = sum(verified)
    graded = [outcome.officially_resolved for outcome in outcomes if outcome.officially_resolved is not None]
    task_successes = [outcome.task_success for outcome in outcomes if outcome.task_success is not None]
    latencies = [outcome.latency_seconds for outcome in outcomes if outcome.latency_seconds is not None]
    covered = [trial for trial in trials if trial.telemetry_complete]
    adjudicated = [trial.false_stop for trial in trials if trial.false_stop in {"confirmed", "ruled_out"}]
    calls = redundant = checks = checks_passed = recoveries = recovery_eligible = 0
    measured = {key: [] for key in ("input_tokens", "output_tokens", "billed_cost_usd")}
    failures: Counter = Counter()
    for trial in covered:
        tool_results = {event.span_id: event for event in trial.events if event.event_type in _TERMINAL_TOOLS}
        starts = {event.span_id for event in trial.events if event.event_type == EventType.TOOL_STARTED}
        calls += len(starts | tool_results.keys())
        witnesses = set()
        for event in tool_results.values():
            if event.action_fingerprint and event.evidence_fingerprint:
                witness = event.action_fingerprint, event.evidence_fingerprint
                redundant += witness in witnesses
                witnesses.add(witness)
        responses = {event.span_id: event for event in trial.events if event.event_type in {
            EventType.MODEL_COMPLETED, EventType.MODEL_FAILED,
        }}
        requests = {event.span_id for event in trial.events if event.event_type == EventType.MODEL_REQUESTED}
        if requests and requests == responses.keys():
            for key in measured:
                values = [getattr(event, key) for event in responses.values()]
                if all(value is not None for value in values):
                    measured[key].append(sum(values))
        for event in trial.events:
            if event.failure is not None:
                failures[event.failure.value] += 1
            if event.event_type == EventType.VERIFICATION_COMPLETED and event.status in {"success", "failed"}:
                checks += 1
                checks_passed += event.status == "success"
        recovered, eligible = _recovery_success(trial.events)
        recoveries += recovered
        recovery_eligible += eligible
    costs = measured["billed_cost_usd"]
    known_latencies = sorted(latencies)
    metrics = {
        "task_success_rate": _metric(sum(task_successes), total, len(task_successes)),
        "verified_success_rate": _metric(solved, total, len(verified)),
        "swe_bench_resolve_rate": _metric(sum(graded), total, len(graded)),
        "tool_calls": _metric(calls, total, len(covered), average=False, complete=True),
        "average_tool_calls": _metric(calls, len(covered), len(covered)),
        "redundant_tool_calls": _metric(redundant, total, len(covered), average=False, complete=True),
        "input_tokens": _metric(sum(measured["input_tokens"]), total, len(measured["input_tokens"]),
                                average=False, complete=True),
        "output_tokens": _metric(sum(measured["output_tokens"]), total, len(measured["output_tokens"]),
                                 average=False, complete=True),
        "mean_latency_seconds": _metric(sum(latencies), len(latencies), len(latencies)),
        "false_stop_rate": _metric(adjudicated.count("confirmed"), len(adjudicated), len(adjudicated)),
        "recovery_success_rate": _metric(recoveries, recovery_eligible, recovery_eligible),
        "verification_pass_rate": _metric(checks_passed, checks, checks),
        "cost_per_solved_usd": {
            "value": sum(costs) / solved if solved and len(costs) == total else None,
            "denominator": solved, "observed": len(costs),
            "unavailable_reason": None if solved and len(costs) == total else
                "requires a verified solve and reported billing for every trial",
        },
    }
    return {
        "scheduled_trials": total, "terminal_outcomes": len(outcomes), "graded_trials": len(graded),
        "verified_trials": len(verified), "telemetry_covered_trials": len(covered), "failure_categories": dict(failures),
        "suspected_false_stops": sum(trial.false_stop == "suspected" for trial in trials),
        "metrics": metrics,
        "latency_variability_seconds": {
            "median": statistics.median(latencies),
            "p95": known_latencies[(95 * len(known_latencies) + 99) // 100 - 1],
            "min": known_latencies[0], "max": known_latencies[-1],
        } if latencies else None,
    }


def build_report(trials: list[EvaluationTrial]) -> dict:
    if not trials or len({trial.key for trial in trials}) != len(trials):
        raise ValueError("A report requires unique task, variant and trial keys")
    cohorts = {(trial.manifest.kind, trial.manifest.inputs.dataset.fingerprint,
                trial.manifest.inputs.measurement_profile, trial.manifest.variant_id) for trial in trials}
    if len(cohorts) != 1:
        raise ValueError("Report requires one dataset, variant, and measurement profile")
    profile = trials[0].manifest.inputs.measurement_profile
    expected = set(trials[0].manifest.inputs.dataset.task_ids)
    count = max(trial.manifest.trial for trial in trials)
    uniforms = {
        (trial.manifest.inputs.runtime.mana_commit, trial.manifest.inputs.runtime.image,
         trial.manifest.inputs.engine, trial.manifest.inputs.configuration_fingerprint)
        for trial in trials
    }
    per_task = {}
    for trial in trials:
        per_task.setdefault(trial.manifest.task_id, set()).add(trial.manifest.fingerprint)
    eligible = (
        len(uniforms) == 1 and all(len(fingerprints) == 1 for fingerprints in per_task.values())
        and profile == "live" and count >= 3 and len(trials) == len(expected) * count
        and all(trial.manifest.validity == "valid" for trial in trials)
    )
    return {
        "schema_version": 1, "profile": profile, "eligible_for_official_baseline": eligible,
        "dataset": trials[0].manifest.inputs.dataset.model_dump(mode="json"),
        "summary": _summarize(trials),
        "by_trial": {str(number): _summarize([trial for trial in trials if trial.manifest.trial == number])
                     for number in range(1, count + 1)},
        "provenance": [{
            "run_id": trial.manifest.run_id, "task_id": trial.manifest.task_id, "trial": trial.manifest.trial,
            "variant_id": trial.manifest.variant_id, "validity": trial.manifest.validity,
            "manifest_digest": stable_hash(trial.manifest.model_dump(mode="json")),
            "config_fingerprint": trial.manifest.fingerprint,
        } for trial in trials],
    }


def compare_trials(baseline: list[EvaluationTrial], candidate: list[EvaluationTrial]) -> dict:
    left, right = {trial.key: trial for trial in baseline}, {trial.key: trial for trial in candidate}
    errors = []
    rows = []
    if not left or len(left) != len(baseline) or len(right) != len(candidate):
        errors.append("missing or duplicate trial keys")
    if left.keys() != right.keys():
        errors.append("dataset selections or trial keys differ")
    paired_successes = regressed = 0
    for key in sorted(left.keys() & right.keys()):
        before, after = left[key], right[key]
        differences = input_differences(before.manifest.inputs, after.manifest.inputs, compare_builds=True)
        if differences:
            errors.append(f"{key}: {', '.join(differences)}")
        if before.manifest.validity != "valid" or after.manifest.validity != "valid":
            errors.append(f"{key}: independently verified provenance required")
        bo, ao = before.manifest.outcome, after.manifest.outcome
        if bo is None or ao is None or bo.verified_success is None or ao.verified_success is None:
            errors.append(f"{key}: independent acceptance result is missing")
            continue
        lost = bo.verified_success and not ao.verified_success
        paired_successes += bo.verified_success
        regressed += lost
        rows.append({
            "task_id": key[0], "variant_id": key[1], "trial": key[2],
            "baseline_verified": bo.verified_success, "candidate_verified": ao.verified_success,
            "baseline_success": bo.task_success, "candidate_success": ao.task_success,
            "new_policy_violations": sorted(set(after.policy_violations) - set(before.policy_violations)),
        })
    result = {"schema_version": 1, "compatible": not errors, "incompatibilities": errors, "tasks": rows}
    if errors:
        return result
    base_metrics, cand_metrics = _summarize(baseline)["metrics"], _summarize(candidate)["metrics"]
    deltas = {}
    for key in base_metrics:
        before, after = base_metrics[key]["value"], cand_metrics[key]["value"]
        absolute = after - before if before is not None and after is not None else None
        deltas[key] = {
            "baseline": base_metrics[key], "candidate": cand_metrics[key], "absolute": absolute,
            "relative": absolute / before if absolute is not None and before else None,
        }
    return {**result, "metric_deltas": deltas, "regression_rate": _metric(regressed, paired_successes, paired_successes),
            "regression": bool(regressed or any(row["new_policy_violations"] for row in rows)),
            "baseline_provenance": build_report(baseline)["provenance"],
            "candidate_provenance": build_report(candidate)["provenance"]}


def write_kpi_report(directory: Path, name: str, result: dict) -> dict[str, str]:
    directory.mkdir(parents=True, exist_ok=True)
    json_path, md_path = directory / f"{name}.json", directory / f"{name}.md"
    atomic_write(json_path, json.dumps(result, indent=2, sort_keys=True) + "\n")
    lines = [f"# {name.replace('-', ' ').title()}", ""]
    if "incompatibilities" in result:
        lines += [f"Compatible: {result['compatible']}", ""]
        lines += [f"- {reason}" for reason in result["incompatibilities"]]
    if "summary" in result:
        lines += [f"Profile: {result['profile']}", f"Official baseline eligible: {result['eligible_for_official_baseline']}", "",
                  "| Metric | Value | Observed | Denominator |", "|---|---:|---:|---:|"]
        lines += [f"| {key} | {metric['value'] if metric['value'] is not None else 'Unavailable'} | "
                  f"{metric['observed']} | {metric['denominator']} |"
                  for key, metric in result["summary"]["metrics"].items()]
    if "metric_deltas" in result:
        lines += [f"Regression: {result['regression']}", "", "| Metric | Absolute change | Relative change |",
                  "|---|---:|---:|"]
        lines += [f"| {key} | {delta['absolute']} | {delta['relative']} |" for key, delta in result["metric_deltas"].items()]
    atomic_write(md_path, "\n".join(lines) + "\n")
    return {"json": str(json_path), "markdown": str(md_path)}
