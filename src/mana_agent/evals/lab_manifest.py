"""Eval Lab's adapter to the common manifest and telemetry contracts."""

from __future__ import annotations

import hashlib
from pathlib import Path

from mana_agent.observability.events import EventType, TelemetryEvent, safe_identifier

from .ids import stable_hash
from .manifest import (
    SAMPLING_KEYS, DatasetIdentity, EvaluationInputs, EvaluationManifest, ManifestOutcome, ModelSettings,
    RuntimeIdentity,
)
from .models import EnvironmentSnapshot, EvalRun, EvalTask, EvalVariant


def _model(reference: str, variant: EvalVariant) -> ModelSettings:
    provider, model = reference.split("/", 1) if "/" in reference else ("unobserved", reference)
    return ModelSettings(
        provider=safe_identifier(provider) or "unobserved", model=safe_identifier(model) or "unobserved",
        sampling={key: value for key, value in variant.model_parameters.items()
                  if key in SAMPLING_KEYS and isinstance(value, (float, int, bool))},
    )


def lab_inputs(suite, task: EvalTask, variant: EvalVariant, env: EnvironmentSnapshot,
               build: tuple[str | None, bool | None], *, scripted: bool,
               sandbox_runtime: dict | None = None) -> EvaluationInputs:
    sandbox = sandbox_runtime or {}
    tasks = []
    for entry in suite.tasks:
        row = entry.model_dump(mode="json", exclude={"repository", "independent_verifier"})
        if entry.independent_verifier:
            row["independent_verifier"] = hashlib.sha256(Path(entry.independent_verifier).read_bytes()).hexdigest()
        tasks.append(row)
    # Build paths and selected engine outputs are independent of dataset identity.
    prompt_fingerprints = {"task": stable_hash(task.description), **{
        key: value if isinstance(value, str) and len(value) == 64 else stable_hash(value)
        for key, value in variant.prompt_hashes.items()
    }}
    return EvaluationInputs(
        dataset=DatasetIdentity(name=suite.name, version=suite.version,
                                fingerprint=stable_hash(tasks), task_ids=tuple(entry.task_id for entry in suite.tasks)),
        runtime=RuntimeIdentity(
            mana_version=sandbox.get("version", env.mana_agent_version),
            mana_commit=sandbox.get("mana_commit", build[0]), mana_dirty=sandbox.get("uncommitted", build[1]),
            repository_commit=env.repository_commit, workspace_dirty=env.dirty,
            workspace_fingerprint=env.starting_diff_hash, os="Linux" if sandbox else env.operating_system,
            architecture=sandbox.get("architecture", env.architecture), python=sandbox.get("python", env.python_version),
            git=sandbox.get("git", env.git_version), packages=tuple(sandbox.get("packages", env.packages)),
            lockfiles=env.lockfile_hashes, image=sandbox.get("image"), base_image=sandbox.get("base_image"),
        ),
        models={role: _model(getattr(variant, f"{role}_model"), variant)
                for role in ("main", "router", "coding", "reviewer", "verifier")},
        engine="scripted" if scripted else "internal" if sandbox else "unobserved",
        mode=variant.routing_policy,
        prompt_fingerprints=prompt_fingerprints,
        tools=tuple(item[0] for item in sandbox["tools"]) if sandbox.get("tools") else tuple(sorted(variant.tool_allowlist)),
        tool_policy_fingerprint=stable_hash({"policy": env.tool_policy_hash, "catalog": sandbox["tools"]})
        if sandbox.get("tools") else env.tool_policy_hash,
        budgets={"task_timeout_seconds": task.timeout_seconds, "scheduled_trials": suite.defaults.trials,
                 **{f"context.{key}": value for key, value in variant.context_limits.items()},
                 **{f"tokens.{key}": value for key, value in variant.token_budgets.items()},
                 **{f"cost.{key}": value for key, value in variant.cost_budgets.items()}},
        configuration_fingerprint=stable_hash({
            "variant": variant.model_dump(mode="json", exclude={"trial_number", "display_name"}),
            "scoring": suite.scoring.model_dump(mode="json"),
            "timeout": task.timeout_seconds, "trials": suite.defaults.trials,
            "pricing": suite.pricing_overrides, "concurrency": suite.defaults.concurrency,
        }),
        acceptance_fingerprint=stable_hash({
            "tests": task.test_commands, "setup": task.setup_commands, "expected": task.expected.model_dump(mode="json"),
            "independent_verifier": hashlib.sha256(Path(task.independent_verifier).read_bytes()).hexdigest()
            if task.independent_verifier else None,
        }),
        isolation_policy="offline-docker" if sandbox else variant.workspace_backend,
        measurement_profile="scripted" if scripted else "live",
    )


def read_telemetry(path: Path) -> list[TelemetryEvent]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as stream:
        return [TelemetryEvent.model_validate_json(line) for line in stream if line.strip()]


def lab_manifest(run: EvalRun, inputs: EvaluationInputs, events: list[TelemetryEvent],
                 telemetry_health: dict, *, independently_verified: bool | None) -> EvaluationManifest:
    engines = {event.engine for event in events if event.engine}
    if inputs.engine != "scripted" and len(engines) == 1:
        inputs = inputs.model_copy(update={"engine": next(iter(engines))})
    outcome = ManifestOutcome(
        status=run.status.value, task_success=run.outcome.task_success if run.outcome else None,
        verified_success=independently_verified, latency_seconds=run.latency_seconds,
    )
    complete = all(value.get("drained") and not (value.get("dropped") or value.get("sink_errors"))
                   for value in telemetry_health.values())
    valid = (
        run.outcome is not None and inputs.runtime.mana_commit and inputs.runtime.mana_dirty is False
        and not inputs.runtime.workspace_dirty and independently_verified is not None and complete
        and (inputs.engine == "scripted" or inputs.isolation_policy == "offline-docker")
    )
    return EvaluationManifest(
        kind="eval-lab", run_id=run.run_id, experiment_id=run.experiment_id, task_id=run.task_id,
        variant_id=run.variant_id, trial=run.trial_number, replayed_from=run.replayed_from_run_id,
        inputs=inputs, outcome=outcome, validity="valid" if valid else "unverified",
        observed_models=tuple({
            (event.provider, event.model): ModelSettings(provider=event.provider, model=event.model)
            for event in events if event.event_type == EventType.MODEL_COMPLETED and event.provider and event.model
        }.values()),
        observed_prompt_fingerprints=tuple(sorted({event.prompt_fingerprint for event in events if event.prompt_fingerprint})),
        observed_tool_fingerprints=tuple(sorted({event.tools_fingerprint for event in events if event.tools_fingerprint})),
    )
