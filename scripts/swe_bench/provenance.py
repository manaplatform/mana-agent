"""Dataset projection and trusted grading for the SWE-bench runner."""

from __future__ import annotations

import importlib.metadata
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from mana_agent.evals.ids import stable_hash
from mana_agent.evals.manifest import (
    DatasetIdentity, EvaluationInputs, EvaluationManifest, ManifestOutcome, ModelSettings,
    RuntimeIdentity, SweBenchOptions, artifact_digests, read_manifest,
)
from mana_agent.evals.storage import atomic_write
from mana_agent.observability.events import TelemetryEvent


VERIFIED_REVISION = "c104f840cc67f8b6eec6f759ebc8b2693d585d4a"
HARNESS_VERSION = "5.0.2"
ISOLATION_POLICY = "swe-bench-offline-shallow-v1"


@dataclass(frozen=True)
class AgentTask:
    problem: str

    @classmethod
    def project(cls, row: dict) -> AgentTask:
        problem = str(row.get("problem_statement") or "").strip()
        if not problem:
            raise ValueError("SWE-bench task has an empty problem statement")
        normalized = " ".join(problem.split())
        for field in ("patch", "test_patch", "hints_text"):
            restricted = " ".join(str(row.get(field) or "").split())
            if len(restricted) >= 32 and restricted in normalized:
                raise ValueError("SWE-bench problem contains restricted dataset material")
        repo, _, base_number = str(row.get("instance_id") or "").rpartition("-")
        if base_number.isdigit() and repo.replace("__", "/", 1) == row.get("repo"):
            solution = rf"(?:https?://)?github\.com/{re.escape(str(row['repo']))}/pull/{base_number}(?!\d)"
            if re.search(solution, normalized, re.I):
                raise ValueError("SWE-bench problem links to its reference pull request")
        return cls(problem=problem)


def select_panel(rows: list[dict], revision: str, size: int) -> list[dict]:
    if size > len(rows):
        raise ValueError("SWE-bench panel size exceeds the dataset selection")
    ranked = sorted(rows, key=lambda row: stable_hash([revision, row["instance_id"]]))
    representatives = {}
    for row in ranked:
        representatives.setdefault(row["repo"], row)
    diverse = list(representatives.values())[:size]
    selected = {row["instance_id"] for row in diverse}
    return (diverse + [row for row in ranked if row["instance_id"] not in selected])[:size]


def dataset_identity(cfg, rows: list[dict]) -> DatasetIdentity:
    return DatasetIdentity(
        name=cfg.dataset_name, version=cfg.dataset_revision, split=cfg.split,
        fingerprint=stable_hash(rows), task_ids=tuple(str(row["instance_id"]) for row in rows),
    )


def benchmark_tool_fingerprint(config: dict, runtime: dict) -> str:
    return stable_hash({"settings": config, "catalog": runtime.get("tools", [])})


def runner_configuration(cfg, config: dict) -> str:
    return stable_hash({
        "timeout": cfg.timeout_seconds, "strip_tests": cfg.exclude_test_files, "prompt_limit": cfg.max_prompt_chars,
        "settings": config,
    })


def write_trial(directory: Path, *, result, cfg, dataset: DatasetIdentity, base_commit: str,
                build: tuple, runtime: dict, prompt: str | None, config: dict,
                experiment_id: str, telemetry: list[TelemetryEvent]) -> EvaluationManifest:
    from mana_agent import __version__

    path = directory / "telemetry.jsonl"
    if telemetry:
        atomic_write(path, "".join(event.model_dump_json() + "\n" for event in telemetry))
    if result.telemetry_health:
        atomic_write(directory / "telemetry-health.json", json.dumps({"telemetry": result.telemetry_health}) + "\n")
    successful_agent = result.status in {"ok", "empty_patch"}
    manifest = EvaluationManifest(
        kind="swe-bench", run_id=result.run_id, experiment_id=experiment_id, task_id=result.instance_id,
        variant_id=f"{cfg.agent_provider}/{cfg.agent_model}", trial=cfg.trial, replayed_from=cfg.replayed_from,
        validity="unscored" if cfg.skip_agent else "unverified",
        inputs=EvaluationInputs(
            dataset=dataset,
            runtime=RuntimeIdentity(
                mana_version=runtime.get("version") or __version__, mana_commit=build[0], mana_dirty=build[1],
                repository_commit=base_commit, workspace_dirty=False,
                workspace_fingerprint=stable_hash(base_commit), os=runtime.get("os", "unavailable"),
                architecture=runtime.get("architecture", "unavailable"), python=runtime.get("python", "unavailable"),
                git=runtime.get("git", "unavailable"), packages=tuple(runtime.get("packages", ())),
                image=runtime.get("image"), base_image=runtime.get("base_image"),
            ),
            models={"coding": ModelSettings(provider=cfg.agent_provider, model=cfg.agent_model)},
            engine="internal", mode="full-auto", isolation_policy=ISOLATION_POLICY,
            prompt_fingerprints={"issue": stable_hash(prompt)} if prompt else {},
            tools=tuple(item[0] for item in runtime.get("tools", ())),
            tool_policy_fingerprint=benchmark_tool_fingerprint(config, runtime),
            budgets={"timeout_seconds": cfg.timeout_seconds, "passes": 10},
            configuration_fingerprint=runner_configuration(cfg, config),
            swe_bench=SweBenchOptions(exclude_test_files=cfg.exclude_test_files, max_prompt_chars=cfg.max_prompt_chars),
            acceptance_fingerprint=stable_hash({"harness": HARNESS_VERSION, "dataset": dataset.fingerprint}),
            measurement_profile="format" if cfg.skip_agent else "live", grading_harness=HARNESS_VERSION,
        ),
        outcome=ManifestOutcome(status=result.status, task_success=successful_agent if not cfg.skip_agent else None,
                                latency_seconds=result.duration_seconds),
        artifacts=artifact_digests(directory, [name for name in ("prediction.jsonl", "telemetry.jsonl", "telemetry-health.json", "result.json")
                                               if (directory / name).is_file()]),
        observed_models=tuple({
            (event.provider, event.model): ModelSettings(provider=event.provider, model=event.model)
            for event in telemetry if event.provider and event.model
        }.values()),
        observed_prompt_fingerprints=tuple(sorted({event.prompt_fingerprint for event in telemetry if event.prompt_fingerprint})),
        observed_tool_fingerprints=tuple(sorted({event.tools_fingerprint for event in telemetry if event.tools_fingerprint})),
    )
    atomic_write(directory / "manifest.json", manifest.model_dump_json(indent=2) + "\n")
    return manifest


def grade(directory: Path, dataset_rows: list[dict], predictions: Path, trial_dirs: dict[str, Path],
          *, max_workers: int) -> None:
    if importlib.metadata.version("swebench") != HARNESS_VERSION:
        raise ValueError(f"Install swebench=={HARNESS_VERSION} in the trusted grading environment")
    trusted = directory / "grader"
    trusted.mkdir(mode=0o700)
    dataset = trusted / "dataset.json"
    # The evaluator requires the original bytes, including the hidden test patches.
    with dataset.open("x", encoding="utf-8") as stream:
        json.dump(dataset_rows, stream, ensure_ascii=False)
    run_id = directory.name
    subprocess.run([
        sys.executable, "-m", "swebench.harness.run_evaluation", "--dataset_name", str(dataset),
        "--predictions_path", str(predictions.resolve()), "--run_id", run_id,
        "--max_workers", str(max_workers), "--instance_ids", *trial_dirs,
    ], cwd=trusted, check=True)
    # The official 5.0.2 harness writes one bool per task in report.json.
    reports = {}
    for path in (trusted / "logs" / "run_evaluation" / run_id).glob("*/*/report.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        for task_id, value in data.items():
            if task_id not in trial_dirs or task_id in reports or not isinstance(value, dict):
                raise ValueError("Ambiguous SWE-bench grading result")
            if type(value.get("resolved")) is bool:
                reports[task_id] = value["resolved"]
    summaries = list(trusted.glob(f"*.{run_id}.json"))
    if len(summaries) != 1:
        raise ValueError("Pinned SWE-bench harness did not return one official summary")
    summary = json.loads(summaries[0].read_text(encoding="utf-8"))
    if set(summary["submitted_ids"]) != set(trial_dirs):
        raise ValueError("Official SWE-bench summary does not match the selected trial IDs")
    empty_patches = set(summary["empty_patch_ids"])
    infrastructure_failures = set(summary["infra_failure_ids"]) | set(summary["ambiguous_failure_ids"])
    for task_id, trial_dir in trial_dirs.items():
        original = read_manifest(trial_dir / "manifest.json")
        resolved = None if task_id in infrastructure_failures else reports.get(task_id)
        # An empty submission is reported separately by the harness and cannot resolve.
        if task_id in empty_patches and original.outcome.status == "empty_patch":
            resolved = False
        if resolved is None:
            continue
        atomic_write(trial_dir / "grade.json", json.dumps({"instance_id": task_id, "resolved": resolved,
                                                          "harness": HARNESS_VERSION}) + "\n")
        valid = (original.inputs.runtime.mana_commit is not None and original.inputs.runtime.mana_dirty is False
                 and original.inputs.dataset.version and original.inputs.runtime.base_image
                 and original.outcome.status in {"ok", "empty_patch"})
        final = original.model_copy(update={
            "outcome": original.outcome.model_copy(update={"verified_success": resolved, "officially_resolved": resolved}),
            "artifacts": {**original.artifacts, **artifact_digests(trial_dir, ["grade.json"])},
            "validity": "valid" if valid else original.validity,
        })
        EvaluationManifest.model_validate(final.model_dump())
        atomic_write(trial_dir / "graded-manifest.json", final.model_dump_json(indent=2) + "\n")
