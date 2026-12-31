"""Production-path coverage for cross-tool source reuse."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import threading

import pytest

from mana_agent.coding.adaptive_progress import AdaptiveProgress
from mana_agent.coding.programmatic import ToolExecutionDispatcher
from mana_agent.coding.read_share import (
    GIT_DIFF, GIT_HISTORY, WORKING_TREE, SourceCoverageIndex, SourceIdentity, SourceObservation,
    authorization_identity, coverage_for, merge_intervals, missing_intervals, reset_shared_state,
)
from mana_agent.coding.working_context import restore_retained_source
from mana_agent.context_cost.compression import engineering_projection
from mana_agent.multi_agent.tools import git_tools
from mana_agent.repository_evidence.observations import read_source, source_revision
from mana_agent.services.activity_context import activity_scope
from test_tool_runner_execution import supervised_tools as supervised_tools


@pytest.fixture(autouse=True)
def _reset_coverage():
    reset_shared_state()
    git_tools.reset_git_observation_cache()
    yield
    reset_shared_state()
    git_tools.reset_git_observation_cache()


def _dispatcher(root, child):
    dispatcher = ToolExecutionDispatcher.for_coding_task(repo_root=root, task_id=child.task_id)
    dispatcher.count_admitted_tools = True
    return dispatcher


def test_full_read_then_contained_range_reuses_without_progress_credit(supervised_tools, monkeypatch):
    from mana_agent.repository_evidence import observations

    root, _, _, child = supervised_tools
    (root / "app.py").write_text("".join(f"line {n}\n" for n in range(1, 12)), newline="\n")
    loads = []
    original = observations._source_bytes

    def count_read(checkout, path):
        loads.append(path)
        return original(checkout, path)

    monkeypatch.setattr(observations, "_source_bytes", count_read)
    with activity_scope(child):
        dispatcher = _dispatcher(root, child)
        first = dispatcher.dispatch("read_file", {"path": "app.py"}, call_id="full")
        subset = dispatcher.dispatch("read_file", {"path": "app.py", "start_line": 1, "end_line": 4}, call_id="subset")
    assert first["complete"] is True
    assert subset["content"].startswith("line 1\n") and subset["reused"]
    assert subset["execution"]["operation_id"] == "subset"
    assert first["execution"]["operation_id"] != subset["execution"]["operation_id"]
    assert loads == ["app.py"]
    progress = AdaptiveProgress()
    progress.observe_source_context("read_file", first, targets={"app.py"})
    assert progress.assess("read_file", {"path": "app.py", "start_line": 1, "end_line": 4}, subset,
                           goal="edit app.py", targets={"app.py"}).ineffective


@pytest.mark.parametrize("line_ending", [b"\n", b"\r\n"], ids=["lf", "crlf"])
def test_partial_overlap_reads_only_missing_lines(supervised_tools, monkeypatch, line_ending):
    from mana_agent.repository_evidence import observations

    root, _, _, child = supervised_tools
    raw = b"a\nb\nc\nd\ne\n".replace(b"\n", line_ending)
    (root / "app.py").write_bytes(raw)
    loads = []
    original = observations._source_bytes
    monkeypatch.setattr(observations, "_source_bytes", lambda checkout, path: loads.append(path) or original(checkout, path))
    with activity_scope(child):
        dispatcher = _dispatcher(root, child)
        first = dispatcher.dispatch("read_file", {"path": "app.py", "start_line": 1, "end_line": 3}, call_id="head")
        overlap = dispatcher.dispatch("read_file", {"path": "app.py", "start_line": 2, "end_line": 5}, call_id="tail")
    assert first["content"].encode() == line_ending.join((b"a", b"b", b"c", b""))
    assert overlap["content"].encode() == raw[len(b"a" + line_ending):]
    assert overlap["reused_source_lines"] == 2
    assert overlap["new_source_lines"] == 2
    assert overlap["bytes_read"] == len(raw) - len(b"a" + line_ending)
    assert overlap["file_size_bytes"] == len(raw)
    assert overlap["sha256"] == first["sha256"]
    assert loads == ["app.py"]


def test_adjacent_ranges_merge_into_contiguous_coverage(supervised_tools):
    root, _, _, child = supervised_tools
    (root / "app.py").write_bytes(b"a\nb\nc\nd\n")
    with activity_scope(child):
        dispatcher = _dispatcher(root, child)
        dispatcher.dispatch("read_file", {"path": "app.py", "start_line": 1, "end_line": 2}, call_id="left")
        dispatcher.dispatch("read_file", {"path": "app.py", "start_line": 3, "end_line": 4}, call_id="right")
        whole = dispatcher.dispatch("read_file", {"path": "app.py"}, call_id="whole")
    assert whole["content"] == "a\nb\nc\nd\n" and whole["reused"]
    assert merge_intervals([(1, 2), (3, 4)]) == [(1, 4)]
    assert missing_intervals((1, 4), [(1, 2)]) == [(3, 4)]


def test_read_file_then_read_symbol_reuses_body(supervised_tools, monkeypatch):
    from mana_agent.repository_evidence import observations

    root, _, _, child = supervised_tools
    (root / "app.py").write_text("def existing_function():\n    return 1\n")
    loads = []
    original = observations._source_bytes
    monkeypatch.setattr(observations, "_source_bytes", lambda checkout, path: loads.append(path) or original(checkout, path))
    with activity_scope(child):
        dispatcher = _dispatcher(root, child)
        dispatcher.dispatch("read_file", {"path": "app.py"}, call_id="file")
        symbol = dispatcher.dispatch("read_symbol", {"path": "app.py", "query": "existing_function"}, call_id="symbol")
    assert symbol["ok"] and "return 1" in symbol.get("content", "")
    assert loads == ["app.py"]


def test_read_symbol_then_read_file_reuses_source(supervised_tools):
    root, _, _, child = supervised_tools
    (root / "app.py").write_bytes(b"def existing_function():\n    return 1\n")
    with activity_scope(child):
        dispatcher = _dispatcher(root, child)
        symbol = dispatcher.dispatch("read_symbol", {"path": "app.py", "query": "existing_function"}, call_id="symbol")
        whole = dispatcher.dispatch("read_file", {"path": "app.py", "start_line": 1, "end_line": 2}, call_id="file")
    assert symbol["ok"]
    assert whole["content"] == "def existing_function():\n    return 1\n"
    assert whole.get("reused") or whole.get("reused_source_lines")


def test_single_read_satisfies_batch_read(supervised_tools):
    root, _, _, child = supervised_tools
    (root / "app.py").write_bytes(b"value = 1\n")
    with activity_scope(child):
        dispatcher = _dispatcher(root, child)
        dispatcher.dispatch("read_file", {"path": "app.py"}, call_id="one")
        batch = dispatcher.dispatch("repo_batch_read", {"files": ["app.py"]}, call_id="batch")
    assert batch["files"][0]["content"] == "value = 1\n"
    assert batch["files"][0].get("reused") or batch.get("reused")


def test_investigation_then_direct_read_reuses_coverage(supervised_tools):
    root, _, _, child = supervised_tools
    (root / "app.py").write_bytes(b"ready = True\n")
    child = replace(child, repository_id="repo")
    with activity_scope(child):
        dispatcher = _dispatcher(root, child)
        from mana_agent.coding.evidence_tools import CodingEvidenceTools
        from mana_agent.multi_agent.core.types import AgentRole
        from mana_agent.multi_agent.registry.agent_registry import AgentRegistry

        registry = AgentRegistry()
        actor_id = registry.find_by_role(AgentRole.CODING).agent_id
        board = SimpleNamespace(
            get_task=lambda task_id: SimpleNamespace(
                coding_assignment={"allowed_scope": ()}, forbidden_tools=(), allowed_tools=(),
                mode_workflow={}, primary_repository_id="repo", session_id="chat",
                owner_agent_id=actor_id, assigned_agent_ids=[actor_id], assigned_subagent_ids=[],
            ),
            update_task=lambda task_id, **kwargs: None,
        )
        dispatcher.evidence_tools = CodingEvidenceTools(
            board, child.task_id, root, dispatch=dispatcher.dispatch, remaining=None,
            charge=lambda: None, workspace_id=lambda: dispatcher.runner.workspace_id, realtime=True,
        )
        dispatcher.bind_runtime(
            registry=registry, actor_id=actor_id, task_id=child.task_id, taskboard=board,
        )
        investigated = dispatcher.dispatch("investigate_repository", {
            "objective": "Inspect app.py", "paths": ["app.py"],
            "requests": [{"tool": "read_file", "path": "app.py"}],
        }, call_id="invest")
        direct = dispatcher.dispatch("read_file", {"path": "app.py"}, call_id="direct")
        batched = dispatcher.dispatch("batch_read_files", {"files": ["app.py"]}, call_id="batch")
    observation = (investigated.get("observations") or [{}])[0].get("result") or investigated
    assert observation.get("content") == "ready = True\n" or investigated.get("ok")
    assert direct["content"] == "ready = True\n" and direct.get("reused")
    assert batched["files"][0]["content"] == "ready = True\n"


def test_cached_source_does_not_require_artifact_recovery(supervised_tools):
    root, _, _, child = supervised_tools
    (root / "app.py").write_bytes(b"alpha\nbeta\ngamma\n")
    child = replace(child, repository_id="repo")
    with activity_scope(child):
        dispatcher = _dispatcher(root, child)
        first = dispatcher.dispatch("read_file", {"path": "app.py"}, call_id="read")
        artifact = dispatcher.dispatch("context_read_artifact", {
            "path": "app.py", "line_start": 2, "line_end": 3,
        }, call_id="artifact")
    assert first["ok"]
    assert artifact["ok"] and artifact["content"] == "beta\ngamma\n"
    assert artifact.get("reused")


def test_compressed_context_restores_retained_source():
    original = {"ok": True, "path": "app.py", "content": "one\ntwo\nthree\nfour\nfive\n" * 80,
                "start_line": 1, "end_line": 400, "sha256": "a" * 64,
                "source_evidence": {"path": "app.py", "sha256": "a" * 64, "start_line": 1, "end_line": 400}}
    projected = engineering_projection(original, focus="edit app.py")
    assert projected.get("context_truncated") and projected.get("coverage") == "incomplete"
    assert "content" not in projected

    class Message:
        def __init__(self, content):
            self.content = content

        def model_copy(self, update):
            return Message(update["content"])

    restored, count = restore_retained_source(
        [Message(__import__("json").dumps(projected))],
        retained_rows=[{"path": "app.py", "sha256": "a" * 64, "start_line": 1, "end_line": 400,
                        "content": original["content"]}],
        focus_paths=("app.py",),
    )
    payload = __import__("json").loads(restored[0].content)
    assert count == 1 and payload["content"] == original["content"]
    assert payload.get("restored_from_retained")


def test_investigation_projection_keeps_child_order_and_restores_current_ranges_only():
    import json
    from mana_agent.llm.messages import ToolResultMessage

    text = "value = 1234\n" * 500
    observations = [
        {"index": index, "tool": "read_file", "result": {
            "ok": True, "path": f"file_{index}.py", "content": text, "start_line": 1, "end_line": 500,
            "total_lines": 500, "sha256": "a" * 64,
            "source_evidence": {"path": f"file_{index}.py", "sha256": "a" * 64, "excerpt": text},
            "execution": {"operation_id": f"read-{index}", "status": "success", "duration_ms": 10},
        }} for index in range(8)
    ]
    original = {"ok": True, "artifact_ref": "retained", "observations": observations}
    projection = engineering_projection(original)
    assert len(json.dumps(projection)) < len(json.dumps(original)) // 2
    assert [row["index"] for row in projection["observations"]] == list(range(8))
    assert [row["result"]["execution"]["operation_id"] for row in projection["observations"]] == [
        f"read-{index}" for index in range(8)
    ]
    assert original["observations"][0]["result"]["content"] == text
    messages, count = restore_retained_source(
        [ToolResultMessage(content=json.dumps(projection), tool_call_id="investigate")],
        retained_rows=[{"path": f"file_{index}.py", "sha256": digest, "start_line": 1,
                        "end_line": 500, "content": text} for index, digest in enumerate(("a" * 64, "b" * 64))],
    )
    rows = json.loads(messages[0].content)["observations"]
    assert count == 1 and rows[0]["result"]["content"] == text
    assert "content" not in rows[1]["result"]


def test_four_agents_coalesce_identical_source_reads(supervised_tools, monkeypatch):
    from mana_agent.repository_evidence import observations

    root, supervisor, parent, child = supervised_tools
    (root / "app.py").write_bytes(b"shared = 1\n")
    loads = []
    original = observations._source_bytes
    barrier = threading.Barrier(4)
    monkeypatch.setattr(observations, "_source_bytes", lambda checkout, path: loads.append(path) or original(checkout, path))

    def worker(index):
        with activity_scope(child):
            dispatcher = _dispatcher(root, child)
            barrier.wait(timeout=5)
            return dispatcher.dispatch("read_file", {"path": "app.py"}, call_id=f"agent-{index}")

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(worker, range(4)))
    assert all(row["content"] == "shared = 1\n" for row in results)
    assert len({row["execution"]["operation_id"] for row in results}) == 4
    assert loads.count("app.py") <= 2


def test_inflight_invalidation_does_not_repopulate_current_cache(tmp_path):
    index = SourceCoverageIndex()
    identity = SourceIdentity("ws", "repo", str(tmp_path), "app.py", WORKING_TREE, "auth")
    started = threading.Event()
    release = threading.Event()

    def runner():
        started.set()
        release.wait(timeout=5)
        index.remember(SourceObservation(identity, "b" * 64, (1, 2, 3, 4, 5), 1, 1, "stale\n", total_lines=1))
        return {"ok": True, "content": "stale\n"}

    thread = threading.Thread(target=lambda: index.single_flight((str(tmp_path), "app.py"), runner))
    thread.start()
    assert started.wait(timeout=5)
    index.invalidate(worktree=str(tmp_path), paths=["app.py"])
    release.set()
    thread.join(timeout=5)
    index.invalidate(worktree=str(tmp_path), paths=["app.py"])
    assert index.lookup(identity, 1, 1) is None


@pytest.mark.parametrize("changed", ["app.py", "different.py"])
def test_source_flight_is_not_reexecuted_after_invalidation(tmp_path, changed):
    from concurrent.futures import ThreadPoolExecutor

    index = SourceCoverageIndex()
    started, release = threading.Event(), threading.Event()
    attempts = []

    def runner():
        attempts.append("read")
        started.set()
        assert release.wait(5)
        return {"ok": True, "content": "observed"}

    with ThreadPoolExecutor(max_workers=1) as worker:
        future = worker.submit(index.single_flight, (str(tmp_path), ("app.py",)), runner)
        try:
            assert started.wait(5)
            index.invalidate(worktree=str(tmp_path), paths=[changed])
        finally:
            release.set()
        result = future.result(timeout=5)
    assert attempts == ["read"]
    assert result["ok"] is (changed == "different.py")


def test_equivalent_inflight_read_is_not_replayed_after_invalidation(tmp_path, monkeypatch):
    from concurrent.futures import Future, ThreadPoolExecutor
    from mana_agent.coding.read_share import SharedReadCache

    class ObservedFuture(Future):
        def result(self, timeout=None):
            joined.set()
            return super().result(timeout)

    cache = SharedReadCache()
    started, joined, release = threading.Event(), threading.Event(), threading.Event()
    calls = []
    key = cache.key(name="read_file", arguments={"path": "app.py"}, scope="app.py", authorization="same",
                    worktree=str(tmp_path), revision="one")
    monkeypatch.setattr("mana_agent.coding.read_share.Future", ObservedFuture)

    def read():
        calls.append("physical")
        started.set()
        assert release.wait(5)
        return {"ok": True, "content": "old revision"}

    with ThreadPoolExecutor(max_workers=2) as pool:
        owner = pool.submit(cache.reuse_or_run, key, read)
        try:
            assert started.wait(5)
            waiter = pool.submit(cache.reuse_or_run, key, read)
            assert joined.wait(5)
            cache.invalidate(worktree=str(tmp_path), paths=["app.py"])
        finally:
            release.set()
        assert owner.result(timeout=5)["error_code"] == "STALE_SOURCE_OBSERVATION"
        assert waiter.result(timeout=5)["error_code"] == "STALE_SOURCE_OBSERVATION"
    assert calls == ["physical"]


def test_external_modification_invalidates_reuse(supervised_tools):
    root, _, _, child = supervised_tools
    source = root / "app.py"
    source.write_bytes(b"before\n")
    with activity_scope(child):
        dispatcher = _dispatcher(root, child)
        first = dispatcher.dispatch("read_file", {"path": "app.py"}, call_id="before")
        source.write_bytes(b"after\n")
        second = dispatcher.dispatch("read_file", {"path": "app.py"}, call_id="after")
    assert first["content"] == "before\n"
    assert second["content"] == "after\n" and not second.get("reused")


def test_same_path_in_different_worktrees_does_not_leak(tmp_path):
    left, right = tmp_path / "left", tmp_path / "right"
    left.mkdir(); right.mkdir()
    (left / "app.py").write_text("left\n")
    (right / "app.py").write_text("right\n")
    left_index = coverage_for(str(left), "chat")
    right_index = coverage_for(str(right), "chat")
    identity = SourceIdentity("ws", "repo", str(left), "app.py", WORKING_TREE, "auth", "chat")
    left_index.remember(SourceObservation(identity, "c" * 64, (1, 1, 1, 1, 1), 1, 1, "left\n", total_lines=1))
    other = SourceIdentity("ws", "repo", str(right), "app.py", WORKING_TREE, "auth", "chat")
    assert right_index.lookup(other, 1, 1) is None
    assert left_index.lookup(identity, 1, 1)["content"] == "left\n"


def test_authorization_scopes_do_not_share_coverage():
    left = authorization_identity(worktree="/wt", scope=("src",), conversation_id="chat")
    right = authorization_identity(worktree="/wt", scope=("docs",), conversation_id="chat")
    assert left != right
    index = SourceCoverageIndex()
    identity = SourceIdentity("ws", "repo", "/wt", "src/app.py", WORKING_TREE, left, "chat")
    index.remember(SourceObservation(identity, "d" * 64, (1, 1, 1, 1, 1), 1, 1, "ok\n", total_lines=1))
    denied = SourceIdentity("ws", "repo", "/wt", "src/app.py", WORKING_TREE, right, "chat")
    assert index.lookup(denied, 1, 1) is None


def test_git_history_and_diff_are_distinct_from_working_tree(tmp_path):
    index = SourceCoverageIndex()
    working = SourceIdentity("ws", "repo", str(tmp_path), "app.py", WORKING_TREE, "auth")
    history = SourceIdentity("ws", "repo", str(tmp_path), "app.py", GIT_HISTORY, "auth")
    diff = SourceIdentity("ws", "repo", str(tmp_path), "app.py", GIT_DIFF, "auth")
    index.remember(SourceObservation(working, "e" * 64, (1, 1, 1, 1, 1), 1, 1, "now\n", total_lines=1))
    assert index.lookup(history, 1, 1) is None
    assert index.lookup(diff, 1, 1) is None
    assert index.lookup(working, 1, 1)["content"] == "now\n"


@pytest.mark.parametrize("line_ending", [b"\n", b"\r\n"], ids=["lf", "crlf"])
def test_truncated_source_requires_additional_coverage(tmp_path, line_ending):
    first_line = b"one" + line_ending
    remaining = line_ending.join((b"two", b"three", b""))
    (tmp_path / "app.py").write_bytes(first_line + remaining)
    first = read_source(tmp_path, "app.py", max_chars=len(first_line))
    assert first["truncated"] and first["content"].encode() == first_line
    rest = read_source(tmp_path, "app.py", start_line=2, end_line=3)
    assert rest["content"].encode() == remaining and not rest.get("reused")


def test_repeated_shell_inspection_reuses_retained_source(supervised_tools):
    root, _, _, child = supervised_tools
    (root / "app.py").write_text("inspect = 1\n")
    with activity_scope(child):
        dispatcher = _dispatcher(root, child)
        dispatcher.dispatch("read_file", {"path": "app.py"}, call_id="read")
        shell = dispatcher.dispatch("run_command", {"argv": ["cat", "app.py"]}, call_id="cat")
    assert shell.get("reused") and "inspect = 1" in str(shell.get("stdout") or shell.get("content") or "")


def test_reused_observation_receives_zero_duplicate_progress_credit(tmp_path):
    (tmp_path / "app.py").write_text("value = 1\n")
    first = read_source(tmp_path, "app.py")
    progress = AdaptiveProgress()
    assert progress.assess("read_file", {"path": "app.py"}, first, goal="edit app.py", targets={"app.py"}).meaningful
    reused = {**first, "reused": True, "reused_source_lines": 1, "new_source_lines": 0}
    again = progress.assess("read_symbol", {"path": "app.py", "query": "value"}, reused,
                            goal="edit app.py", targets={"app.py"})
    assert again.ineffective


def test_main_guidance_observes_cross_tool_coverage():
    from mana_agent.coding.working_context import coverage_observation
    from mana_agent.coding.supervision import MAIN_CODING_SUPERVISION_INSTRUCTION

    progress = AdaptiveProgress()
    progress.edit_sources["src/cli/cli_os_detect.c"] = [1, 2, 3, 4, 5]
    progress.edit_ranges["src/cli/cli_os_detect.c"] = [[1, 371]]
    progress.cross_tool_equivalent_requests = 3
    observation = coverage_observation(progress, type("State", (), {"changed_files": []})())
    assert observation["unique_files_observed"] == 1
    assert observation["cross_tool_equivalent_requests"] == 3
    assert "START_EDIT" in MAIN_CODING_SUPERVISION_INSTRUCTION
    assert "cross-tool equivalent" in MAIN_CODING_SUPERVISION_INSTRUCTION


def test_provider_tool_results_keep_independent_receipts(supervised_tools):
    root, _, _, child = supervised_tools
    (root / "app.py").write_text("same\n")
    with activity_scope(child):
        dispatcher = _dispatcher(root, child)
        first = dispatcher.dispatch("read_file", {"path": "app.py"}, call_id="call-a")
        second = dispatcher.dispatch("read_file", {"path": "app.py"}, call_id="call-b")
    assert first["execution"]["operation_id"] == "call-a"
    assert second["execution"]["operation_id"] == "call-b"
    assert second.get("reused") or second.get("cache_hit")


@pytest.mark.parametrize("line_ending", [b"\n", b"\r\n"], ids=["lf", "crlf"])
def test_resume_restores_retained_ranges(supervised_tools, line_ending):
    root, _, _, child = supervised_tools
    raw = line_ending.join((b"keep", b"this", b""))
    (root / "app.py").write_bytes(raw)
    with activity_scope(child):
        dispatcher = _dispatcher(root, child)
        first = dispatcher.dispatch("read_file", {"path": "app.py"}, call_id="saved")
        reset_shared_state()
        resumed = _dispatcher(root, child)
        resumed.read_cache.remember_source(first)
        again = resumed.dispatch("read_file", {"path": "app.py", "start_line": 2, "end_line": 2}, call_id="resume")
    assert again["content"].encode() == b"this" + line_ending and again.get("reused")
    assert again["bytes_read"] == len(b"this" + line_ending)
    assert again["file_size_bytes"] == len(raw)
    assert again["sha256"] == first["sha256"]


def test_repeated_git_metadata_reuses_root_and_counts_subprocesses(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    import subprocess
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True, capture_output=True)
    (repo / "README.md").write_text("hello\n")
    subprocess.run(["git", "add", "README.md"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)
    git_tools.reset_git_observation_cache()
    before = git_tools.git_subprocess_count()
    first = git_tools.resolve_repo_root(repo)
    mid = git_tools.git_subprocess_count()
    second = git_tools.resolve_repo_root(repo / "README.md")
    after = git_tools.git_subprocess_count()
    assert first == second == repo.resolve()
    assert mid == before + 1
    assert after == mid
    git_tools.status(repo_path=repo)
    git_tools.diff(repo_path=repo)
    assert git_tools.git_subprocess_count() > after


def test_cli_os_detect_reproduction_reuses_current_source(supervised_tools, monkeypatch):
    from mana_agent.repository_evidence import observations

    root, _, _, child = supervised_tools
    target = root / "src" / "cli"
    target.mkdir(parents=True)
    body = "".join(f"int line_{n}(void) {{ return {n}; }}\n" for n in range(1, 372))
    (target / "cli_os_detect.c").write_text(body)
    loads = []
    original = observations._source_bytes
    monkeypatch.setattr(observations, "_source_bytes", lambda checkout, path: loads.append(path) or original(checkout, path))
    child = replace(child, repository_id="repo")
    with activity_scope(child):
        dispatcher = _dispatcher(root, child)
        full = dispatcher.dispatch("read_file", {
            "path": "src/cli/cli_os_detect.c", "start_line": 1, "end_line": 371,
        }, call_id="full")
        subset = dispatcher.dispatch("read_file", {
            "path": "src/cli/cli_os_detect.c", "start_line": 1, "end_line": 140,
        }, call_id="subset")
        artifact = dispatcher.dispatch("context_read_artifact", {
            "path": "src/cli/cli_os_detect.c", "line_start": 20, "line_end": 90,
        }, call_id="artifact")
    assert full["end_line"] == 371
    assert subset["reused"] and subset["end_line"] == 140
    assert artifact["ok"] and artifact.get("reused")
    assert loads == ["src/cli/cli_os_detect.c"]


def test_empty_file_coverage_is_reusable(tmp_path):
    (tmp_path / "empty.py").write_text("")
    first = read_source(tmp_path, "empty.py")
    assert first["complete"] and first["total_lines"] == 0
    revision = source_revision(tmp_path, "empty.py")
    reused = read_source(tmp_path, "empty.py", retained=({
        **first, "source_revision": list(revision), "start_line": 1, "end_line": 0,
    },))
    assert reused["content"] == "" and reused.get("reused")


def test_git_history_and_diff_do_not_satisfy_working_tree_reads(supervised_tools):
    import subprocess

    root, _, _, child = supervised_tools
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True, capture_output=True)
    source = root / "app.py"
    source.write_bytes(b"committed\n")
    subprocess.run(["git", "add", "app.py"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=root, check=True, capture_output=True)
    source.write_bytes(b"working\n")
    history = git_tools.show(repo_path=root, revision="HEAD:app.py")
    diff = git_tools.diff(repo_path=root, path="app.py")
    with activity_scope(child):
        dispatcher = _dispatcher(root, child)
        current = dispatcher.dispatch("read_file", {"path": "app.py"}, call_id="working")
        dispatcher.dispatch("run_command", {"argv": ["git", "show", "HEAD:app.py"]}, call_id="history")
        dispatcher.dispatch("run_command", {"argv": ["git", "diff", "--", "app.py"]}, call_id="diff")
        again = dispatcher.dispatch("read_file", {"path": "app.py"}, call_id="again")
    history_text = str(history.get("stdout") or history.get("content") or history)
    diff_text = str(diff.get("stdout") or diff.get("content") or diff)
    assert "committed" in history_text
    assert "working" in diff_text or "committed" in diff_text
    assert current["content"] == "working\n"
    assert again["content"] == "working\n" and again.get("reused")
    identity = dispatcher._source_identity("app.py")
    hit = dispatcher._coverage_index().lookup(identity, 1, 1)
    assert hit is not None and hit["content"] == "working\n"


def test_broadcast_coverage_delta_is_discoverable_without_file_content(supervised_tools):
    root, _, parent, child = supervised_tools
    (root / "app.py").write_bytes(b"shared = 1\n")
    with activity_scope(child):
        dispatcher = _dispatcher(root, child)
        first = dispatcher.dispatch("read_file", {"path": "app.py"}, call_id="producer")
        peer = ToolExecutionDispatcher.for_coding_task(repo_root=root, task_id=child.task_id)
        peer.count_admitted_tools = True
        peer._ingest_coverage_deltas()
        discovered = peer._coverage_index().discovered(worktree=str(root), path="app.py")
        second = peer.dispatch("read_file", {"path": "app.py"}, call_id="consumer")
    assert first["content"] == "shared = 1\n"
    assert second["content"] == "shared = 1\n" and (second.get("reused") or second.get("cache_hit"))
    assert all("content" not in row for row in discovered)
    delta = coverage_for(str(root), "chat").publish_delta(
        SourceObservation(
            SourceIdentity("ws", "repo", str(root), "app.py", WORKING_TREE, "scope", "chat"),
            "f" * 64, (1, 1, 1, 1, 1), 1, 1, "shared = 1\n", total_lines=1,
        )
    )
    assert "content" not in delta and delta["authorization_scope"] == "scope"
