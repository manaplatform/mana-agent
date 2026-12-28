"""Production-path contracts for adaptive broadcast, slots, and simple-task cost."""

from __future__ import annotations

import getpass
import json
import sys
from threading import Lock

import pytest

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
        "MANA_CODING_SLOTS": 1,
        "MANA_TOOLS_MODEL_SLOTS": 0,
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
        result = workflow.wait_for_response(result.data["task_id"], pending, timeout=12)
    return result


def test_default_concurrency_and_flags_stay_off():
    config = load_agent_broadcast_config()
    assert config.adaptive_multi_agent_enabled is False
    assert config.consultation_enabled is False
    assert config.broadcast_enabled is False
    assert config.effective_coding_slots() == 1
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
    values = _flags(monkeypatch)
    monkeypatch.setattr("mana_agent.config.user_config.save_user_config",
                        lambda patch, *, merge: values.update(patch))
    active = configure_team_profile(enabled=True)
    assert active["logical_coding_slots"] == 4 and active["logical_tools_slots"] == 8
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
        assert finished.is_set()
        return "b"

    def c():
        assert first.wait(3)
        independent.set()
        return "c"

    scopes = {"a": ["a.py"], "b": ["a.py"], "c": ["c.py"], "d": ["d.py"]}
    jobs = [("a", a), ("b", b), ("c", c), ("d", lambda: "d")]
    assert pool.run_independent(jobs, scopes=scopes) == {key: key for key in scopes}
    assert all(not slot.busy_task_id for slot in pool.capacity.coding)


def test_same_file_assignments_serialize():
    from mana_agent.coding.scheduler import repository_scopes_overlap
    assert repository_scopes_overlap(["app.py"], ["app.py"])
    assert not repository_scopes_overlap(["a.py"], ["b.py"])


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
