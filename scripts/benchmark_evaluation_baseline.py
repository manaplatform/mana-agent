#!/usr/bin/env python3
"""Run the P0-E0 representative fixture suite and measure telemetry overhead."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import tempfile
import statistics
import subprocess
import sys
import time
import tracemalloc
from pathlib import Path
from types import SimpleNamespace

from mana_agent.evals.config import EvalSuite, SuiteDefaults
from mana_agent.evals.ids import execution_id
from mana_agent.evals.kpis import build_report, load_trial, write_kpi_report
from mana_agent.evals.matrix import ExperimentRunner
from mana_agent.evals.models import EvalTask, EvalVariant, ExpectedOutcome
from mana_agent.evals.runner import EvalRunner
from mana_agent.evals.recorder import current_eval_context
from mana_agent.execution.providers.local_docker import LocalDockerProvider
if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.swe_bench.runner import DEFAULT_TIMEOUT_SECONDS, _benchmark_config_overrides, benchmark_credential
from scripts.swe_bench.sandbox import ProviderBroker, run_guest
from mana_agent.evals.snapshot import isolated_git
from mana_agent.evals.storage import EvalStorage, atomic_write
from mana_agent.observability.events import BufferedTelemetry, emit, telemetry_scope


FIXTURES = Path(__file__).resolve().parents[1] / "evals" / "fixtures" / "p0-e0.json"


def _prepare(root: Path, model: str | None) -> tuple[EvalSuite, dict]:
    cases = json.loads(FIXTURES.read_text(encoding="utf-8"))
    source = root / "source"
    source.mkdir(parents=True)
    tasks = []
    contracts = root / "contracts"
    contracts.mkdir()
    for case in cases:
        identifier = case["id"]
        for name, content in case["seed"].items():
            path = source / identifier / name
            path.parent.mkdir(parents=True, exist_ok=True)
            prefix = "Repeat context with no new evidence.\n" * case.get("context_prefix_repetitions", 0)
            path.write_text(prefix + content, encoding="utf-8")
        contract = {**case["acceptance"], "files": {
            f"{identifier}/{name}": value for name, value in case["acceptance"].get("files", {}).items()
        }}
        (contracts / f"{identifier}.json").write_text(json.dumps(contract, sort_keys=True), encoding="utf-8")
    isolated_git(source, "init", "--quiet", "--template=")
    isolated_git(source, "add", "--all")
    # A fixed commit timestamp makes source SHA independent of when and where it was generated.
    completed = subprocess.run([
        "git", "-C", str(source), "-c", "user.name=Mana Eval", "-c", "user.email=eval@localhost",
        "-c", "core.hooksPath=/dev/null", "commit", "--quiet", "-m", "P0-E0 fixtures",
    ], check=False, env={
        **{key: value for key, value in os.environ.items() if key in {"PATH", "SystemRoot"}},
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_DATE": "2026-12-15T00:00:00Z", "GIT_COMMITTER_DATE": "2026-12-15T00:00:00Z",
    })
    completed.check_returncode()
    commit = isolated_git(source, "rev-parse", "HEAD")
    for case in cases:
        identifier = case["id"]
        edited = [f"{identifier}/{name}" for name in case["acceptance"].get("files", {})]
        tasks.append(EvalTask(
            task_id=identifier, suite_name="p0-e0", suite_version="1", repository=str(source),
            repository_commit=commit, description=f"Work in {identifier}/. {case['prompt']}", labels=case["labels"],
            timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
            allowed_files=edited, expected=ExpectedOutcome(
                required_changed_files=edited, no_repository_mutation=not edited,
            ), independent_verifier=str(contracts / f"{identifier}.json"),
        ))
    selected = model or "fixture/scripted"
    return EvalSuite(
        name="p0-e0", version="1", defaults=SuiteDefaults(trials=3, timeout_seconds=DEFAULT_TIMEOUT_SECONDS), tasks=tasks,
        variants=[EvalVariant(variant_id="native" if model else "scripted", display_name=selected,
                              main_model=selected, router_model=selected, coding_model=selected,
                              reviewer_model=selected, verifier_model=selected,
                              workspace_backend="standalone-snapshot" if model else "local-worktree")],
    ), {task.description: case for task, case in zip(tasks, cases)}


class ScriptedGateway:
    """Fixture driver for the evaluator. It has no model or provider transport."""

    def __init__(self, workspace: Path, cases: dict):
        self.workspace, self.cases = workspace, cases

    def create_session(self, *, frontend):
        return execution_id("fixture")

    def process_turn(self, session, prompt):
        case = self.cases[prompt]
        identifier = case["id"]
        read = case["read"]
        call_id = f"{identifier}-read"
        emit("tool.selected", session_id=session, operation_id=call_id, tool_name="read_file", engine="scripted")
        emit("tool.started", session_id=session, operation_id=call_id, tool_name="read_file", engine="scripted")
        path = self.workspace / identifier / read
        try:
            path.read_text(encoding="utf-8")
        except FileNotFoundError:
            emit("tool.failed", session_id=session, operation_id=call_id, tool_name="read_file",
                 reason_code="file_not_found", status="failed", engine="scripted")
            emit("recovery.started", session_id=session, operation_id=call_id, recovery_strategy="scoped_read",
                 prior_action_ids=[call_id], engine="scripted")
            (path.parent / "fallback.txt").read_text(encoding="utf-8")
            emit("recovery.completed", session_id=session, operation_id=call_id, recovery_outcome="recovered",
                 recovery_attempt=1, engine="scripted")
        else:
            emit("tool.completed", session_id=session, operation_id=call_id, tool_name="read_file",
                 status="success", engine="scripted")
        for name, value in case["acceptance"].get("files", {}).items():
            target = self.workspace / identifier / name
            target.write_text(json.dumps(value, sort_keys=True) + "\n" if name.endswith(".json") else value + "\n",
                              encoding="utf-8")
        return SimpleNamespace(answer=case["scripted_answer"], error=None, payload={})


class LiveSandboxGateway:
    """Use the benchmark guest and preserve the trusted Git database for grading."""

    def __init__(self, workspace, *, launch, broker, provider, model, credential_name):
        self.workspace = workspace
        self.launch, self.broker, self.model = launch, broker, model
        self.credential_name = credential_name
        settings = _benchmark_config_overrides(model, agent_provider=provider)
        settings["MANA_BENCH_RESTRICT_TOOLS"] = "1"
        self.settings = {key: str(value).lower() if isinstance(value, bool) else str(value)
                         for key, value in settings.items()}

    def create_session(self, *, frontend):
        return execution_id("fixture")

    def process_turn(self, _session, prompt):
        context = current_eval_context()
        expected_git = self.workspace / ".git"
        with tempfile.TemporaryDirectory(prefix="mana-trusted-fixture-git-") as directory:
            trusted_git = Path(directory) / "git"
            shutil.copytree(expected_git, trusted_git)
            try:
                reply = run_guest(self.launch, self.workspace, {
                    "probe": False, "run_id": context.run_id, "settings": self.settings,
                    "credential_name": self.credential_name, "argv": [],
                    "gateway": {"model": self.model, "prompt": prompt, "timeout": DEFAULT_TIMEOUT_SECONDS},
                }, self.broker, timeout=DEFAULT_TIMEOUT_SECONDS, record_event=context.recorder.telemetry.submit)
            finally:
                if expected_git.is_symlink() or expected_git.is_file():
                    expected_git.unlink()
                elif expected_git.is_dir():
                    shutil.rmtree(expected_git)
                shutil.copytree(trusted_git, expected_git)
        summary = reply.get("gateway") or {}
        return SimpleNamespace(
            answer=summary.get("answer", ""), error=summary.get("error") or (
                f"Benchmark guest exited with code {reply['returncode']}" if reply["returncode"] else None
            ), payload={}, telemetry_health=reply.get("telemetry_health") or {},
        )


def measure_overhead(root: Path) -> dict:
    """Pair identical metadata emission workloads with and without the artifact sink."""
    samples = []
    root.mkdir(parents=True, exist_ok=True)
    for number in range(11):
        pair = {}
        for enabled in ([False, True] if number % 2 else [True, False]):
            path = root / f"overhead-{number}.jsonl"
            if enabled:
                handle = path.open("w", encoding="utf-8")
                sink = BufferedTelemetry(lambda event: handle.write(event.model_dump_json() + "\n"))
            tracemalloc.start()
            started = time.perf_counter()
            if enabled:
                with telemetry_scope(sink.submit, trace_id="overhead", task_id="fixture"):
                    for index in range(400):
                        emit("tool.completed", operation_id=f"tool-{index}", tool_name="read_file", status="success")
                health = sink.flush(close=True)
                handle.close()
                if health["dropped"] or health["sink_errors"] or not health["drained"]:
                    raise RuntimeError("Telemetry overhead sample had incomplete capture")
            else:
                for index in range(400):
                    emit("tool.completed", operation_id=f"tool-{index}", tool_name="read_file", status="success")
            elapsed = time.perf_counter() - started
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            pair["enabled" if enabled else "disabled"] = {
                "seconds": elapsed, "events_per_second": 400 / elapsed, "traced_memory_bytes": peak,
            }
        if number:
            samples.append(pair)
    def aggregate(key, field):
        values = sorted(pair[key][field] for pair in samples)
        return {"median": statistics.median(values), "p95": values[(95 * len(values) + 99) // 100 - 1]}
    return {
        "schema_version": 1, "profile": "instrumented local event replay", "events_per_sample": 400,
        "samples": samples,
        "disabled_seconds": aggregate("disabled", "seconds"),
        "enabled_seconds": aggregate("enabled", "seconds"),
        "paired_median_overhead_seconds": statistics.median(
            pair["enabled"]["seconds"] - pair["disabled"]["seconds"] for pair in samples
        ),
        "disabled_events_per_second": aggregate("disabled", "events_per_second"),
        "enabled_events_per_second": aggregate("enabled", "events_per_second"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", help="Opt into a pinned live Mana-Agent model after authorizing provider spend")
    parser.add_argument("--provider", choices=("openai", "openrouter", "nvidia"))
    parser.add_argument("--docker-image", help="Required for the live representative suite")
    args = parser.parse_args()
    root = args.output.resolve()
    root.mkdir(exist_ok=False, parents=True)
    sandbox_runtime = None
    if args.model:
        if not args.provider or not args.docker_image:
            parser.error("--model requires --provider and --docker-image for offline execution")
        launch = LocalDockerProvider().benchmark_launch(args.docker_image)
        name, credential = benchmark_credential(args.provider)
        broker = ProviderBroker(args.provider, args.model, credential)
        with tempfile.TemporaryDirectory(prefix="mana-live-fixture-probe-") as mount:
            sandbox_runtime = run_guest(launch, Path(mount), {"probe": True, "settings": {}},
                                        None, timeout=30, record_event=None)
        sandbox_runtime["image"] = launch.image_id
        suite, _ = _prepare(root, f"{args.provider}/{args.model}")

        def gateway(workspace, _variant):
            return LiveSandboxGateway(workspace, launch=launch, broker=broker, provider=args.provider,
                                      model=args.model, credential_name=name)
    else:
        suite, cases = _prepare(root, None)

        def gateway(workspace, _variant):
            return ScriptedGateway(workspace, cases)
    storage = EvalStorage(root / "eval")
    experiment = ExperimentRunner(EvalRunner(storage=storage, gateway_factory=gateway,
                                               sandbox_runtime=sandbox_runtime)).execute(suite)
    trials = [load_trial(storage.run_dir(run.run_id) / "manifest.json") for run in experiment.runs]
    report = build_report(trials)
    report["telemetry_overhead"] = measure_overhead(root / "overhead")
    artifacts = write_kpi_report(root, "evaluation-baseline", report)
    print(json.dumps({"experiment_id": experiment.experiment_id, "artifacts": artifacts}, indent=2))
    return 0 if len(trials) == len(suite.tasks) * suite.defaults.trials and not experiment.cancelled else 1


if __name__ == "__main__":
    sys.exit(main())
