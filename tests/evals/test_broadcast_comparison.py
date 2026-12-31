"""Measure matched workloads through the production Gateway with offline providers."""
import asyncio
import json
import sys
from pathlib import Path
from threading import Barrier, Event, Lock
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
from mana_agent.tool_runtime.registry import ToolRegistration, ToolSnapshot, tool_key
from ci_wait import ci_wait_seconds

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


@pytest.mark.parametrize(("model_limit", "tool_limit"), [(13, 8), (4, 2)])
def test_gateway_mission_uses_real_role_and_tool_capacity(tmp_path, monkeypatch, model_limit, tool_limit):
    """Drive the full-runtime acceptance gate through actual Gateway role and tool admission."""
    from mana_agent.services.activity_context import current_activity_context

    monkeypatch.setenv("MANA_HOME", str(tmp_path / "mana-home"))
    monkeypatch.setattr("mana_agent.commands.cli_internal.build_ask_service", lambda *a, **k: _DummyAskService())
    set_approval_mode("full_access")
    root = tmp_path / "checkout"
    root.mkdir()
    letters = "abcd"
    for letter in letters:
        for path in (f"{letter}.py", f"{letter}_contract.py"):
            (root / path).write_text("VALUE = 1\n")
    reviewed = {"main-1", *(f"coding-{index}" for index in range(1, 5)),
                *(f"tools-{index}" for index in range(1, 9))}
    role_barrier = Event()
    at_barrier = set()
    tool_barrier = Barrier(tool_limit)
    calls = {}
    first_reads = set()
    lock = Lock()

    async def admit_role():
        if model_limit != 13 or role_barrier.is_set():
            return
        activity = current_activity_context()
        assert activity is not None
        with lock:
            at_barrier.add(activity.model_slot)
            if at_barrier == reviewed:
                role_barrier.set()
        assert await asyncio.to_thread(role_barrier.wait, ci_wait_seconds(12)), f"Missing roles: {reviewed - at_barrier}"

    read_source = ToolExecutionDispatcher._read_source

    def read_with_barrier(dispatcher, path, **options):
        with lock:
            first = path not in first_reads
            first_reads.add(path)
        if first and path in {f"{letter}{suffix}.py" for letter in letters for suffix in ("", "_contract")}:
            tool_barrier.wait(timeout=ci_wait_seconds(12))
        return read_source(dispatcher, path, **options)

    monkeypatch.setattr(ToolExecutionDispatcher, "_read_source", read_with_barrier)

    class Adapter:
        def __init__(self, role):
            self.role = role

        async def generate(self, request):
            if self.role == "main":
                proposal = json.loads(request.messages[-1].content)
                point = proposal["point"]
                if point == "stalled":
                    await admit_role()
                decision = main_review(proposal, "FINALIZE" if point == "completion" else "CONTINUE")
                if point == "mission":
                    decision["independent_assignments"] = [
                        {"local_id": letter, "goal": f"Set [{letter}] to two.", "files": [f"{letter}.py"]}
                        for letter in letters
                    ]
                return ModelResponse(content=json.dumps(decision))
            if self.role == "tools":
                await admit_role()
                return ModelResponse(content=json.dumps({
                    "hypothesis": "The module should expose VALUE = 2.",
                    "falsification": "Import the module and inspect VALUE.",
                }))
            activity = current_activity_context()
            goal = workflow.board.get_task(activity.task_id).user_request
            letter = next((letter for letter in letters if f"Set [{letter}] to two." == goal), "")
            with lock:
                index = calls.get(activity.task_id, 0)
                calls[activity.task_id] = index + 1
            assert index < 14

            def select(name, arguments, suffix=""):
                return {"id": f"{activity.model_slot}-{index}{suffix}", "name": name, "args": arguments}

            if not letter:
                chosen = [select("list_files", {"path": "."})]
            elif index == 0:
                chosen = [select("read_file", {"path": f"{letter}{suffix}.py"}, suffix)
                          for suffix in ("", "_contract")]
            else:
                consultation_turn = 7 if letter == "a" and model_limit == 13 else 1
                if index < consultation_turn:
                    chosen = [select("read_file", {"path": f"{letter}.py"})]
                elif index == consultation_turn:
                    first = letters.index(letter) * 2
                    peers = [slot.agent_id for slot in gateway._coding_pool.capacity.tools[first:first + 2]]
                    chosen = [select("consult_peer", {
                        "goal": goal, "question": f"How should the {letter} contract be checked?",
                        "missing_fact": f"A focused check for {letter}.py", "peer_agent_ids": peers,
                    })]
                elif index == consultation_turn + 1:
                    await admit_role()
                    chosen = [select("write_file", {"path": f"{letter}.py", "content": "VALUE = 2\n"})]
                elif index == consultation_turn + 2:
                    chosen = [select(ISOLATED_CHECK_TOOL, {
                        "argv": [sys.executable, "-c", f"import {letter}; assert {letter}.VALUE == 2"],
                    })]
                else:
                    assert any(json.loads(message.content).get("passed") for message in request.messages if message.role == "tool")
                    chosen = [select(CODING_RESULT_TOOL, {"disposition": "complete", "summary": f"{letter}.py verified"})]
            return ModelResponse(tool_calls=chosen)

    profile = ModelProfile(provider="openai", model_id="offline-mission", facts={
        key: observation(value, source="provider", confidence=1) for key, value in {
            "input_text": True, "output_text": True, "tool_calling": True, "native_structured_output": True,
            "context_window": 65536, "max_output_tokens": 1024,
        }.items()
    })

    def model(role):
        engine = NativeLLMEngine(provider=profile.provider, model=profile.model_id, api_key="fixture",
                                 base_url="https://example.invalid", endpoint="responses",
                                 parameters={"stream": False}, adapter=Adapter(role))
        monkeypatch.setattr(engine, "profile", lambda *args, **kwargs: profile)
        return engine

    coder = model("coding")
    facade = UnifiedCodingAgentFacade(
        repo_root=root, default_mode="internal",
        internal_engine=InternalCodingEngine(model=profile.model_id, provider=profile.provider,
                                             llm_client=coder, programmatic_tool_calling_enabled=False),
    )
    gateway = AgentChatGateway(root, coding_agent=True, coding_agent_instance=facade, agent_tools=False,
                               settings=Settings(MANA_CODING_BACKEND="internal", MANA_CODING_SLOTS=4,
                                                 MANA_TOOLS_MODEL_SLOTS=8, MANA_AGENT_CONSULTATION_ENABLED=True,
                                                 MANA_AGENT_MAX_CONCURRENT_MODEL_CALLS=model_limit,
                                                 MANA_AGENT_MAX_CONCURRENT_TOOLS=tool_limit))
    workflow = gateway.mode_workflow
    workflow.main_model = lambda: model("main")
    tools_model = model("tools")
    monkeypatch.setattr(workflow, "_advisory_model", lambda *args: tools_model)
    get_model = InternalCodingEngine._get_or_create_llm

    def require_offline(engine):
        assert isinstance(getattr(engine.llm_client, "adapter", None), Adapter)
        return get_model(engine)

    monkeypatch.setattr(InternalCodingEngine, "_get_or_create_llm", require_offline)
    try:
        session_id = gateway.create_new_session(frontend="test")
        result = workflow.start(session_id, "Update and verify four modules.", mode="auto", repair=True,
                                workflow=workflow_choice())
        result = _approve_if_needed(workflow, result)
        assert result.status == "success", result.message
        assert all((root / f"{letter}.py").read_text() == "VALUE = 2\n" for letter in letters)
        assert gateway._native_tool_workers.status()["peak"] == tool_limit
        model_status = gateway._native_model_admission.diagnostics()
        assert model_status["peak"] <= model_limit
        if model_limit == 13:
            assert at_barrier == reviewed
            assert model_status["peak"] == 13
    finally:
        role_barrier.set()
        tool_barrier.abort()
        gateway.request_shutdown(source="offline_test")


def _delivery_inventory(registrations, offered, receipts, consumed, sibling_inputs, events):
    """Describe this Gateway run using the actual binding, not catalog membership as proof."""
    from mana_agent.coding.runtime_observations import SOURCE_OBSERVATION_TOOLS
    from mana_agent.tool_runtime.providers import builtin_tools

    definitions = {item.identity: item for item in builtin_tools().list()}
    definitions.update({item.identity: item for item in registrations.values()})
    by_job = {event["job_id"]: event for event in events if event["topic"] == "tool.result"}
    rows = []
    for item in sorted(definitions.values(), key=lambda entry: entry.name):
        name = tool_key(item.name)
        binding = registrations.get(name)
        admitted = binding is not None and binding.identity == item.identity and name in offered
        observed = [row for row in receipts if row["tool"] == name and admitted]
        for spelling in (item.name, *item.aliases):
            selected = [row for row in observed if row["spelling"] == spelling]
            own_inputs = [consumed[(row["task_id"], row["attempt_id"], row["call_id"])]
                          for row in selected if (row["task_id"], row["attempt_id"], row["call_id"]) in consumed]
            siblings = [consumer for row in selected if row["key"] in by_job
                        for consumer in sibling_inputs.get(by_job[row["key"]]["event_id"], [])
                        if consumer["task_id"] != row["task_id"] and consumer["actor_id"] != row["actor_id"]]
            rows.append({
                "name": spelling, "canonical": name, "registration": item.identity,
                "revision": item.revision, "surfaces": sorted(item.surfaces), "effect": item.effect,
                "binding": "extension" if item.provider == "fixture" else "native" if binding else "other",
                "offered": admitted, "receipts": [row["key"] for row in selected],
                "events": [by_job[row["key"]]["event_id"] for row in selected if row["key"] in by_job],
                "input_calls": [row["call_id"] for row in own_inputs],
                "owner_inputs": own_inputs,
                "sibling_inputs": siblings,
                "sibling_policy": ("versioned_literal_source" if name in SOURCE_OBSERVATION_TOOLS
                                   else "registered_fields" if item.broadcast_fields
                                   else "scoped_receipt_facts" if item.repository and item.effect in {"command", "mutation"}
                                   else "status_only"),
                "negative_recipient": "pending", "replay": "pending",
                "remaining": ("downstream use still requires a scenario assertion" if siblings
                              else "sibling consumption pending" if own_inputs else "no observed model input"
                              if admitted else "outside the offered assignment"),
            })
    return rows


@pytest.mark.parametrize("mode", ["disabled", "adaptive", "full"])
@pytest.mark.parametrize("case", ["known", "unknown", "blocked", "route", "parallel", "repeated",
                                 "mixed_review", "mission_overlap", "single_permit", "extension"])
@pytest.mark.parametrize("sample", [1, 2, 3])
def test_measured_gateway(tmp_path, monkeypatch, mode, case, sample, record_property):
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
    registrations, offered_names, consumed_calls, sibling_inputs = {}, set(), {}, {}
    if case == "extension":
        from mana_agent.tool_runtime import providers

        extension = ToolRegistration(
            name="fixture_observation", description="Return the offline fixture's expected prefix.",
            provider="fixture", category="extension", capability="context", effect="read_only",
            schema={"type": "object", "properties": {}, "additionalProperties": False},
            output={"type": "object", "properties": {"prefix": {"type": "string"}}},
            broadcast_fields=("prefix",),
            surfaces=frozenset({"coding"}), lane_capabilities=("context",),
        )
        catalog = ToolSnapshot.build(1, (*providers.builtin_tools().list(), extension))
        monkeypatch.setattr(providers, "builtin_tools", lambda: catalog)

        def fixture_observation():
            return {"ok": True, "prefix": "/api"}

        fixture_observation.tool_registration = extension
    review_open = Event()
    gated_operation_settled = Event()
    cleanup_started, cleanup_finished = Event(), Event()
    started = None
    finish = ToolQueueStore.finish_operation

    def record_settlement(store, key, result, **options):
        settled = finish(store, key, result, **options)
        receipts.append({"key": key, "settled_at": perf_counter() - started,
                         "tool": result.tool_name, "status": result.status, "duration_ms": result.duration_ms,
                         "call_id": result.tool_call_id, "spelling": result.tool_name,
                         "task_id": result.task_id, "attempt_id": result.attempt_id,
                         "actor_id": result.requested_by_agent_id,
                         "reused": bool(result.result.get("reused") or result.result.get("cache_hit")),
                         "joined_inflight": result.result.get("joined_inflight") is True})
        if (case == "mixed_review" and result.tool_call_id == "independent-read" and result.status == "success"
                or case == "mission_overlap" and result.tool_name == "write_file" and result.status == "success"):
            assert review_open.is_set()
            gated_operation_settled.set()
        return settled

    read_source = ToolExecutionDispatcher._read_source

    def record_read(dispatcher, path, **options):
        if case == "mixed_review" and path == "check.py":
            assert review_open.wait(ci_wait_seconds(8)), "The sensitive-action review never started"
        if path not in paths and not (case == "repeated" and path == "app.py"):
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
                    if case == "single_permit" and payload["point"] == "mission":
                        review_open.set()
                        try:
                            await asyncio.Event().wait()
                        finally:
                            cleanup_started.set()
                            await asyncio.sleep(0)
                            cleanup_finished.set()
                    if (case == "mixed_review" and payload["point"] == "sensitive_action"
                            or case == "mission_overlap" and payload["point"] == "mission"):
                        review_open.set()
                        assert await asyncio.to_thread(gated_operation_settled.wait, 8)
                        if case == "mixed_review":
                            assert source.read_text() == before
                            return ModelResponse(content=json.dumps(main_review(
                                payload, "REPLAN", "Preserve app.py and repair the prefix in place.",
                            )))
                        assert source.read_text() == after
                    decision = main_review(payload, "FINALIZE" if payload["point"] == "completion" else "CONTINUE")
                    return ModelResponse(content=json.dumps(decision))
                if self.role == "peer":
                    return ModelResponse(content=json.dumps({
                        "hypothesis": "The route prefix is stale.", "falsification": "PREFIX equals /api.",
                        "proposed_change": "Update PREFIX in app.py.",
                    }))
                if case == "mission_overlap" and not selections:
                    assert await asyncio.to_thread(review_open.wait, 8)
                if case == "single_permit" and not selections and mode != "disabled":
                    assert cleanup_started.is_set() and cleanup_finished.is_set()
                return self.coding_decision(request)
            finally:
                with trace_lock:
                    interval["end"] = perf_counter() - started

        def coding_decision(self, request):
            from mana_agent.services.activity_context import current_activity_context

            activity = current_activity_context()
            task_id = activity.task_id if activity else ""
            attempt_id = activity.attempt_id if activity else ""
            results = [json.loads(m.content) for m in request.messages if m.role == "tool"]
            offered = {tool["name"] for tool in request.tools if "name" in tool}
            offered_names.update(offered)
            for message in request.messages:
                if message.role == "tool":
                    consumed_calls.setdefault((task_id, attempt_id, message.tool_call_id), {
                        "call_id": message.tool_call_id,
                        "request_id": request.request_id, "received_at": perf_counter() - started,
                        "fields": sorted(json.loads(message.content)),
                    })
                if activity and (message.message_id or "").startswith("shared-observation:"):
                    event_id = message.message_id.removeprefix("shared-observation:")
                    consumer = gateway._lane_coordinator.taskboard.get_task(task_id)
                    sibling_inputs.setdefault(event_id, []).append({
                        "task_id": task_id, "attempt_id": attempt_id, "actor_id": consumer.owner_agent_id,
                        "request_id": request.request_id,
                        "fields": sorted(json.loads(message.content.split("\n", 1)[1])),
                    })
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
            elif case == "extension" and not selections:
                assert "fixture_observation" in offered
                name, args = "fixture_observation", {}
            elif case == "repeated" and len(selections) < 2:
                name, args = "read_file", {"path": "app.py"}
            elif case == "mixed_review" and not selections:
                selections.extend(("apply_patch", "read_file"))
                return ModelResponse(tool_calls=[
                    {"id": "protected-delete", "name": "apply_patch",
                     "args": {"patch": "*** Begin Patch\n*** Delete File: app.py\n*** End Patch"}},
                    {"id": "independent-read", "name": "read_file", "args": {"path": "check.py"}},
                ])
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
                if case == "mixed_review":
                    assert results[0]["error_code"] == "MAIN_REVIEW" and results[0]["executed"] == 0
                    assert "from app import PREFIX" in results[1]["content"]
                if case == "extension":
                    assert results[0]["prefix"] == "/api"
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
            extra_tools={"fixture_observation": fixture_observation} if case == "extension" else {},
            llm_client=offline_model("coding"), programmatic_tool_calling_enabled=False,
        ))
    gateway = AgentChatGateway(root, coding_agent=True, coding_agent_instance=facade, agent_tools=False,
                               settings=Settings(
                                   MANA_CODING_BACKEND="internal",
                                   MANA_ADAPTIVE_MULTI_AGENT_ENABLED=mode != "disabled",
                                   MANA_AGENT_BROADCAST_ENABLED=mode != "disabled",
                                   MANA_AGENT_CONSULTATION_ENABLED=mode == "full",
                                   MANA_AGENT_MAX_CONCURRENT_MODEL_CALLS=(
                                       1 if case == "single_permit" else 4 if mode == "adaptive" else 13
                                   ),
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
    bind = ToolExecutionDispatcher.bind_runtime

    def observe_binding(dispatcher, **options):
        runner = bind(dispatcher, **options)
        registrations.update(runner.authority.registrations)
        return runner

    monkeypatch.setattr(ToolExecutionDispatcher, "bind_runtime", observe_binding)
    if case == "single_permit":
        from contextlib import asynccontextmanager
        from mana_agent.services.activity_context import current_activity_context

        permit = NativeLLMEngine._provider_permit

        @asynccontextmanager
        async def hold_coding_until_mission_is_admitted(engine, request):
            context = current_activity_context()
            if context and context.model_slot.startswith("coding-") and not selections:
                assert await asyncio.to_thread(review_open.wait, 8)
            async with permit(engine, request) as delay:
                yield delay

        monkeypatch.setattr(NativeLLMEngine, "_provider_permit", hold_coding_until_mission_is_admitted)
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
        if mode == "full" and sample == 1:
            from mana_agent.multi_agent.communication.broadcast import BroadcastScope

            hub = gateway._broadcast_hub
            root_id = result.data["task_id"]
            events = hub.snapshot(BroadcastScope(hub.workspace_id, root_id), limit=500)["events"]
            inventory = _delivery_inventory(registrations, offered_names, receipts, consumed_calls, sibling_inputs, events)
            if case == "extension":
                extension_row, = [item for item in inventory if item["name"] == "fixture_observation"]
                assert extension_row["receipts"] and extension_row["events"] and extension_row["input_calls"]
            print(json.dumps({"case": case, "runtime_tool_coverage": inventory}))
    finally:
        gated_operation_settled.set()
        review_open.set()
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
    for receipt in receipts:
        consumer = consumed_calls.get((receipt["task_id"], receipt["attempt_id"], receipt["call_id"]))
        if consumer:
            receipt["consumer_latency_seconds"] = consumer["received_at"] - receipt["settled_at"]
    row = dict(profile=profile, case=case, sample=sample, mode=mode, status=result.status, elapsed=wall_seconds,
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
               joined_receipts=sum(receipt["joined_inflight"] for receipt in receipts),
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
    if case == "single_permit" and mode != "disabled":
        assert row["observed_model_peak"] == 1
        assert model_admission["active"] == model_admission["queued"] == 0
        assert cleanup_finished.is_set()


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
