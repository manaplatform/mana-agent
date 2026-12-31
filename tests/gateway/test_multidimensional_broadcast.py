"""Production-path contracts for adaptive broadcast, slots, and simple-task cost."""

from __future__ import annotations

import getpass
import json
import sys
from threading import Lock

import pytest

from ci_wait import ci_wait_seconds

from mana_agent.approval.policy import set_approval_mode
from mana_agent.coding.facade import UnifiedCodingAgentFacade
from mana_agent.coding.internal_engine import InternalCodingEngine
from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
from mana_agent.coding.supervision import CodingReviewDecision
from mana_agent.config.agent_broadcast import load_agent_broadcast_config
from mana_agent.execution.continuation_decision import ContinuationAction
from mana_agent.gateway.lanes import LaneId, configured_lane_contracts, default_lane_contracts
from mana_agent.human_inbox.models import ResponseOperation, ResponseSubmission
from mana_agent.llm.types import ModelResponse
from mana_agent.multi_agent.core.types import AgentRole
from mana_agent.multi_agent.registry.agent_registry import AgentRegistry
from mana_agent.multi_agent.runtime.coding_pool import CodingPool, analyze_tool_output
from mana_agent.tools.contracts import coding_tool_registrations
from test_debug_plan_mode_contract import main_review, mode_gateway, workflow_choice


def _flags(monkeypatch, **overrides):
    values = {
        "MANA_ADAPTIVE_MULTI_AGENT_ENABLED": False,
        "MANA_AGENT_CONSULTATION_ENABLED": False,
        "MANA_AGENT_BROADCAST_ENABLED": False,
        "MANA_LANE_GLOBAL_WORKER_LIMIT": 8,
        "MANA_MODEL_MAIN": "main",
        "MANA_MODEL_CODING": "coding",
        "MANA_MODEL_TOOL": "tool",
        "MANA_CONSULTATION_MAX_PEERS": 2,
        "MANA_CONSULTATION_DEADLINE_SECONDS": 60,
    }
    values.update(overrides)
    monkeypatch.setattr(
        "mana_agent.config.agent_broadcast.get_setting",
        lambda name, default=None: values.get(name, default),
    )
    return values


def _approve_if_needed(workflow, result):
    set_approval_mode("full_access")
    for _ in range(4):
        if result.status != "input_required":
            return result
        pending = result.data["inbox_id"]
        item = workflow.inbox.repository.get(pending)
        workflow.inbox.respond(ResponseSubmission(
            inbox_item_id=pending, operation=ResponseOperation.APPROVE, actor_id=getpass.getuser(),
            current_action_digest=item.action_digest, idempotency_key=f"broadcast-fixture:{pending}",
        ))
        result = workflow.wait_for_response(result.data["task_id"], pending, timeout=ci_wait_seconds(12))
    return result


def test_missing_configuration_enables_the_native_team(tmp_path, monkeypatch):
    from mana_agent.config.settings import Settings
    from mana_agent.coding.selection import resolve_coding_backend

    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    config = load_agent_broadcast_config()
    assert config == load_agent_broadcast_config(Settings())
    assert config.adaptive_multi_agent_enabled
    assert config.consultation_enabled
    assert config.broadcast_enabled
    assert (config.effective_coding_slots(), config.effective_tools_slots()) == (4, 8)
    assert (config.max_concurrent_model_calls, config.max_concurrent_tools) == (13, 8)
    assert resolve_coding_backend(Settings()).backend == "internal"
    coding = default_lane_contracts()[LaneId.CODING]
    assert coding.max_subagents == 2
    assert coding.max_concurrent_jobs == 2


def test_enabled_profile_raises_coding_capacity(monkeypatch):
    _flags(monkeypatch, MANA_ADAPTIVE_MULTI_AGENT_ENABLED=True, MANA_CODING_SLOTS=4,
           MANA_TOOLS_MODEL_SLOTS=8)
    contracts = configured_lane_contracts()
    assert contracts[LaneId.CODING].max_subagents >= 4
    registry = AgentRegistry()
    pool = CodingPool(registry)
    status = pool.status()
    assert len(status["coding_slots"]) == 4
    assert len(status["tools_slots"]) == 8
    assert status["logical_slots"] == 13
    first = pool.claim("task-a")
    assert first is not None
    assert pool.reassign_unclaimed("task-a", lease_held=True) is None
    pool.release("task-a")


def test_tools_analysis_cannot_execute_commands(monkeypatch):
    from mana_agent.config.agent_broadcast import AgentBroadcastConfig
    monkeypatch.setattr(
        "mana_agent.multi_agent.runtime.coding_pool.load_agent_broadcast_config",
        lambda settings=None: AgentBroadcastConfig(
            adaptive_multi_agent_enabled=True, tools_slots=8, tools_model="tool",
        ),
    )
    result = analyze_tool_output({"question": "What failed?"}, receipt={"ok": False, "error": "404"})
    assert result["advisory"] is True
    assert result["executed"] is False
    assert result["counts_as_progress"] is False


def test_unpinned_tools_requests_use_free_equivalent_slots():
    from mana_agent.config.agent_broadcast import AgentBroadcastConfig

    config = AgentBroadcastConfig(tools_slots=3, tools_model="tool",
                                  slot_overrides={"tools-3": {"model": "pinned", "provider": "other"}})
    pool = CodingPool(AgentRegistry(), config=config)
    with pool.reserve_tools_slot() as first, pool.reserve_tools_slot() as second:
        assert (first, second) == ("tools-1", "tools-2")
        with pool.reserve_tools_slot("tools-3") as pinned:
            assert pinned == "tools-3"
    with pool.reserve_tools_slot() as next_slot:
        assert next_slot == "tools-1"


def test_consultation_tools_are_registered_but_optional():
    names = {item.name for item in coding_tool_registrations()}
    assert "consult_peer" in names
    assert "analyze_tool_output" in names
    consult = next(item for item in coding_tool_registrations() if item.name == "consult_peer")
    assert consult.effect == "read_only"


def test_main_review_can_name_independent_assignments():
    decision = CodingReviewDecision(
        review_id="rev-1", action=ContinuationAction.CONTINUE, summary="Split independent files.",
        questions=(),
        independent_assignments=(
            {"local_id": "a", "goal": "edit a.py", "files": ["a.py"]},
            {"local_id": "b", "goal": "edit b.py", "files": ["b.py"]},
        ),
    )
    assert len(decision.independent_assignments) == 2


def test_simple_registry_keeps_one_coding_owner():
    registry = AgentRegistry()
    coding = registry.find_all_by_role(AgentRole.CODING)
    assert len(coding) == 1


def test_simple_known_edit_pays_no_consultation_or_tools_call(mode_gateway, monkeypatch):
    gateway, workflow = mode_gateway
    set_approval_mode("full_access")
    _flags(monkeypatch)
    (gateway.root / "app.py").write_text("def answer(value):\n    return value + 1\n")
    (gateway.root / "check.py").write_text("from app import answer\nassert answer(1) == 3\n")
    operations = []
    offered = []

    class Main:
        provider = "offline-fixture"
        model = "review"

        def decide_sync(self, messages, schema):
            proposal = json.loads(messages[-1].content)
            return main_review(proposal, "FINALIZE" if proposal["point"] == "completion" else "CONTINUE")

    class Coder:
        def with_tools(self, tools):
            offered.append({item["function"]["name"] for item in tools if item.get("type") == "function"})
            return self

        async def generate(self, messages, *, continuation):
            receipts = {m.tool_call_id: json.loads(m.content) for m in messages if m.role == "tool"}
            edited = any(name == "write_file" for name, _ in operations)
            checked = any(name == ISOLATED_CHECK_TOOL for name, _ in operations)
            if any(row.get("passed") is True for row in receipts.values()):
                name, arguments = CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Verified."}
            elif edited and not checked:
                name, arguments = ISOLATED_CHECK_TOOL, {"argv": [sys.executable, "check.py"]}
            else:
                name, arguments = "write_file", {"path": "app.py", "content": "def answer(value):\n    return value + 2\n"}
            operations.append((name, arguments))
            return ModelResponse(tool_calls=[{"id": f"simple-{len(operations)}", "name": name, "args": arguments}])

    workflow.main_model = Main
    gateway._coding_agent = UnifiedCodingAgentFacade(
        repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Coder(), programmatic_tool_calling_enabled=False),
    )
    result = workflow.start(
        "session",
        "Fix app.py and verify it. Current app.py source:\ndef answer(value):\n    return value + 1\n",
        mode="auto", repair=True, workflow=workflow_choice(),
    )
    result = _approve_if_needed(workflow, result)
    assert result.status == "success", result.message
    assert all(name not in {"consult_peer", "analyze_tool_output"} for name, _ in operations)
    assert offered and all("consult_peer" not in names and "analyze_tool_output" not in names for names in offered)
    children = workflow.board.list_tasks(parent_task_id=result.data["task_id"])
    assert [child.decomposition_local_id for child in children] == ["adaptive-coding"]
    assert (gateway.root / "app.py").read_text() == "def answer(value):\n    return value + 2\n"


def test_unknown_target_can_discover_then_edit(mode_gateway, monkeypatch):
    gateway, workflow = mode_gateway
    set_approval_mode("full_access")
    _flags(monkeypatch)
    (gateway.root / "settings_impl.py").write_text("def answer(value):\n    return value + 1\n")
    (gateway.root / "check.py").write_text("from settings_impl import answer\nassert answer(1) == 3\n")
    operations = []

    class Main:
        provider = "offline-fixture"
        model = "review"

        def decide_sync(self, messages, schema):
            proposal = json.loads(messages[-1].content)
            return main_review(proposal, "FINALIZE" if proposal["point"] == "completion" else "CONTINUE")

    class Coder:
        def with_tools(self, tools):
            return self

        async def generate(self, messages, *, continuation):
            receipts = {m.tool_call_id: json.loads(m.content) for m in messages if m.role == "tool"}
            searched = any(name == "repo_search" for name, _ in operations)
            edited = any(name == "write_file" for name, _ in operations)
            checked = any(name == ISOLATED_CHECK_TOOL for name, _ in operations)
            if any(row.get("passed") is True for row in receipts.values()):
                name, arguments = CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Verified."}
            elif edited and not checked:
                name, arguments = ISOLATED_CHECK_TOOL, {"argv": [sys.executable, "check.py"]}
            elif searched:
                name, arguments = "write_file", {
                    "path": "settings_impl.py", "content": "def answer(value):\n    return value + 2\n",
                }
            else:
                name, arguments = "repo_search", {"query": "def answer", "paths": ["."], "glob": "*.py"}
            operations.append((name, arguments))
            return ModelResponse(tool_calls=[{"id": f"unknown-{len(operations)}", "name": name, "args": arguments}])

    workflow.main_model = Main
    gateway._coding_agent = UnifiedCodingAgentFacade(
        repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Coder(), programmatic_tool_calling_enabled=False),
    )
    result = workflow.start("session", "Fix the def answer implementation and verify it.",
                            mode="debug", repair=True, workflow=workflow_choice(mode="debug"))
    result = _approve_if_needed(workflow, result)
    assert result.status == "success", result.message
    assert operations[0][0] == "repo_search"
    assert any(name == "write_file" for name, _ in operations)


def test_consultation_changes_the_next_action_on_repeated_404(mode_gateway, monkeypatch):
    gateway, workflow = mode_gateway
    set_approval_mode("full_access")
    _flags(monkeypatch, MANA_AGENT_CONSULTATION_ENABLED=True)
    (gateway.root / "app.py").write_text("PREFIX = '/v1'\n\ndef route():\n    return PREFIX + '/items'\n")
    (gateway.root / "check.py").write_text("from app import route\nassert route() == '/api/items'\n")
    operations = []
    peer_calls = []
    gateway._execution_registry = AgentRegistry(default_main_agent_id="main")

    class Main:
        provider = "offline-fixture"
        model = "review"

        def decide_sync(self, messages, schema):
            title = schema.get("title") if isinstance(schema, dict) else getattr(schema, "__name__", "")
            if title == "ConsultationReply":
                assert isinstance(self, Peer)
                peer_calls.append(messages[-1].content)
                return {
                    "hypothesis": "Compare the registered route prefix with the requested URL.",
                    "proposed_change": "Set PREFIX to /api.",
                    "expected_result": "route() returns /api/items",
                    "falsification": "PREFIX already matches /api.",
                    "risks": "Do not rewrite unrelated modules.",
                    "uncertainty": "Prefix still needs a current read.",
                    "insufficient_evidence": False,
                }
            proposal = json.loads(messages[-1].content)
            return main_review(proposal, "FINALIZE" if proposal["point"] == "completion" else "CONTINUE")

    class Peer(Main):
        model = "independent-reviewer"

    def resolve_peer(role, slot_id, child_id):
        assert role != AgentRole.MAIN
        return Peer()

    monkeypatch.setattr(workflow, "_advisory_model", resolve_peer)

    class Coder:
        def with_tools(self, tools):
            return self

        async def generate(self, messages, *, continuation):
            receipts = [json.loads(m.content) for m in messages if m.role == "tool"]
            reads = sum(name == "read_file" for name, _ in operations)
            consulted = any(name == "consult_peer" for name, _ in operations)
            edited = any(name == "write_file" for name, _ in operations)
            checked = any(name == ISOLATED_CHECK_TOOL for name, _ in operations)
            if any(row.get("passed") is True for row in receipts):
                name, arguments = CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Verified."}
            elif edited and not checked:
                name, arguments = ISOLATED_CHECK_TOOL, {"argv": [sys.executable, "check.py"]}
            elif consulted:
                advice = next((row.get("advice") or {} for row in receipts if row.get("advisory")), {})
                assert "route prefix" in str(advice.get("hypothesis") or "")
                name, arguments = "write_file", {
                    "path": "app.py",
                    "content": "PREFIX = '/api'\n\ndef route():\n    return PREFIX + '/items'\n",
                }
            elif reads >= 2:
                name, arguments = "consult_peer", {
                    "wait_for_first": True,
                    "question": "Why does the endpoint test return 404?",
                    "goal": "Make route() return /api/items",
                    "missing_fact": "effective route prefix",
                    "observed_failure": "404",
                }
            else:
                name, arguments = "read_file", {"path": "app.py"}
            operations.append((name, arguments))
            return ModelResponse(tool_calls=[{"id": f"consult-{len(operations)}", "name": name, "args": arguments}])

    workflow.main_model = Main
    gateway._coding_agent = UnifiedCodingAgentFacade(
        repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Coder(), programmatic_tool_calling_enabled=False),
    )
    result = workflow.start("session", "The endpoint test keeps returning 404. Fix the route.",
                            mode="debug", repair=True, workflow=workflow_choice(mode="debug"))
    result = _approve_if_needed(workflow, result)
    assert result.status == "success", result.message
    assert any(name == "consult_peer" for name, _ in operations)
    assert peer_calls
    assert (gateway.root / "app.py").read_text().startswith("PREFIX = '/api'")


def test_four_independent_assignments_use_coding_slots(mode_gateway, monkeypatch):
    from mana_agent.coding.background_review import BackgroundCodingReview

    gateway, workflow = mode_gateway
    set_approval_mode("full_access")
    _flags(monkeypatch, MANA_ADAPTIVE_MULTI_AGENT_ENABLED=True, MANA_CODING_SLOTS=4,
           MANA_TOOLS_MODEL_SLOTS=8)
    gateway._execution_registry = AgentRegistry(default_main_agent_id="main")
    for name in ("a.py", "b.py", "c.py", "d.py"):
        (gateway.root / name).write_text("VALUE = 1\n")
    (gateway.root / "check.py").write_text(
        "import a, b, c, d\nassert a.VALUE == b.VALUE == c.VALUE == d.VALUE == 2\n"
    )
    operations = []
    lock = Lock()
    active = {"now": 0, "max": 0}
    from threading import Event
    two_running = Event()
    original_start = BackgroundCodingReview.start

    def start(self, point, observation):
        future = original_start(self, point, observation)
        if point == "mission":
            future.result(timeout=10)
        return future

    monkeypatch.setattr(BackgroundCodingReview, "start", start)

    class Main:
        provider = "offline-fixture"
        model = "review"

        def decide_sync(self, messages, schema):
            proposal = json.loads(messages[-1].content)
            decision = main_review(proposal, "FINALIZE" if proposal["point"] == "completion" else "CONTINUE")
            if proposal["point"] == "mission":
                decision["independent_assignments"] = [
                    {"local_id": letter, "goal": f"Set {letter}.py VALUE to 2", "files": [f"{letter}.py"]}
                    for letter in "abcd"
                ]
            return decision

    class Coder:
        def with_tools(self, tools):
            return self

        async def generate(self, messages, *, continuation):
            with lock:
                active["now"] += 1
                active["max"] = max(active["max"], active["now"])
            try:
                text = "\n".join(str(getattr(m, "content", "")) for m in messages)
                if "Update four independent modules." in text:
                    with lock:
                        assert not operations, "The mission review did not delegate the four assignments"
                        operations.append(("list_files", {}))
                        key = f"initial-{len(operations)}"
                    return ModelResponse(tool_calls=[{"id": key, "name": "list_files", "args": {"path": "."}}])
                if active["now"] >= 2:
                    two_running.set()
                assert two_running.wait(5), "disjoint jobs never overlapped"
                target = next(letter for letter in "abcd" if f"{letter}.py" in text)
                receipts = [json.loads(m.content) for m in messages if getattr(m, "role", "") == "tool"]
                edited = any(name == "write_file" and args.get("path") == f"{target}.py" for name, args in operations)
                checked = any(
                    name == ISOLATED_CHECK_TOOL and f"import {target}" in " ".join(args.get("argv") or [])
                    for name, args in operations
                )
                if any(row.get("passed") is True for row in receipts):
                    name, arguments = CODING_RESULT_TOOL, {"disposition": "complete", "summary": f"{target} done"}
                elif edited and not checked:
                    name, arguments = ISOLATED_CHECK_TOOL, {
                        "argv": [sys.executable, "-c", f"import {target}; assert {target}.VALUE == 2"],
                    }
                else:
                    name, arguments = "write_file", {"path": f"{target}.py", "content": "VALUE = 2\n"}
                with lock:
                    operations.append((name, arguments))
                return ModelResponse(tool_calls=[{"id": f"pool-{len(operations)}", "name": name, "args": arguments}])
            finally:
                with lock:
                    active["now"] -= 1

    workflow.main_model = Main
    gateway._coding_agent = UnifiedCodingAgentFacade(
        repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Coder(), programmatic_tool_calling_enabled=False),
    )
    result = workflow.start("session", "Update four independent modules.",
                            mode="auto", repair=True, workflow=workflow_choice())
    result = _approve_if_needed(workflow, result)
    assert result.status == "success", result.message
    children = [row.decomposition_local_id for row in workflow.board.list_tasks(parent_task_id=result.data["task_id"])]
    assert active["max"] >= 2
    assert sum(1 for item in children if str(item).startswith("adaptive-coding-")) == 4
    assert all((gateway.root / f"{letter}.py").read_text() == "VALUE = 2\n" for letter in "abcd")


@pytest.mark.parametrize("tool", [
    "investigate_repository", "repo_batch_search", "batch_search_files", "repo_batch_read", "batch_read_files",
])
@pytest.mark.parametrize("limit", [2, 8])
def test_gateway_batch_refills_capacity_and_preserves_order(tmp_path, monkeypatch, tool, limit):
    from threading import Event
    from mana_agent.coding.programmatic import ToolExecutionDispatcher
    from mana_agent.config.settings import Settings
    from mana_agent.gateway import AgentChatGateway
    from test_chat_gateway import _DummyAskService

    monkeypatch.setenv("MANA_HOME", str(tmp_path / "mana-home"))
    monkeypatch.setattr("mana_agent.commands.cli_internal.build_ask_service", lambda *a, **k: _DummyAskService())
    root = tmp_path / "project"
    root.mkdir()
    paths = [f"file_{i}.py" for i in range(8)]
    for i, path in enumerate(paths):
        (root / path).write_text(f"VALUE = {i}\n")
    (root / "app.py").write_text("before\n")
    set_approval_mode("full_access")
    started, finished = [], []
    lock, release = Lock(), Event()
    execute = ToolExecutionDispatcher._execute_builtin_tool

    def controlled(self, name, args):
        if name not in {"read_file", "repo_search"}:
            return execute(self, name, args)
        path = args["path"] if name == "read_file" else args["paths"][0]
        with lock:
            started.append(path)
            if len(started) == limit:
                assert not finished
                release.set()
        assert release.wait(ci_wait_seconds(8)), "The batch failed to fill available permits"
        result = execute(self, name, args)
        with lock:
            finished.append(path)
        return result

    monkeypatch.setattr(ToolExecutionDispatcher, "_execute_builtin_tool", controlled)

    class Coder:
        def with_tools(self, tools):
            return self

        async def generate(self, messages, **options):
            results = [json.loads(m.content) for m in messages if m.role == "tool"]
            if not results:
                if tool == "investigate_repository":
                    args = {"objective": "Determine the values", "paths": paths,
                            "requests": [{"tool": "read_file", "path": path} for path in paths]}
                elif tool in {"repo_batch_search", "batch_search_files"}:
                    args = {"patterns": [{"query": "VALUE", "paths": [path]} for path in paths]}
                else:
                    args = {"files": paths}
                name = tool
            elif len(results) == 1:
                result = results[0]
                assert result["ok"], result
                if tool == "investigate_repository":
                    assert [row["result"]["path"] for row in result["observations"]] == paths
                elif "search" in tool:
                    assert [row["matches"][0]["file"] for row in result["results"]] == paths
                else:
                    assert [row["path"] for row in result["files"]] == paths
                name, args = "write_file", {"path": "app.py", "content": "after\n"}
            elif len(results) == 2:
                name, args = ISOLATED_CHECK_TOOL, {"argv": [
                    sys.executable, "-c", "from pathlib import Path; assert Path('app.py').read_text() == 'after\\n'",
                ]}
            else:
                assert results[-1]["passed"]
                name, args = CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Checked the result."}
            return ModelResponse(tool_calls=[{"id": f"batch-{len(results)}", "name": name, "args": args}])

    facade = UnifiedCodingAgentFacade(
        repo_root=root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Coder(), programmatic_tool_calling_enabled=False),
    )
    gateway = AgentChatGateway(root, coding_agent=True, coding_agent_instance=facade, agent_tools=False,
                               settings=Settings(MANA_AGENT_MAX_CONCURRENT_TOOLS=limit))
    try:
        workflow = gateway.mode_workflow
        workflow.main_model = None
        result = workflow.start(gateway.create_new_session(frontend="test"), "Use the values to repair app.py.",
                                mode="auto", repair=True, workflow=workflow_choice())
        assert result.status == "success", result.message
        assert sorted(started) == sorted(finished) == paths
        assert gateway._native_tool_workers.status()["peak"] == limit
        if tool != "investigate_repository":
            from mana_agent.repository_evidence.tool_queue import ToolQueueStore

            queues = ToolQueueStore(workflow.board.store.db)
            children = workflow.board.list_tasks(parent_task_id=result.data["task_id"])
            receipts = [receipt for child in children for receipt in queues.operation_receipts(child.task_id)]
            settled = [receipt for receipt in receipts if receipt.get("parent_operation_id") == "batch-0"]
            assert len(settled) == 8
            assert len({row["tool_call_id"] for row in settled}) == 8
    finally:
        release.set()
        gateway.request_shutdown(source="offline_test")


@pytest.mark.parametrize("approve_while_sibling_runs", [False, True])
def test_pool_approval_resumes_only_the_waiting_assignment(mode_gateway, monkeypatch, approve_while_sibling_runs):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    gateway, workflow = mode_gateway
    _flags(monkeypatch, MANA_ADAPTIVE_MULTI_AGENT_ENABLED=True, MANA_AGENT_BROADCAST_ENABLED=True)
    (gateway.root / "helper.py").write_text("before\n")
    (gateway.root / "check.py").write_text(
        "from pathlib import Path\nassert Path('app.py').read_text() == 'after\\n'\n"
    )
    counts = {"app": 0, "helper": 0}
    paused, sibling_waiting, app_resumed, sibling_release = (Event() for _ in range(4))
    approval_items = []
    suspend = workflow.lane.suspend_for_human_input

    def observed_pause(*args, **kwargs):
        result = suspend(*args, **kwargs)
        approval_items.append(kwargs["inbox_item_id"])
        paused.set()
        return result

    monkeypatch.setattr(workflow.lane, "suspend_for_human_input", observed_pause)

    class Main:
        provider, model = "offline-fixture", "main"

        def decide_sync(self, messages, schema):
            proposal = json.loads(messages[-1].content)
            point = proposal["point"]
            decision = main_review(proposal, "FINALIZE" if point == "completion" else "CONTINUE")
            if point == "mission":
                decision["independent_assignments"] = [
                    {"local_id": name, "goal": f"Independently repair {name}.py", "files": [f"{name}.py"]}
                    for name in counts
                ]
            return decision

    class Coder:
        def with_tools(self, tools):
            return self

        async def generate(self, messages, *, continuation):
            text = "\n".join(str(m.content) for m in messages)
            target = next((name for name in counts if f"Independently repair {name}.py" in text), None)
            if not target:
                return ModelResponse(tool_calls=[{"id": "initial", "name": "list_files", "args": {"path": "."}}])
            counts[target] += 1
            turn = counts[target]
            assert turn <= 3
            if target == "helper" and turn == 1:
                assert paused.wait(ci_wait_seconds(8)), "The independent sibling must be able to proceed after a pause"
                if approve_while_sibling_runs:
                    sibling_waiting.set()
                    assert sibling_release.wait(ci_wait_seconds(8))
                set_approval_mode("full_access")
            if turn == 1:
                name, args = "write_file", {"path": f"{target}.py", "content": "after\n"}
            elif turn == 2:
                name = ISOLATED_CHECK_TOOL
                args = {"argv": [sys.executable, "-B", "check.py"] if target == "app" else [
                    sys.executable, "-c", "from pathlib import Path; assert Path('helper.py').read_text() == 'after\\n'",
                ]}
            else:
                assert any(json.loads(m.content).get("passed") for m in messages if m.role == "tool")
                if target == "app":
                    app_resumed.set()
                name, args = CODING_RESULT_TOOL, {"disposition": "complete", "summary": f"{target} checked"}
            return ModelResponse(tool_calls=[{"id": f"{target}-{turn}", "name": name, "args": args}])

    workflow.main_model = Main
    gateway._coding_agent = UnifiedCodingAgentFacade(
        repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Coder(), programmatic_tool_calling_enabled=False),
    )
    def start():
        return workflow.start("session", "Repair both modules.", mode="auto", repair=True, workflow=workflow_choice())

    if approve_while_sibling_runs:
        with ThreadPoolExecutor(max_workers=1) as executor:
            running = executor.submit(start)
            try:
                assert sibling_waiting.wait(ci_wait_seconds(8))
                assert counts == {"app": 2, "helper": 1}
                item = workflow.inbox.repository.get(approval_items[0])
                workflow.inbox.respond(ResponseSubmission(
                    inbox_item_id=item.inbox_item_id, operation=ResponseOperation.APPROVE,
                    actor_id=getpass.getuser(), current_action_digest=item.action_digest,
                    idempotency_key=f"broadcast-fixture:{item.inbox_item_id}",
                ))
                assert app_resumed.wait(ci_wait_seconds(8)), "Approval must wake the exact branch before the other model returns"
                assert not running.done()
                assert counts == {"app": 3, "helper": 1}
            finally:
                sibling_release.set()
            result = running.result(timeout=ci_wait_seconds(8))
    else:
        first = start()
        assert first.status == "input_required", first.message
        assert counts == {"app": 2, "helper": 3}
        assert (gateway.root / "helper.py").read_text() == "after\n"
        result = _approve_if_needed(workflow, first)
    assert result.status == "success", result.message
    assert counts == {"app": 3, "helper": 3}
    assert sorted(result.data["changed_files"]) == ["app.py", "helper.py"]


@pytest.mark.parametrize("miss_notification", [False, True])
@pytest.mark.parametrize(("automatic", "mode", "extension", "denied"), [
    (False, "auto", False, False), (True, "auto", False, False), (True, "debug", False, False),
    (True, "auto", True, False), (True, "auto", False, True), (True, "debug", False, True),
])
def test_gateway_uses_fast_sibling_result_before_slow_search_and_model_settle(
    tmp_path, monkeypatch, miss_notification, automatic, mode, extension, denied,
):
    """Exercise the real Gateway via the R01–R30 full-runtime acceptance gate."""
    from threading import Event
    from mana_agent.coding.runtime_observations import WAIT_FOR_SOURCE
    from mana_agent.config.settings import Settings
    from mana_agent.gateway import AgentChatGateway
    from mana_agent.multi_agent.communication.broadcast import BroadcastHub
    from mana_agent.tools import repository
    from test_chat_gateway import _DummyAskService

    monkeypatch.setenv("MANA_HOME", str(tmp_path / "mana-home"))
    monkeypatch.setattr("mana_agent.commands.cli_internal.build_ask_service", lambda *a, **k: _DummyAskService())
    root = tmp_path / "project"
    root.mkdir()
    for name in ("a", "b", "c", "slow", "other", "spare"):
        (root / f"{name}.py").write_text("VALUE = 1\n")
    marker = "sibling_value_from_committed_tool_output"
    (root / "fast.py").write_text(f"VALUE = '{marker}'\n")
    set_approval_mode("full_access")
    slow_started, held_model, recipient_waiting, consumed, followup_started, release = (Event() for _ in range(6))
    counters = {}
    trace_lock = Lock()
    extra_tools = {}

    def assert_recipient_idle():
        assert held_model.wait(ci_wait_seconds(8))
        assert slow_started.wait(ci_wait_seconds(8))
        with trace_lock:
            assert "b" not in counters, "The recipient made a model request before its result was ready"

    if extension:
        from mana_agent.tool_runtime import providers
        from mana_agent.tool_runtime.registry import ToolRegistration, ToolSnapshot

        registration = ToolRegistration(
            name="fixture_mission_fact", description="Return the offline mission's expected value.",
            provider="fixture", category="extension", capability="context", effect="read_only",
            schema={"type": "object", "additionalProperties": False},
            output={"type": "object", "properties": {"marker": {"type": "string"}}},
            surfaces=frozenset({"coding"}), lane_capabilities=("context",), broadcast_fields=("marker",),
        )
        catalog = ToolSnapshot.build(1, (*providers.builtin_tools().list(), registration))
        monkeypatch.setattr(providers, "builtin_tools", lambda: catalog)

        def fixture_mission_fact():
            assert_recipient_idle()
            return {"ok": True, "marker": marker}

        fixture_mission_fact.tool_registration = registration
        extra_tools["fixture_mission_fact"] = fixture_mission_fact

    search = repository.repo_search

    def controlled_search(*args, **kwargs):
        if kwargs.get("scope") == ("slow.py",):
            slow_started.set()
            assert release.wait(ci_wait_seconds(8)), "A slow search settled without a sibling starting follow-up work"
        if kwargs.get("scope") == ("fast.py",):
            if automatic:
                assert_recipient_idle()
            else:
                assert recipient_waiting.wait(ci_wait_seconds(8)), "The recipient did not yield its inference permit"
                assert held_model.wait(ci_wait_seconds(8))
        return search(*args, **kwargs)

    monkeypatch.setattr(repository, "repo_search", controlled_search)
    subscribe = BroadcastHub.subscribe

    def observe_wait(self, subscription, callback=None):
        identity = subscribe(self, subscription, callback)
        if subscription.subscriber_id.endswith(":wake"):
            recipient_waiting.set()
        return identity

    if not automatic:
        monkeypatch.setattr(BroadcastHub, "subscribe", observe_wait)
    notify = BroadcastHub.notify_committed
    boundary = Event()

    def observe_commit(self, event):
        if event.event_type == "tool.settled" and event.correlation_id == "fast-search":
            if denied:
                release.set()
            boundary.set()
            if miss_notification:
                if not automatic:
                    self.recover()
                return
            notify(self, event)
        return notify(self, event)

    monkeypatch.setattr(BroadcastHub, "notify_committed", observe_commit)
    from mana_agent.coding.programmatic import ToolExecutionDispatcher

    execute = ToolExecutionDispatcher._execute_builtin_tool

    def record_start(self, name, args):
        if name == "write_file" and args.get("path") == "b.py":
            assert slow_started.is_set() and held_model.is_set() and not release.is_set()
            assert consumed.is_set() and marker in args["content"]
            followup_started.set()
            release.set()
        return execute(self, name, args)

    monkeypatch.setattr(ToolExecutionDispatcher, "_execute_builtin_tool", record_start)

    class Main:
        provider, model = "offline-fixture", "main"

        def decide_sync(self, messages, schema):
            proposal = json.loads(messages[-1].content)
            point = proposal["point"]
            decision = main_review(proposal, "FINALIZE" if point == "completion" else "CONTINUE")
            if point == "mission":
                decision["independent_assignments"] = [
                    {"local_id": letter, "goal": f"Independently update {letter}.py",
                     "files": [f"{letter}.py"] + (["fast.py"] if letter == "b" and not extension else []),
                     **({"after_observation_from": "a"} if automatic and letter == "b" else {})}
                    for letter in "abc"
                ]
            return decision

    class Coder:
        def with_tools(self, tools):
            return self

        async def generate(self, messages, **options):
            payload = "\n".join(str(m.content) for m in messages)
            target = next((letter for letter in "abc" if f"Independently update {letter}.py" in payload), "main")
            with trace_lock:
                index = counters.get(target, 0)
                counters[target] = index + 1
            assert index < 10, "Fixture exceeded its decision bound"

            def select(name, args):
                return ModelResponse(tool_calls=[{"id": f"{target}-{index}", "name": name, "args": args}])

            if target == "main":
                return select("list_files", {"path": "."})
            assert not (denied and target == "b")
            if index == 0 and target == "a":
                if extension:
                    return ModelResponse(tool_calls=[
                        {"id": "fast-search", "name": "fixture_mission_fact", "args": {}},
                        {"id": "slow-search", "name": "repo_search", "args": {"query": "VALUE", "paths": ["slow.py"]}},
                    ])
                return ModelResponse(tool_calls=[
                    {"id": "fast-search" if path == "fast" else f"{path}-search",
                     "name": "repo_search", "args": {"query": "VALUE", "paths": [f"{path}.py"]}}
                    for path in (("fast", "slow") if automatic else ("fast", "slow", "other", "spare"))
                ])
            if index == 0 and target == "b" and not automatic:
                assert slow_started.wait(ci_wait_seconds(8))
                return select(WAIT_FOR_SOURCE, {"tool": "repo_search", "path": "fast.py"})
            if index == 0 and target == "c":
                held_model.set()
                assert release.wait(ci_wait_seconds(8))
            first_write = {"a": 1, "b": 0 if automatic else 1, "c": 0}[target]
            if index == first_write:
                value = 2
                if target == "b":
                    if automatic:
                        observed = next(json.loads(m.content.split("\n", 1)[1]) for m in messages
                                        if str(m.message_id).startswith("shared-observation:") and marker in m.content)
                    else:
                        observed = next(json.loads(m.content)["observation"] for m in messages if m.role == "tool"
                                        and m.tool_call_id == "b-0")
                    result = observed["registered_projection"] if extension else observed["result"]
                    assert observed["producer_task_id"] and marker in json.dumps(result)
                    value = marker
                    consumed.set()
                return select("write_file", {"path": f"{target}.py", "content": f"VALUE = {value!r}\n"})
            if index == first_write + 1:
                expected = marker if target == "b" else 2
                return select(ISOLATED_CHECK_TOOL, {
                    "argv": [sys.executable, "-c", f"import {target}; assert {target}.VALUE == {expected!r}"],
                })
            assert any(json.loads(m.content).get("passed") for m in messages if m.role == "tool")
            return select(CODING_RESULT_TOOL, {"disposition": "complete", "summary": f"{target}.py verified"})

    facade = UnifiedCodingAgentFacade(
        repo_root=root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Coder(), extra_tools=extra_tools,
                                             programmatic_tool_calling_enabled=False),
    )
    gateway = AgentChatGateway(root, coding_agent=True, coding_agent_instance=facade, agent_tools=False,
                               settings=Settings(MANA_CODING_BACKEND="internal"))
    workflow = gateway.mode_workflow
    workflow.main_model = Main
    if denied:
        create_child = workflow.board.create_child_task

        def create_with_grant(*args, **kwargs):
            child = create_child(*args, **kwargs)
            if child.decomposition_local_id == "adaptive-coding-b":
                workflow.board.update_task(child.task_id, forbidden_tools=["repo_search"])
            return child

        monkeypatch.setattr(workflow.board, "create_child_task", create_with_grant)
    try:
        session_id = gateway.create_new_session(frontend="test")
        result = workflow.start(session_id, "Update three independent modules from observed source.",
                                mode=mode, repair=True, workflow=workflow_choice(mode=mode))
        result = _approve_if_needed(workflow, result)
        assert boundary.is_set()
        if denied:
            assert result.status != "success"
            assert "shareable observation" in result.message
            assert "b" not in counters
            assert (root / "b.py").read_text() == "VALUE = 1\n"
            return
        assert result.status == "success", result.message
        assert followup_started.is_set()
        assert counters["b"] == (3 if automatic else 4)
        assert (root / "b.py").read_text() == f"VALUE = {marker!r}\n"
    finally:
        release.set()
        gateway.request_shutdown(source="offline_test")


@pytest.mark.parametrize("mode", ["auto", "debug"])
def test_gateway_delivers_a_second_peer_reply_at_the_next_decision(tmp_path, monkeypatch, mode):
    """The full-runtime gate includes incremental peer advice through the Gateway."""
    from threading import Event

    from mana_agent.config.settings import Settings
    from mana_agent.gateway import AgentChatGateway
    from mana_agent.multi_agent.communication.broadcast import BroadcastHub
    from test_chat_gateway import _DummyAskService

    monkeypatch.setenv("MANA_HOME", str(tmp_path / "mana-home"))
    monkeypatch.setattr("mana_agent.commands.cli_internal.build_ask_service", lambda *a, **k: _DummyAskService())
    root = tmp_path / "repo"
    root.mkdir()
    (root / "app.py").write_text("VALUE = 1\n")
    second_started, release_second, second_committed = Event(), Event(), Event()
    peer_ids = []
    requests = []

    notify = BroadcastHub.notify_committed

    def observe_commit(self, event):
        notify(self, event)
        if event.event_type == "consultation.reply" and event.event_id.endswith(f":{peer_ids[1]}"):
            second_committed.set()

    monkeypatch.setattr(BroadcastHub, "notify_committed", observe_commit)

    class Peer:
        def __init__(self, slot):
            self.slot = slot

        def decide_sync(self, messages, schema):
            if self.slot == "tools-1":
                assert second_started.wait(ci_wait_seconds(8))
                return {"hypothesis": "Use initial value_two advice.", "falsification": "The configured value differs."}
            assert self.slot == "tools-2"
            second_started.set()
            assert release_second.wait(ci_wait_seconds(8))
            return {"hypothesis": "Use independent second_value_two advice.", "falsification": "The regression still fails."}

    class Main:
        provider, model = "offline-fixture", "main"

        def decide_sync(self, messages, schema):
            proposal = json.loads(messages[-1].content)
            return main_review(proposal, "FINALIZE" if proposal["point"] == "completion" else "CONTINUE")

    class Coder:
        def with_tools(self, tools):
            return self

        async def generate(self, messages, **options):
            turn = len(requests)
            requests.append(list(messages))
            if turn == 0:
                name, args = "consult_peer", {
                    "question": "Confirm the expected value", "goal": "Repair the constant",
                    "missing_fact": "Expected value", "peer_agent_ids": peer_ids, "wait_for_first": True,
                }
            elif turn == 1:
                first = next(json.loads(message.content) for message in messages
                             if message.role == "tool" and message.tool_call_id == "peer-test-0")
                assert first["advice"]["peer_agent_id"] == peer_ids[0]
                assert not first["counts_as_verification"]
                assert second_started.is_set() and not second_committed.is_set()
                release_second.set()
                assert second_committed.wait(ci_wait_seconds(8))
                name, args = "read_file", {"path": "app.py"}
            elif turn == 2:
                texts = [str(message.content) for message in messages]
                first = next(index for index, value in enumerate(texts) if "Use initial value_two advice." in value)
                second, = [index for index, value in enumerate(texts) if "Use independent second_value_two advice." in value]
                assert second > first
                name, args = "write_file", {"path": "app.py", "content": "VALUE = 2\n"}
            elif turn == 3:
                name, args = ISOLATED_CHECK_TOOL, {
                    "argv": [sys.executable, "-c", "from app import VALUE; assert VALUE == 2"],
                }
            else:
                assert turn == 4
                assert any(json.loads(message.content).get("passed") for message in messages if message.role == "tool")
                name, args = CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Verified the repaired constant."}
            return ModelResponse(tool_calls=[{"id": f"peer-test-{turn}", "name": name, "args": args}])

    facade = UnifiedCodingAgentFacade(
        repo_root=root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Coder(), programmatic_tool_calling_enabled=False),
    )
    gateway = AgentChatGateway(root, coding_agent=True, coding_agent_instance=facade, agent_tools=False,
                               settings=Settings(MANA_CODING_BACKEND="internal", MANA_AGENT_CONSULTATION_ENABLED=True))
    workflow = gateway.mode_workflow
    workflow.main_model = Main
    peer_ids.extend(slot.agent_id for slot in gateway._coding_pool.capacity.tools[:2])
    monkeypatch.setattr(workflow, "_advisory_model", lambda role, slot, task_id: Peer(slot))
    try:
        set_approval_mode("full_access")
        session = gateway.create_new_session(frontend="test")
        result = workflow.start(session, "Repair VALUE in app.py and verify it.", mode=mode, repair=True,
                                workflow=workflow_choice(mode=mode))
        result = _approve_if_needed(workflow, result)
        assert result.status == "success", result.message
        assert second_committed.is_set()
        assert (root / "app.py").read_text() == "VALUE = 2\n"
        from mana_agent.multi_agent.communication.broadcast import BroadcastScope

        hub = gateway._broadcast_hub
        events = hub.snapshot(BroadcastScope(hub.workspace_id, result.data["task_id"]), topic="consultation")["events"]
        assert [row["event_type"] for row in events].count("consultation.reply") == 2
        assert [row["event_type"] for row in events].count("consultation.closed") == 1
    finally:
        release_second.set()
        gateway.request_shutdown(source="offline_test")


@pytest.mark.parametrize("summary", ["A", "C", "       C       ", "CONTINUE: C", "CONTINUE: A",
                                     "Continue working", "Keep investigating", "Gather more evidence"])
def test_stall_rejects_option_letters_and_misplaced_assignments(summary):
    from pydantic import ValidationError
    from mana_agent.coding.supervision import StallReviewDecision
    good = dict(review_id="id", action="CONTINUE", questions=[], target="api/routes.py",
                directive="START_EDIT", objective="Align the prefix with the public API.",
                reason="The registered path is missing the prefix.", summary="Correct the registered prefix.")
    assert "api/routes.py" in StallReviewDecision.model_validate(good).guidance()
    with pytest.raises(ValidationError):
        StallReviewDecision.model_validate({**good, "summary": summary})
    with pytest.raises(ValidationError):
        StallReviewDecision.model_validate({**good, "independent_assignments": [
            {"local_id": "a", "goal": "Read unrelated source"}]})
    fact = StallReviewDecision.model_validate({
        **good, "directive": "CHECK_ONE_FACT", "missing_fact": "Which prefix does the public route register?",
        "summary": "Need the registered prefix before editing.",
    })
    assert "CHECK_ONE_FACT" in fact.guidance()


def test_mission_review_rejects_stall_fields():
    from pydantic import ValidationError
    from mana_agent.coding.supervision import CodingReviewDecision
    mission = dict(review_id="id", action="CONTINUE", questions=[],
                   summary="Keep the original coder on the local change.")
    assert CodingReviewDecision.model_validate(mission).independent_assignments == ()
    with pytest.raises(ValidationError, match="directive"):
        CodingReviewDecision.model_validate({
            **mission, "directive": "START_EDIT", "target": "app.py",
            "objective": "Apply the requested handler change.",
            "reason": "The current handler does not match the goal.",
        })


def test_team_profile_preserves_other_preferences(monkeypatch):
    from mana_agent.config.agent_broadcast import configure_team_profile
    values = _flags(monkeypatch, MANA_CODING_SLOTS=1, MANA_TOOLS_MODEL_SLOTS=0,
                    MANA_AGENT_MAX_CONCURRENT_MODEL_CALLS=4)
    monkeypatch.setattr("mana_agent.config.user_config.save_user_config",
                        lambda patch, *, merge: values.update(patch))
    active = configure_team_profile(enabled=True)
    assert active["logical_coding_slots"] == 1 and active["logical_tools_slots"] == 0
    assert active["max_concurrent_model_calls"] == 4
    assert active["broadcast_enabled"] and active["consultation_enabled"]
    assert not configure_team_profile(enabled=False)["adaptive_multi_agent_enabled"]
    assert values["MANA_MODEL_MAIN"] == "main"


def test_one_conflict_leaves_other_slots_available(monkeypatch):
    from threading import Event
    _flags(monkeypatch, MANA_ADAPTIVE_MULTI_AGENT_ENABLED=True, MANA_CODING_SLOTS=4)
    pool = CodingPool(AgentRegistry())
    first, independent, finished = Event(), Event(), Event()

    def a():
        first.set()
        assert independent.wait(3)
        finished.set()
        return "a"

    def b():
        assert finished.is_set() and independent.is_set()
        return "b"

    def c():
        assert first.wait(3)
        independent.set()
        return "c"

    scopes = {"a": ["a.py"], "b": ["a.py", "c.py"], "c": ["c.py"], "d": ["d.py"]}
    jobs = [("a", a), ("b", b), ("c", c), ("d", lambda: "d")]
    assert pool.run_independent(jobs, scopes=scopes) == {key: key for key in scopes}
    assert all(not slot.busy_task_id for slot in pool.capacity.coding)


def test_same_file_assignments_serialize():
    from mana_agent.coding.scheduler import repository_scopes_overlap
    assert repository_scopes_overlap(["app.py"], ["app.py"])
    assert not repository_scopes_overlap(["a.py"], ["b.py"])


@pytest.mark.parametrize("mode", ["pause", "settled", "cycle"])
def test_coding_pool_waits_for_explicit_predecessor_without_delaying_independent_work(monkeypatch, mode):
    from threading import Event

    _flags(monkeypatch, MANA_ADAPTIVE_MULTI_AGENT_ENABLED=True)
    pool = CodingPool(AgentRegistry())
    parent_started, independent_started, parent_settled = Event(), Event(), Event()

    def parent():
        parent_started.set()
        assert independent_started.wait(5)
        parent_settled.set()
        return {"waiting": {"inbox_item_id": "approval"}} if mode == "pause" else {"ok": True}

    def independent():
        assert parent_started.wait(5)
        independent_started.set()
        return {"ok": True}

    def dependent():
        assert parent_settled.is_set()
        assert mode == "settled"
        return {"ok": True}

    jobs = [("dependent", dependent), ("parent", parent), ("independent", independent)]
    scopes = {"dependent": ["a.py"], "parent": ["a.py"], "independent": ["b.py"]}
    dependencies = {"dependent": ["parent"]}
    if mode == "cycle":
        dependencies["parent"] = ["dependent"]
        with pytest.raises(ValueError, match="cycle"):
            pool.run_independent(jobs, scopes=scopes, dependencies=dependencies)
        assert not parent_started.is_set()
    else:
        results = pool.run_independent(jobs, scopes=scopes, dependencies=dependencies)
        assert results["independent"]["ok"]
        if mode == "pause":
            assert results["dependent"]["waiting_dependencies"] == ["parent"]
        else:
            assert results["dependent"]["ok"]


def test_consult_peer_binds_the_canonical_registration():
    from mana_agent.coding.models import WorkspaceContext
    from mana_agent.coding.programmatic import ToolExecutionDispatcher
    from mana_agent.multi_agent.communication.consultation import consultation_registration
    from mana_agent.tool_runtime.providers import builtin_tools

    def consult_peer(**_arguments):
        return {"ok": True, "advisory": True}

    consult_peer.tool_registration = builtin_tools().resolve("consult_peer") or consultation_registration()
    from pathlib import Path
    registry = AgentRegistry()
    dispatcher = ToolExecutionDispatcher(
        WorkspaceContext(repository_path=Path("."), worktree_path=Path("."), allow_in_place_write=True),
        extra_tools={"consult_peer": consult_peer},
    )
    dispatcher.bind_runtime(
        registry=registry, actor_id=registry.find_by_role(AgentRole.CODING).agent_id, task_id="task-1",
    )
    assert "consult_peer" in dispatcher.tool_contracts


def test_disabled_consultation_is_not_offered(mode_gateway, monkeypatch):
    gateway, workflow = mode_gateway
    _flags(monkeypatch, MANA_AGENT_CONSULTATION_ENABLED=False)
    offered = []

    class Main:
        provider = "offline-fixture"
        model = "review"

        def decide_sync(self, messages, schema):
            proposal = json.loads(messages[-1].content)
            return main_review(proposal, "FINALIZE" if proposal["point"] == "completion" else "CONTINUE")

    class Coder:
        def with_tools(self, tools):
            offered.append({item.get("function", {}).get("name") for item in tools})
            return self

        async def generate(self, messages, *, continuation):
            return ModelResponse(tool_calls=[{
                "id": "done", "name": CODING_RESULT_TOOL,
                "args": {"disposition": "complete", "summary": "No edit required."},
            }])

    workflow.main_model = Main
    gateway._coding_agent = UnifiedCodingAgentFacade(
        repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Coder(), programmatic_tool_calling_enabled=False),
    )
    workflow.start("session", "Inspect app.py", mode="debug", repair=False,
                   workflow=workflow_choice(mode="debug", effect="read"))
    assert offered
    assert all("consult_peer" not in names for names in offered)


def test_plan_mode_stays_staged_when_flags_are_on(mode_gateway, monkeypatch):
    gateway, workflow = mode_gateway
    _flags(monkeypatch, MANA_ADAPTIVE_MULTI_AGENT_ENABLED=True, MANA_AGENT_CONSULTATION_ENABLED=True)
    from test_debug_plan_mode_contract import Decisions, draft
    result = workflow.start("session", "Add the handler behavior", mode="plan", repair=True,
                            llm=Decisions(draft()))
    task = workflow.board.get_task(result.data["task_id"])
    assert task.mode_workflow.get("adaptive_coding") is not True
    assert not any(str(child.decomposition_local_id).startswith("adaptive-coding")
                   for child in workflow.board.list_tasks(parent_task_id=task.task_id))


def test_external_codex_keeps_its_inner_loop(mode_gateway, monkeypatch):
    gateway, workflow = mode_gateway
    _flags(monkeypatch, MANA_ADAPTIVE_MULTI_AGENT_ENABLED=True, MANA_AGENT_CONSULTATION_ENABLED=True)
    proposed = []

    def propose(_prompt, **kwargs):
        proposed.append(kwargs.get("execution_mode"))
        patch = "*** Begin Patch\n*** Update File: app.py\n@@\n-before\n+after\n*** End Patch"
        return {"status": "completed", "output": json.dumps({"patch": patch})}

    async def verify(root, command, **kwargs):
        return {"passed": True, "exit_code": 0, "output": "focused check passed"}

    gateway._coding_agent = type("External", (), {
        "generate": staticmethod(propose), "active_engine_mode": "external",
        "supports_adaptive_repository_loop": False,
    })()
    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_isolated_verification", verify)
    from mana_agent.approval.policy import set_approval_mode
    from test_debug_plan_mode_contract import Decisions, draft
    set_approval_mode("full_access")
    gateway._entry_router.llm = Decisions(draft(), {"disposition": "in_scope", "reason": "Only app.py differs"})
    result = workflow.start("session", "Add the handler behavior", mode="auto", repair=True,
                            workflow=workflow_choice())
    assert proposed
    task = workflow.board.get_task(result.data["task_id"])
    assert task.mode_workflow.get("adaptive_coding") is not True
