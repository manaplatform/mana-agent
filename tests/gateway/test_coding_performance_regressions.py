"""Regression coverage for adaptive coding supervision, slots, and stall recovery."""

from __future__ import annotations

import json
from threading import Event, Lock

import pytest

from mana_agent.approval.policy import set_approval_mode
from mana_agent.coding.adaptive_progress import AdaptiveProgress
from mana_agent.coding.facade import UnifiedCodingAgentFacade
from mana_agent.coding.internal_engine import InternalCodingEngine
from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
from mana_agent.coding.supervision import StallReviewDecision
from mana_agent.llm.types import ModelResponse
from mana_agent.multi_agent.core.types import AgentRole
from mana_agent.multi_agent.registry.agent_registry import AgentRegistry
from mana_agent.multi_agent.runtime.coding_pool import CodingPool
from test_debug_plan_mode_contract import main_review, mode_gateway as mode_gateway, workflow_choice
from test_multidimensional_broadcast import _approve_if_needed, _flags


def _tool_results(messages):
    results = []
    for message in messages:
        if getattr(message, "role", "") != "tool":
            continue
        try:
            payload = json.loads(message.content)
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict):
            results.append(payload)
    return results


def _blocked(summary):
    return CODING_RESULT_TOOL, {
        "disposition": "blocked", "summary": summary, "blocker_kind": "no_progress",
    }


async def _pass_checkout_check(_root, _command, *, task_id, **_kwargs):
    return {"passed": True, "exit_code": 0, "output": "focused check passed"}


def test_four_jobs_do_not_exhaust_slots_through_double_reservation(monkeypatch):
    _flags(monkeypatch, MANA_ADAPTIVE_MULTI_AGENT_ENABLED=True, MANA_CODING_SLOTS=4)
    pool = CodingPool(AgentRegistry())
    started = []
    lock = Lock()

    def job(name):
        def run():
            with lock:
                started.append(name)
            return name
        return run

    jobs = [(letter, job(letter)) for letter in "abcd"]
    scopes = {letter: [f"{letter}.py"] for letter in "abcd"}
    assigned = {slot.agent_id: slot.agent_id for slot in pool.capacity.coding}
    mapping = {letter: pool.capacity.coding[index].agent_id for index, letter in enumerate("abcd")}
    results = pool.run_independent(jobs, scopes=scopes, assigned=mapping)
    assert results == {letter: letter for letter in "abcd"}
    assert sorted(started) == list("abcd")
    assert all(not slot.busy_task_id for slot in pool.capacity.coding)
    assert assigned  # identities remain addressable after release


def test_coding_owners_retain_distinct_identities(monkeypatch):
    _flags(monkeypatch, MANA_ADAPTIVE_MULTI_AGENT_ENABLED=True, MANA_CODING_SLOTS=4)
    registry = AgentRegistry()
    pool = CodingPool(registry)
    owners = [slot.agent_id for slot in pool.capacity.coding]
    assert len(set(owners)) == 4
    primary = registry.find_by_role(AgentRole.CODING)
    assert registry.resolve_coding_owner(owners[2]).agent_id == owners[2]
    assert registry.resolve_coding_owner(owners[2]).agent_id != primary.agent_id or owners[2] == primary.agent_id
    with pytest.raises(Exception):
        registry.resolve_coding_owner("missing-coding-owner")
    assert registry.resolve_coding_owner("coding_agent").role == AgentRole.CODING
    assert registry.resolve_coding_owner("lane:coding").role == AgentRole.CODING
    assert registry.resolve_coding_owner("").agent_id == primary.agent_id
    assert registry.resolve_coding_owner("main").agent_id == primary.agent_id
    assert registry.resolve_coding_owner("gateway:multi_task").agent_id == primary.agent_id
    assert registry.resolve_coding_owner(registry.find_by_role(AgentRole.MAIN).agent_id).agent_id == primary.agent_id


def test_repeated_inspection_cannot_indefinitely_defer_recovery():
    progress = AdaptiveProgress()
    progress.edit_sources["app.py"] = [1, 2, 3]
    observation = progress.assess(
        "read_file", {"path": "app.py"}, {"ok": True, "content": "VALUE = 1\n"},
        goal="Set VALUE to 2", targets={"app.py"},
    )
    decisions = []
    for _ in range(8):
        decisions.append(progress.advance_engineering(
            [observation], 2, inspecting=True, target_located=False, outcome=()))
    assert progress.recovering
    assert progress.decisions_without_outcome >= 6
    assert "replan" in decisions


def test_advisory_tools_appear_in_authorized_inventories(monkeypatch):
    from mana_agent.tools.contracts import coding_tool_registrations
    names = {item.name for item in coding_tool_registrations()}
    assert "consult_peer" in names
    assert "analyze_tool_output" in names


def test_cancellation_releases_coding_slots(monkeypatch):
    _flags(monkeypatch, MANA_ADAPTIVE_MULTI_AGENT_ENABLED=True, MANA_CODING_SLOTS=4)
    pool = CodingPool(AgentRegistry())
    started = Event()

    def hold():
        started.set()
        raise RuntimeError("cancelled")

    results = pool.run_independent([("hold", hold)], scopes={"hold": ["a.py"]})
    assert results["hold"]["ok"] is False
    assert started.is_set()
    assert all(not slot.busy_task_id for slot in pool.capacity.coding)


def test_peer_and_tools_use_assigned_slot_models(mode_gateway, monkeypatch):
    gateway, workflow = mode_gateway
    set_approval_mode("full_access")
    _flags(monkeypatch, MANA_ADAPTIVE_MULTI_AGENT_ENABLED=True, MANA_AGENT_CONSULTATION_ENABLED=True,
           MANA_CODING_SLOTS=4, MANA_TOOLS_MODEL_SLOTS=8)
    gateway._execution_registry = AgentRegistry(default_main_agent_id="main")
    (gateway.root / "app.py").write_text("PREFIX = '/v1'\n")
    seen = []

    class Recorder:
        def __init__(self, role, slot):
            self.role, self.slot = role, slot

        def decide_sync(self, messages, schema):
            seen.append((self.role, self.slot))
            if self.role == AgentRole.TOOL:
                return {"interpretation": "The receipt shows the stale prefix."}
            return {"hypothesis": "Prefix is stale.", "falsification": "PREFIX is /api.",
                    "proposed_change": "Update PREFIX."}

    def advisory(role, slot_id, child_id):
        return Recorder(role, slot_id)

    monkeypatch.setattr(workflow, "_advisory_model", advisory)
    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_checkout_verification", _pass_checkout_check)

    class Main:
        provider, model = "offline-fixture", "supervisor"

        def decide_sync(self, messages, schema):
            payload = json.loads(messages[-1].content)
            return main_review(payload, "FINALIZE" if payload["point"] == "completion" else "CONTINUE")

    class Coder:
        def with_tools(self, tools):
            self.names = {entry["function"]["name"] for entry in tools}
            return self

        async def generate(self, messages, *, continuation):
            self.turns = getattr(self, "turns", 0) + 1
            results = _tool_results(messages)
            observed = any(item.get("content") or item.get("reused") or item.get("path") == "app.py"
                           for item in results)
            if self.turns > 12:
                name, args = _blocked("The slot-model fixture exceeded its bounded coding turns.")
            elif any(item.get("passed") is True for item in results):
                name, args = CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Verified."}
            elif (gateway.root / "app.py").read_text().startswith("PREFIX = '/api'"):
                name, args = ISOLATED_CHECK_TOOL, {"argv": ["python", "-c", "import app; assert app.PREFIX == '/api'"]}
            elif not observed:
                name, args = "read_file", {"path": "app.py"}
            elif "analyze_tool_output" in getattr(self, "names", ()) and not any(
                    item.get("interpretation") for item in results):
                name, args = "analyze_tool_output", {"question": "What failed?", "slot_id": "tools-2"}
            else:
                name, args = "write_file", {"path": "app.py", "content": "PREFIX = '/api'\n"}
            return ModelResponse(tool_calls=[{"id": f"step-{self.turns}-{len(results)}", "name": name, "args": args}])

    workflow.main_model = Main
    gateway._coding_agent = UnifiedCodingAgentFacade(
        repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Coder(), programmatic_tool_calling_enabled=False),
    )
    result = workflow.start("session", "Fix the route prefix to /api and verify.",
                            mode="debug", repair=True, workflow=workflow_choice(mode="debug"))
    result = _approve_if_needed(workflow, result)
    assert result.status == "success", result.message
    assert any(role == AgentRole.TOOL and slot == "tools-2" for role, slot in seen)


def test_recorded_read_loop_receives_actionable_stall_guidance(mode_gateway, monkeypatch):
    gateway, workflow = mode_gateway
    set_approval_mode("full_access")
    gateway._autonomous_controller.config.max_no_progress_cycles = 1
    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_checkout_verification", _pass_checkout_check)
    (gateway.root / "app.py").write_text("VALUE = 1\n")
    reads = {"count": 0}
    guidance = []

    class Main:
        provider, model = "offline-fixture", "supervisor"

        def decide_sync(self, messages, schema):
            payload = json.loads(messages[-1].content)
            if payload["point"] == "stalled":
                decision = main_review(payload, "CONTINUE")
                decision.update(directive="START_EDIT", target="app.py",
                                objective="Set VALUE to 2 in app.py.",
                                reason="The current source already shows VALUE = 1.",
                                summary="Apply the scoped VALUE correction now.")
                return decision
            return main_review(payload, "FINALIZE" if payload["point"] == "completion" else "CONTINUE")

    class Coder:
        def with_tools(self, tools):
            return self

        async def generate(self, messages, *, continuation):
            text = "\n".join(str(getattr(m, "content", "")) for m in messages)
            guidance.extend(part for part in text.splitlines() if "START_EDIT" in part)
            results = _tool_results(messages)
            if (gateway.root / "app.py").read_text() == "VALUE = 2\n" and any(row.get("passed") is True for row in results):
                name, args = CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Updated VALUE."}
            elif (gateway.root / "app.py").read_text() == "VALUE = 2\n":
                name, args = ISOLATED_CHECK_TOOL, {"argv": ["python", "-c", "import app; assert app.VALUE == 2"]}
            elif any("START_EDIT" in str(getattr(m, "content", "")) for m in messages):
                name, args = "write_file", {"path": "app.py", "content": "VALUE = 2\n"}
            elif reads["count"] >= 20:
                name, args = _blocked("Stall guidance did not arrive before the fixture read bound.")
            else:
                reads["count"] += 1
                name, args = "read_file", {"path": "app.py"}
            return ModelResponse(tool_calls=[{"id": f"loop-{reads['count']}-{len(results)}", "name": name, "args": args}])

    workflow.main_model = Main
    gateway._coding_agent = UnifiedCodingAgentFacade(
        repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Coder(), programmatic_tool_calling_enabled=False),
    )
    result = workflow.start("session", "Set VALUE to 2 in app.py and verify.",
                            mode="debug", repair=True, workflow=workflow_choice(mode="debug"))
    result = _approve_if_needed(workflow, result)
    assert result.status == "success", result.message
    assert guidance
    assert reads["count"] < 51
    assert (gateway.root / "app.py").read_text() == "VALUE = 2\n"


def test_start_edit_guidance_is_delivered_to_coding():
    decision = StallReviewDecision.model_validate({
        "review_id": "rev-1", "action": "CONTINUE", "questions": [],
        "directive": "START_EDIT", "target": "src/api/routes.py",
        "objective": "Correct the route prefix registration.",
        "reason": "The current source identifies the mismatch.",
        "summary": "Apply the scoped route correction now.",
    })
    text = decision.guidance()
    assert text.startswith("START_EDIT [src/api/routes.py]")
    assert "Correct the route prefix registration." in text
