"""Measure matched workloads through the production Gateway with offline providers."""
import asyncio
import json
import sys
from pathlib import Path
from threading import Lock
from time import perf_counter, sleep

import pytest

from mana_agent.approval.policy import set_approval_mode
from mana_agent.coding.facade import UnifiedCodingAgentFacade
from mana_agent.coding.internal_engine import InternalCodingEngine
from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
from mana_agent.coding.programmatic import ToolExecutionDispatcher
from mana_agent.coding.read_share import SharedReadCache
from mana_agent.config.settings import Settings
from mana_agent.gateway import AgentChatGateway
from mana_agent.llm.capabilities import ModelProfile, observation
from mana_agent.llm.engine import NativeLLMEngine
from mana_agent.llm.types import ModelResponse
from mana_agent.repository_evidence.tool_queue import ToolQueueStore

# Pytest prepends this file's directory, not tests/gateway, so sibling gateway
# fixtures are otherwise invisible when evals are collected on their own.
_GATEWAY_TESTS = Path(__file__).resolve().parents[1] / "gateway"
if str(_GATEWAY_TESTS) not in sys.path:
    sys.path.insert(0, str(_GATEWAY_TESTS))

from test_chat_gateway import _DummyAskService
from test_debug_plan_mode_contract import main_review, workflow_choice
from test_multidimensional_broadcast import _approve_if_needed

PROVIDER_DELAY = 0.015
SOURCE_DELAY = 0.025


def _peak_overlap(intervals):
    boundaries = [(row["start"], 1) for row in intervals]
    boundaries.extend((row["end"], -1) for row in intervals if row["end"] is not None)
    active = peak = 0
    for _, change in sorted(boundaries):
        active += change
        peak = max(active, peak)
    return peak


@pytest.mark.parametrize("mode", ["disabled", "adaptive", "full"])
@pytest.mark.parametrize("case", ["known", "unknown", "blocked", "route", "parallel"])
def test_measured_gateway(tmp_path, monkeypatch, mode, case, record_property):
    monkeypatch.setenv("MANA_HOME", str(tmp_path / "mana-home"))
    monkeypatch.setattr("mana_agent.commands.cli_internal.build_ask_service", lambda *a, **k: _DummyAskService())
    set_approval_mode("full_access")
    root = tmp_path / "checkout"
    root.mkdir()
    source = root / "app.py"
    before, after = "PREFIX = '/v1'\n", "PREFIX = '/api'\n"
    source.write_text(before)
    (root / "check.py").write_text("from app import PREFIX\nassert PREFIX == '/api'\n")
    paths = [f"input_{index}.py" for index in range(8)]
    if case == "parallel":
        for index, path in enumerate(paths):
            (root / path).write_text(f"VALUE = {index}\n")
    model_intervals, read_intervals, selections, mutations, checks, receipts = [], [], [], [], [], []
    trace_lock = Lock()
    started = None
    finish = ToolQueueStore.finish_operation

    def record_settlement(store, key, result, **options):
        settled = finish(store, key, result, **options)
        receipts.append({"key": key, "settled_at": perf_counter() - started,
                         "tool": result.tool_name, "status": result.status, "duration_ms": result.duration_ms,
                         "reused": bool(result.result.get("reused") or result.result.get("cache_hit"))})
        return settled

    read_source = ToolExecutionDispatcher._read_source

    def record_read(dispatcher, path, **options):
        if path not in paths:
            return read_source(dispatcher, path, **options)
        interval = {"path": path, "start": perf_counter() - started, "end": None}
        with trace_lock:
            read_intervals.append(interval)
        try:
            sleep(SOURCE_DELAY)
            return read_source(dispatcher, path, **options)
        finally:
            with trace_lock:
                interval["end"] = perf_counter() - started

    class OfflineAdapter:
        def __init__(self, role):
            self.role = role

        async def generate(self, request):
            interval = {"role": self.role, "start": perf_counter() - started, "end": None}
            with trace_lock:
                model_intervals.append(interval)
            try:
                await asyncio.sleep(PROVIDER_DELAY)
                if self.role == "main":
                    payload = json.loads(request.messages[-1].content)
                    decision = main_review(payload, "FINALIZE" if payload["point"] == "completion" else "CONTINUE")
                    return ModelResponse(content=json.dumps(decision))
                if self.role == "peer":
                    return ModelResponse(content=json.dumps({
                        "hypothesis": "The route prefix is stale.", "falsification": "PREFIX equals /api.",
                        "proposed_change": "Update PREFIX in app.py.",
                    }))
                return self.coding_decision(request)
            finally:
                with trace_lock:
                    interval["end"] = perf_counter() - started

        def coding_decision(self, request):
            results = [json.loads(m.content) for m in request.messages if m.role == "tool"]
            offered = {tool["name"] for tool in request.tools if "name" in tool}
            if source.read_text() == after and not mutations:
                mutations.append(perf_counter() - started)
            if len(selections) >= 10:
                raise AssertionError("fixture exceeded decision bound")
            if any(item.get("passed") is True for item in results):
                checks.append(perf_counter() - started)
                name, args = CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Verified prefix."}
            elif case == "blocked":
                name, args = CODING_RESULT_TOOL, {"disposition": "blocked", "summary": "Missing upstream contract.",
                                                "blocker_kind": "repository"}
            elif mutations:
                name, args = ISOLATED_CHECK_TOOL, {"argv": [sys.executable, "check.py"]}
            elif case == "parallel" and not selections:
                name, args = "repo_batch_read", {"files": paths}
            elif case == "unknown" and not selections:
                name, args = "repo_search", {"query": "PREFIX =", "paths": ["."], "glob": "*.py"}
            elif case == "route" and not selections:
                name, args = "read_file", {"path": "app.py"}
            elif case == "route" and "consult_peer" in offered and "consult_peer" not in selections:
                name, args = "consult_peer", {"question": "Why does /api fail?", "goal": "Resolve 404",
                                               "missing_fact": "route prefix", "wait_for_first": True}
            else:
                if case == "parallel":
                    assert [row["path"] for row in results[0]["files"]] == paths
                    assert all("VALUE =" in row["content"] for row in results[0]["files"])
                name, args = "write_file", {"path": "app.py", "content": after}
            selections.append(name)
            return ModelResponse(tool_calls=[{"id": f"step-{len(selections)}", "name": name, "args": args}])

    model_profile = ModelProfile(provider="openai", model_id="test-model", facts={
        key: observation(value, source="provider", confidence=1)
        for key, value in {
            "input_text": True, "output_text": True, "tool_calling": True,
            "native_structured_output": True, "context_window": 65536, "max_output_tokens": 1024,
        }.items()
    })

    def offline_model(role):
        engine = NativeLLMEngine(provider=model_profile.provider, model=model_profile.model_id, api_key="fixture",
                                 base_url="https://example.invalid", endpoint="responses",
                                 parameters={"stream": False}, adapter=OfflineAdapter(role))
        monkeypatch.setattr(engine, "profile", lambda *args, **kwargs: model_profile)
        return engine

    facade = UnifiedCodingAgentFacade(
        repo_root=root, default_mode="internal",
        internal_engine=InternalCodingEngine(
            model=model_profile.model_id, provider=model_profile.provider,
            llm_client=offline_model("coding"), programmatic_tool_calling_enabled=False,
        ))
    gateway = AgentChatGateway(root, coding_agent=True, coding_agent_instance=facade, agent_tools=False,
                               settings=Settings(
                                   MANA_CODING_BACKEND="internal",
                                   MANA_ADAPTIVE_MULTI_AGENT_ENABLED=mode != "disabled",
                                   MANA_AGENT_BROADCAST_ENABLED=mode != "disabled",
                                   MANA_AGENT_CONSULTATION_ENABLED=mode == "full",
                                   MANA_AGENT_MAX_CONCURRENT_MODEL_CALLS=4 if mode == "adaptive" else 13,
                               ))
    workflow = gateway.mode_workflow
    workflow.main_model = lambda: offline_model("main")
    peer_model = offline_model("peer")
    monkeypatch.setattr(workflow, "_advisory_model", lambda *args: peer_model)
    get_model = InternalCodingEngine._get_or_create_llm

    def require_offline_model(engine):
        assert isinstance(getattr(engine.llm_client, "adapter", None), OfflineAdapter)
        return get_model(engine)

    monkeypatch.setattr(InternalCodingEngine, "_get_or_create_llm", require_offline_model)
    monkeypatch.setattr(ToolQueueStore, "finish_operation", record_settlement)
    monkeypatch.setattr(ToolExecutionDispatcher, "_read_source", record_read)
    goal = "Fix the route prefix to /api and verify."
    if case == "known":
        goal += " app.py contains " + before
    session_id = gateway.create_new_session(frontend="test")
    started = perf_counter()
    try:
        result = workflow.start(session_id, goal, mode="debug", repair=True, workflow=workflow_choice(mode="debug"))
        result = _approve_if_needed(workflow, result)
        wall_seconds = perf_counter() - started
        workers = gateway._native_tool_workers
        shared_worker_peak = workers.status()["peak"] if workers else None
        admission = gateway._native_model_admission
        model_admission = admission.diagnostics() if admission else None
    finally:
        gateway.request_shutdown(source="offline_test")
    reads_before_edit = 0
    for name in selections:
        if name in {"write_file", "apply_patch"}:
            break
        if name in {"read_file", "repo_search", "repo_batch_read", "list_files", "find_symbols", "investigate_repository"}:
            reads_before_edit += 1
    with trace_lock:
        provider_trace = [dict(row) for row in model_intervals]
        read_trace = [dict(row) for row in read_intervals]
    profile = {"disabled": "B", "adaptive": "C", "full": "E"}.get(mode, mode)
    row = dict(profile=profile, case=case, mode=mode, status=result.status, elapsed=wall_seconds,
               first_observed_edit=next(iter(mutations), None), verified_at=next(iter(checks), None),
               calls=len(provider_trace), peer_calls=sum(span["role"] == "peer" for span in provider_trace),
               coding_calls=sum(span["role"] == "coding" for span in provider_trace),
               main_calls=sum(span["role"] == "main" for span in provider_trace),
               observed_model_peak=_peak_overlap(provider_trace), model_admission=model_admission,
               tool_calls=len(selections), reads_before_edit=reads_before_edit,
               first_settled_tool=min((receipt["settled_at"] for receipt in receipts), default=None),
               first_settled_source=min((span["end"] for span in read_trace if span["end"] is not None), default=None),
               first_committed_edit=min((receipt["settled_at"] for receipt in receipts
                                         if receipt["tool"] == "write_file" and receipt["status"] == "success"),
                                        default=None),
               observed_source_read_peak=_peak_overlap(read_trace),
               unique_source_executions=len({span["path"] for span in read_trace}),
               duplicate_source_executions=len(read_trace) - len({span["path"] for span in read_trace}),
               unique_receipts=len({receipt["key"] for receipt in receipts}),
               duplicate_settlements=len(receipts) - len({receipt["key"] for receipt in receipts}),
               reused_receipts=sum(receipt["reused"] for receipt in receipts),
               shared_worker_peak=shared_worker_peak, tool_receipts=receipts,
               selections=selections,
               solved=result.status == "success" and bool(checks) and source.read_text() == after,
               scripted_offline=True, configured_provider_delay_seconds=PROVIDER_DELAY,
               configured_source_delay_seconds=SOURCE_DELAY if case == "parallel" else None,
               production_provider_latency_measured=False)
    record_property("broadcast_sample", json.dumps(row))
    print(json.dumps(row))
    if case == "blocked":
        assert not row["solved"] and not mutations
    else:
        assert row["solved"], result.message
    if case == "known":
        assert row["peer_calls"] == 0 and selections[0] == "write_file"
    if case == "route" and mode == "full":
        assert row["peer_calls"] >= 1
    if case == "parallel":
        assert sorted(span["path"] for span in read_trace) == sorted(paths)
        assert row["first_settled_source"] < row["first_committed_edit"]


def test_shared_reads_reuse_identical_revision():
    cache = SharedReadCache()
    calls = {"count": 0}

    def runner():
        calls["count"] += 1
        return {"ok": True, "content": "print(1)"}

    key = cache.key(name="read_file", arguments={"path": "app.py"}, scope="app.py",
                    authorization="repository_read", worktree="/repo", revision="abc")
    first = cache.reuse_or_run(key, runner)
    second = cache.reuse_or_run(key, runner)
    assert first["ok"] is True
    assert second.get("shared_read") is True
    assert calls["count"] == 1
    cache.invalidate(worktree="/repo", paths=["app.py"])
    third = cache.reuse_or_run(key, runner)
    assert calls["count"] == 2
    assert third["ok"] is True
