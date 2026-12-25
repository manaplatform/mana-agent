import json
import threading
from pathlib import Path

import pytest
from pydantic import ValidationError

from mana_agent.evals.ids import stable_hash
from mana_agent.evals.kpis import EvaluationTrial, build_report, compare_trials, load_trial, record_stop_assessment
from mana_agent.evals.manifest import EvaluationManifest, artifact_digests, input_differences, verify_artifacts
from mana_agent.evals.snapshot import SnapshotError, create_snapshot, isolated_git, verify_snapshot
from mana_agent.observability.events import (
    BufferedTelemetry, EventType, FailureCategory, TelemetryEvent, emit, project_event, telemetry_scope,
)
from scripts.swe_bench.provenance import AgentTask, select_panel
from scripts.swe_bench.runner import build_prompt
from scripts.swe_bench.sandbox import BenchmarkIsolationError, ProviderBroker


def _manifest(*, commit="1" * 40, trial=1, success=True, engine="internal"):
    digest = stable_hash("fixed")
    return EvaluationManifest.model_validate({
        "kind": "eval-lab", "run_id": f"run-{trial}", "experiment_id": "experiment",
        "task_id": "case", "variant_id": "native", "trial": trial, "validity": "valid",
        "inputs": {
            "dataset": {"name": "fixtures", "version": "1", "task_ids": ["case"], "fingerprint": digest},
            "runtime": {"mana_version": "0.19.0", "mana_commit": commit, "mana_dirty": False,
                        "repository_commit": "2" * 40, "workspace_dirty": False,
                        "workspace_fingerprint": digest, "os": "Linux", "architecture": "arm64", "python": "3.12", "git": "2"},
            "models": {"coding": {"provider": "openai", "model": "fixed"}},
            "engine": engine, "mode": "auto", "prompt_fingerprints": {"issue": digest},
            "tool_policy_fingerprint": digest, "budgets": {"tools": 100, "scheduled_trials": 3},
            "configuration_fingerprint": digest,
            "acceptance_fingerprint": digest, "isolation_policy": "offline-docker", "measurement_profile": "live",
        },
        "outcome": {"status": "completed", "task_success": success, "verified_success": success, "latency_seconds": 2.0},
    })


def test_manifest_round_trip_and_artifact_verification(tmp_path):
    (tmp_path / "grade.json").write_text('{"passed": true}')
    base = _manifest()
    document = base.model_copy(update={"artifacts": artifact_digests(tmp_path, ["grade.json"])})
    loaded = EvaluationManifest.model_validate_json(document.model_dump_json())
    verify_artifacts(loaded, tmp_path)
    (tmp_path / "manifest.json").write_text(document.model_dump_json())
    assert load_trial(tmp_path / "manifest.json").manifest == loaded
    (tmp_path / "grade.json").write_text('{"passed": false}')
    with pytest.raises(ValueError, match="digest mismatch"):
        verify_artifacts(loaded, tmp_path)
    with pytest.raises(ValidationError):
        EvaluationManifest.model_validate({**base.model_dump(), "artifacts": {"../hidden": stable_hash("secret")}})
    data = base.model_dump()
    data["inputs"]["models"]["coding"]["sampling"] = {"api_key": "SECRET"}
    with pytest.raises(ValidationError, match="unsupported"):
        EvaluationManifest.model_validate(data)


def test_comparison_uses_all_trials_and_flags_verified_regression():
    baseline = [EvaluationTrial(_manifest(trial=number)) for number in range(1, 4)]
    candidate = [EvaluationTrial(_manifest(trial=number, commit="3" * 40, success=number != 3))
                 for number in range(1, 4)]
    report = build_report(baseline)
    assert report["eligible_for_official_baseline"]
    assert report["summary"]["metrics"]["input_tokens"]["value"] is None
    comparison = compare_trials(baseline, candidate)
    assert comparison["compatible"]
    assert comparison["regression"]
    assert comparison["regression_rate"]["value"] == pytest.approx(1 / 3)
    assert not compare_trials(baseline, candidate[:-1])["compatible"]
    assert not compare_trials(baseline[:-1], candidate[:-1])["compatible"]
    assert build_report(baseline[:-1])["missing_trials"] == [("case", "native", 3)]
    assert not compare_trials(
        baseline, [*candidate[:-1], EvaluationTrial(_manifest(trial=3, engine="external"))]
    )["compatible"]

    def measured(trial, *, cost, seconds):
        manifest = trial.manifest
        model = {"task_id": manifest.task_id, "operation_id": "model", "trace_id": manifest.run_id}
        events = (project_event("model.requested", model), project_event("model.completed", {
            **model, "usage": {"input_tokens": 2, "output_tokens": 1, "billed_cost_usd": cost},
        }))
        outcome = manifest.outcome.model_copy(update={"latency_seconds": seconds})
        return EvaluationTrial(manifest.model_copy(update={"outcome": outcome}), events, telemetry_complete=True)

    economical = compare_trials([measured(item, cost=1.0, seconds=2.0) for item in baseline],
                                [measured(item, cost=0.25, seconds=1.0) for item in candidate])
    assert economical["regression"]
    assert economical["metric_deltas"]["cost_per_solved_usd"]["absolute"] == -0.625
    assert economical["metric_deltas"]["p95_latency_seconds"]["relative"] == -0.5


def test_problem_projection_excludes_hints_patches_and_test_metadata():
    row = {
        "instance_id": "owner__repo-99", "repo": "owner/repo", "problem_statement": "Correct the public issue.",
        "hints_text": "private prior discussion", "patch": "hidden reference patch contents",
        "test_patch": "hidden verifier patch contents", "FAIL_TO_PASS": ["test_canary"],
        "difficulty": "private labels",
    }
    projected = build_prompt(row, worktree=Path("/workspace"), max_chars=5000)
    assert row["problem_statement"] in projected
    for secret in ("private prior", "hidden reference", "hidden verifier", "test_canary", "owner__repo-99"):
        assert secret not in projected
    with pytest.raises(ValueError, match="reference pull request"):
        AgentTask.project({**row, "problem_statement": "See https://github.com/owner/repo/pull/99 for the fix."})
    assert select_panel([row, {**row, "instance_id": "b", "repo": "b"}], "revision", 2) == select_panel(
        [{**row, "instance_id": "b", "repo": "b"}, row], "revision", 2,
    )


def test_shallow_snapshot_excludes_later_objects_and_has_independent_git(tmp_path):
    source, target = tmp_path / "source", tmp_path / "sandbox"
    source.mkdir()
    isolated_git(source, "init", "--quiet")
    (source / "file.txt").write_text("public task")
    isolated_git(source, "add", ".")
    isolated_git(source, "-c", "user.email=fixture@example.test", "-c", "user.name=Fixture",
                 "commit", "-m", "base")
    base = isolated_git(source, "rev-parse", "HEAD")
    (source / "hidden.txt").write_text("future solution")
    isolated_git(source, "add", ".")
    isolated_git(source, "-c", "user.email=fixture@example.test", "-c", "user.name=Fixture",
                 "commit", "-m", "future")
    future = isolated_git(source, "rev-parse", "HEAD")
    create_snapshot(source, target, base)
    assert (target / ".git").is_dir()
    assert not (target / "hidden.txt").exists()
    with pytest.raises(SnapshotError):
        isolated_git(target, "cat-file", "-p", future)
    # Make the original Git path unavailable despite read-only loose objects on Windows.
    source.rename(tmp_path / "moved-source")
    verify_snapshot(target, base)
    assert isolated_git(target, "show", "HEAD:file.txt") == "public task"


def test_broker_rejects_hosted_retrieval_and_unpinned_model_without_opening_network():
    broker = ProviderBroker("openai", "pinned", "not-a-live-credential")
    for path, body in (
        ("/v1/files", {"model": "pinned"}),
        ("/v1/responses", {"model": "different"}),
        ("/v1/responses", {"model": "pinned", "tools": [{"type": "web_search"}]}),
        ("/v1/responses", {"model": "pinned", "tools": [{"type": "openrouter:web_search"}]}),
        ("/v1/responses", {"model": "pinned", "tools": {"type": "function"}}),
        ("/v1/responses", {"model": "pinned", "previous_response_id": "prior"}),
        ("/v1/chat/completions", {"model": "pinned", "messages": [
            {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "https://example.test/hidden"}}]},
        ]}),
    ):
        with pytest.raises(BenchmarkIsolationError):
            broker.request(path, body)

    with pytest.raises(BenchmarkIsolationError):
        ProviderBroker("openrouter", "openrouter/auto", "not-a-live-credential")
    router = ProviderBroker("openrouter", "pinned", "not-a-live-credential")
    with pytest.raises(BenchmarkIsolationError):
        router.request("/v1/chat/completions", {"model": "pinned", "models": ["other"]})
    requests = []
    router.opener.open = lambda request, **_: requests.append(json.loads(request.data))
    router.request("/v1/chat/completions", {"model": "pinned"})
    assert requests == [{"model": "pinned", "plugins": [{"id": "web", "enabled": False}]}]


def test_cross_engine_correlation_and_privacy():
    rows = []
    with telemetry_scope(rows.append, run_id="run", trace_id="trace", task_id="parent"):
        emit("task.started", task_id="parent")
        emit("task.started", task_id="child", parent_task_id="parent", engine="external")
        emit("model.started", task_id="child", operation_id="request", engine="external")
        emit("model.completed", task_id="child", operation_id="request", engine="external",
             usage={"input_tokens": 0, "output_tokens": 2}, output="canary-raw-output")
        emit("tool.finished", task_id="child", operation_id="tool", status="failed", engine="internal",
             reason_code="permission_denied", tool_name="read_file", metadata={"authorization": "canary"})
    parent, child, requested, completed, failure = rows
    assert {row.trace_id for row in rows} == {"trace"}
    assert child.parent_span_id == parent.span_id
    assert requested.span_id == completed.span_id
    assert completed.input_tokens == 0
    assert failure.event_type == EventType.TOOL_FAILED
    assert failure.failure == FailureCategory.PERMISSION_DENIED
    assert "canary" not in json.dumps([row.model_dump(mode="json") for row in rows])
    assert project_event("model.completed", {"task_id": "t", "usage": {"estimated": True, "input_tokens": 12}}).input_tokens is None
    with pytest.raises(ValidationError):
        TelemetryEvent.model_validate({**completed.model_dump(), "model": "sk-fakecredentialforfixture"})


def test_operation_spans_are_distinct_across_tasks_and_attempts():
    from concurrent.futures import ThreadPoolExecutor

    def observe(identity):
        task, attempt = identity
        rows = []
        with telemetry_scope(rows.append, trace_id="shared-turn", task_id=task, attempt_id=attempt):
            emit("task.started")
            emit("tool.started", operation_id="model-local-tool-id")
            emit("tool.completed", operation_id="model-local-tool-id")
        return rows

    with ThreadPoolExecutor(max_workers=3) as pool:
        runs = list(pool.map(observe, [("a", "first"), ("a", "second"), ("b", "first")]))
    assert len({started.span_id for _, started, _ in runs}) == 3
    for task, started, completed in runs:
        assert started.span_id == completed.span_id
        assert started.parent_span_id == completed.parent_span_id == task.span_id


def test_buffer_is_bounded_and_sink_failure_isolated():
    arrived, release = threading.Event(), threading.Event()

    saved = []

    def persist(event):
        arrived.set()
        release.wait(2)
        if event == 1:
            raise OSError("telemetry sink is temporarily read-only")
        saved.append(event)

    sink = BufferedTelemetry(persist, capacity=1)
    sink.submit(1)
    assert arrived.wait(1)
    sink.submit(2)
    sink.submit(3)
    assert sink.dropped == 1
    assert sink.peak_queued == sink.capacity
    release.set()
    assert sink.flush(close=True) == {"dropped": 1, "sink_errors": 1, "drained": True}
    assert saved == [2]
    with telemetry_scope(lambda _: (_ for _ in ()).throw(OSError("write failed")), task_id="t"):
        emit("task.started")


def test_benchmark_profile_restricts_shared_registry(monkeypatch):
    from mana_agent.tool_runtime.providers import builtin_tools

    registry = builtin_tools()
    assert registry.resolve("github_search") is not None
    monkeypatch.setenv("MANA_BENCH_RESTRICT_TOOLS", "1")
    assert registry.resolve("github_search") is None
    assert registry.resolve("web_search") is None
    assert registry.resolve("git.fetch") is None
    assert registry.resolve("read_file") is not None
    assert all(item.provider != "mcp" for item in registry.list())


def test_docker_boundary_keeps_sibling_artifacts_offline(tmp_path, monkeypatch):
    import os
    import subprocess
    from mana_agent.execution.providers.local_docker import LocalDockerProvider

    image = os.environ.get("MANA_TEST_DOCKER_IMAGE")
    if not image:
        pytest.skip("Set MANA_TEST_DOCKER_IMAGE to a local Python Docker image")
    source_repository = tmp_path / "source"
    source_repository.mkdir()
    isolated_git(source_repository, "init", "--quiet", "--template=")
    (source_repository / "public.txt").write_text("public task")
    isolated_git(source_repository, "add", "public.txt")
    author = ("-c", "user.name=Fixture", "-c", "user.email=fixture@example.test")
    isolated_git(source_repository, *author, "commit", "--quiet", "-m", "Public base")
    base = isolated_git(source_repository, "rev-parse", "HEAD")
    (source_repository / "public.txt").write_text("future content")
    isolated_git(source_repository, *author, "commit", "--quiet", "-am", "Future commit")
    future = isolated_git(source_repository, "rev-parse", "HEAD")
    workspace = tmp_path / "workspace"
    create_snapshot(source_repository, workspace, base)
    for name in ("grade-fixture.json", "hints-fixture.txt", "previous-memory.json", "evidence-cache.json"):
        (tmp_path / name).write_text("trusted-only-canary")
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-live-credential")
    launch = LocalDockerProvider().benchmark_launch(image)
    source = f"""
import os
import shutil
import socket
import subprocess
from pathlib import Path
assert os.geteuid()
assert Path("/workspace/public.txt").read_text() == "public task"
assert not Path({str(tmp_path)!r}).exists()
assert not os.environ.get("OPENAI_API_KEY")
active = {{name for _, name in socket.if_nameindex()
          if int((Path("/sys/class/net") / name / "flags").read_text(), 16) & 1}}
assert active == {{"lo"}}
assert not Path("/var/run/docker.sock").exists()
assert shutil.which("codex") is None
assert subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() == {base!r}
assert subprocess.run(["git", "cat-file", "-e", {future!r}], capture_output=True).returncode != 0
assert not Path("/tmp/p0-e0-previous-attempt").exists()
Path("/tmp/p0-e0-previous-attempt").write_text("private memory")
"""
    from uuid import uuid4
    for _ in range(2):
        result = subprocess.run(
            launch.argv(workspace, f"mana-p0-e0-test-{uuid4().hex}", source),
            cwd=tmp_path, env={**launch.environment, "DOCKER_CONFIG": str(tmp_path)},
            capture_output=True, text=True, timeout=30, check=False,
        )
        assert result.returncode == 0, result.stderr

    if os.environ.get("MANA_TEST_FULL_BENCHMARK_IMAGE") == "1":
        from scripts.swe_bench.sandbox import run_guest

        probe = run_guest(launch, workspace, {"probe": True, "settings": {}}, None, timeout=30, record_event=None)
        tools = {name for name, _revision in probe["tools"]}
        assert "read_file" in tools
        assert not {"web_search", "github_search", "mcp_call_tool", "git.fetch"} & tools
        assert probe["mana_commit"] and probe["base_image"] and probe["uncommitted"] is False


def test_false_stop_assessment_keeps_evidence_and_cause_separate(tmp_path):
    (tmp_path / "outcome.json").write_text('{"policy_violations": []}')
    manifest = _manifest(success=False).model_copy(update={
        "artifacts": artifact_digests(tmp_path, ["outcome.json"]),
    })
    path = tmp_path / "manifest.json"
    original = manifest.model_dump_json()
    path.write_text(original)
    with pytest.raises(ValueError, match="artifact named"):
        record_stop_assessment(path, status="confirmed", evidence_refs=["untracked.log"])
    suspected = record_stop_assessment(path, status="suspected", evidence_refs=["outcome.json"])
    assert load_trial(path).false_stop == "suspected"
    confirmed = record_stop_assessment(path, status="confirmed", evidence_refs=["outcome.json"])
    assert load_trial(path).false_stop == "confirmed"
    assert suspected.exists() and confirmed.exists() and path.read_text() == original


def test_comparison_allows_code_images_on_same_pinned_base():
    original = _manifest().inputs
    left = original.model_copy(update={"runtime": original.runtime.model_copy(update={
        "base_image": "python@sha256:" + "a" * 64, "image": "sha256:" + "b" * 64,
        "packages": ("mana-agent==0.19.0", "pydantic==2.14.4"),
    })})
    right = left.model_copy(update={"runtime": left.runtime.model_copy(update={
        "image": "sha256:" + "c" * 64, "packages": ("mana-agent==0.20.0", "pydantic==2.14.4"),
    })})
    assert "runtime.image" in input_differences(left, right)
    assert input_differences(left, right, compare_builds=True) == []
    different_base = right.model_copy(update={"runtime": right.runtime.model_copy(update={
        "base_image": "python@sha256:" + "d" * 64,
    })})
    assert input_differences(left, different_base, compare_builds=True) == ["runtime.base_image"]


def test_provider_usage_does_not_promote_missing_tokens_to_measured_zero():
    from mana_agent.llm.providers.openai import usage

    metrics = usage({"cost": 0.02, "output_tokens": 0}).model_dump(exclude_unset=True)
    assert metrics["billed_cost_usd"] == 0.02
    assert metrics["output_tokens"] == 0
    assert "input_tokens" not in metrics
    assert "total_tokens" not in metrics
