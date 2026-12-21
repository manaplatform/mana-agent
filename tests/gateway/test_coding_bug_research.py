"""Production coding adapter delivery, steering and Activity regression coverage."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from mana_agent.chat.activity import project_activity
from mana_agent.chat.execution_trace import ExecutionTrace, classify_activity_category
from mana_agent.execution.autonomous_controller import AutonomousExecutionController
from mana_agent.execution.continuation_decision import CodingContinuationDecision
from mana_agent.execution.continuation_evaluator import ContinuationEvaluator
from mana_agent.gateway.config import ChatGatewayConfig
from mana_agent.gateway.turn_engine import process_chat_turn
from mana_agent.multi_agent.routing.agent_decision import AgentDecision


def run_turn(case, agent, **overrides):
    controller = AutonomousExecutionController(supervisor=case.supervisor, taskboard=case.board,
                                               evaluator=ContinuationEvaluator(case.model))
    original = controller.coding_research_runtime
    def runtime(**kwargs):
        return original(**kwargs, router=case.router)
    controller.coding_research_runtime = runtime
    args = dict(root=agent.working_directory, text=case.goal, chat_service=SimpleNamespace(), ask_service=SimpleNamespace(),
        coding_agent=agent, config=ChatGatewayConfig().normalized(), session_state={},
        gateway_task_id=case.item.task_id, supervisor_attempt_id=case.task.attempt_id, supervisor_lease_token=case.lease,
        autonomous_controller=controller, continuation_evaluator=controller.evaluator,
        coding_research_authorizer=lambda tool: None, coding_research_settings=case.settings,
        agent_decision=AgentDecision(intent="edit", code_editing_needed=True, selected_tools=["apply_patch"],
            confidence=1.0, verifier_passed=True, reasoning_summary="Resolve the coding bug", flow_action="none"))
    args.update(overrides)
    return process_chat_turn(**args)


@pytest.mark.parametrize("backend", ["internal", "external"])
def test_research_returns_to_same_task_backend_and_thread(coding_research_case, tmp_path, backend, monkeypatch):
    c = coding_research_case
    schemas = []
    decide_sync = c.model.decide_sync

    def record_schema(messages, schema, **kwargs):
        schemas.append(schema)
        return decide_sync(messages, schema, **kwargs)

    monkeypatch.setattr(c.model, "decide_sync", record_schema)

    class Agent:
        supports_gateway_task_identity = True
        active_engine_mode = backend
        working_directory = tmp_path
        resume_thread_id = "original-thread"
        def __init__(self):
            self.calls = []
        def generate(self, request, **kwargs):
            self.calls.append((request, kwargs))
            if len(self.calls) == 1:
                return {**c.result, "backend": backend, "thread_id": "original-thread", "continuation_context": {"commands_run": ["already completed"]}}
            assert "Main Model continuation" in request
            assert "migration" in request
            assert kwargs["gateway_task_id"] == c.item.task_id
            assert kwargs["coding_resume_context"]["commands_run"] == ["already completed"]
            return {"status": "completed", "answer": "Applied researched fix", "changed_files": ["app.py"], "thread_id": "original-thread"}
        generate_auto_execute = generate
    agent = Agent()
    c.model.responses = [c.decision(research_plan=c.plan), c.decision(research_recommendation={
        "summary": "Inspect the migration guide and match widget 2.0", "source_urls": ["https://docs.example.org/migration"], "applicability": "uncertain"}),
        c.decision("FINALIZE")]
    result = run_turn(c, agent)
    assert len(schemas) == 3
    for schema in schemas[:2]:
        assert set(schema.model_json_schema()["properties"]["action"]["enum"]) == {
            "CONTINUE", "REPLAN", "WAIT_FOR_USER", "BLOCKED",
        }
    assert schemas[2] is CodingContinuationDecision
    assert len(agent.calls) == 2
    assert agent.calls[1][1]["coding_continuation_id"].startswith("research-")
    assert len(c.router.calls) == 1
    assert agent.resume_thread_id == "original-thread"
    assert result.used_coding_agent and not result.error
    assert result.answer == "Applied researched fix"


def test_invalid_main_decision_stops_without_another_coding_attempt(coding_research_case, tmp_path):
    c = coding_research_case
    calls = []
    def generate(*args, **kwargs):
        calls.append(kwargs)
        return c.result
    agent = SimpleNamespace(working_directory=tmp_path, supports_gateway_task_identity=True, generate=generate)
    c.model.responses = [{"intent": "research"}]
    result = run_turn(c, agent)
    assert len(calls) == 1
    assert not c.router.calls
    assert result.error_code == "CODING_RESEARCH_DECISION_INVALID"
    assert result.retry_possible is False
    assert result.payload["pending_required_work"]


@pytest.mark.parametrize("receipt_matches", [True, False])
def test_retry_of_failed_native_handoff_requires_exact_missing_reply(coding_research_case, tmp_path, monkeypatch, receipt_matches):
    from mana_agent.execution.continuation_decision import ContinuationDecision
    from mana_agent.execution_supervisor.models import (
        ExecutionState, RecoveryAction, RecoveryDecision, RetryCategory, SideEffectClassification,
    )
    from mana_agent.llm.engine import _conversation_fingerprint
    from mana_agent.llm.messages import AssistantMessage, UserMessage, messages_from_records
    from mana_agent.llm.types import ContinuationState

    c = coding_research_case
    c.supervisor.store.update_task(c.item.task_id, lambda task: setattr(task, "side_effect_classification", SideEffectClassification.READ_ONLY))
    reply = json.dumps({"summary": "Need upstream evidence", "debugging_report": c.report})
    saved_reply = reply if receipt_matches else reply.replace("Need upstream evidence", "Need another source")
    history = [UserMessage(c.goal), AssistantMessage(reply)]
    receipt = ContinuationState(
        provider="openai", model="fixture", endpoint="responses", message_count=len(history),
        message_fingerprint=_conversation_fingerprint(history),
        items=[{"type": "message", "role": "assistant", "content": [
            {"type": "output_text", "text": saved_reply},
        ]}],
    )
    preserved = {"executed_operations": [], "changed_files": [], "commands_run": [], "verification_results": []}
    saved = {**preserved, "native_messages": [history[0].model_dump(mode="json")],
             "native_continuation": receipt.model_dump(mode="json"), "native_pending_calls": []}
    runtime = c.runtime()
    decision = ContinuationDecision.model_validate(c.decision(remaining_work="Continue the existing investigation"))
    delivery = runtime.prepare_delivery(decision, {**c.result, "continuation_context": saved})
    ticket = delivery["continuation_id"]
    runtime.begin_delivery(ticket)
    runtime.acknowledge_delivery(ticket, {
        "status": "failed", "backend": "internal", "error_code": "INTERNAL_EXECUTION_FAILED",
        "continuation_context": {**preserved, "coding_continuation_id": ticket,
                                 "native_messages": [], "native_continuation": None, "native_pending_calls": []},
    })
    c.supervisor.transition(c.item.task_id, ExecutionState.FAILED, reason="INTERNAL_EXECUTION_FAILED")
    monkeypatch.setattr(c.supervisor.retry_policy, "backoff_seconds", lambda *_: 0)
    c.supervisor.retry(c.item.task_id, RecoveryDecision(
        decision_id="retry-debugging-handoff", task_id=c.item.task_id,
        action=RecoveryAction.RETRY, retry_category=RetryCategory.MODEL,
        reason="Operator retry", same_task_retry_authorized=True, safe_to_continue=True,
    ))
    c.supervisor.release_retry(c.item.task_id)
    c.task, c.lease = c.supervisor.acquire_lease(c.item.task_id, owner="retry-worker")
    c.supervisor.start(c.item.task_id, attempt_id=c.task.attempt_id, lease_token=c.lease)

    dispatched = []

    def generate(request, **kwargs):
        dispatched.append(kwargs["coding_continuation_id"])
        context = kwargs["coding_resume_context"]
        assert _conversation_fingerprint(messages_from_records(context["native_messages"])) == receipt.message_fingerprint
        assert context["executed_operations"] == saved["executed_operations"]
        assert kwargs["gateway_task_id"] == c.item.task_id
        return {"status": "completed", "answer": "Resumed debugging"}

    agent = SimpleNamespace(working_directory=tmp_path, active_engine_mode="internal",
                            supports_gateway_task_identity=True, generate=generate)
    c.model.responses = [c.decision("FINALIZE")]
    result = run_turn(c, agent)
    if receipt_matches:
        new_ticket, = dispatched
        assert new_ticket != ticket
        assert result.answer == "Resumed debugging" and not result.error
    else:
        assert not dispatched
        assert result.error_code == "INTERNAL_EXECUTION_FAILED"


def test_live_steering_is_consumed_before_coding_resumes(coding_research_case, tmp_path):
    c = coding_research_case
    state = {}
    calls = []
    def generate(request, **kwargs):
        calls.append(request)
        if len(calls) == 1:
            state["pending_steering"] = [{"status": "pending", "kind": "guidance", "text": "Preserve the existing public API", "request_id": "steer-test"}]
            return c.result
        assert "Preserve the existing public API" in request
        return {"status": "completed", "answer": "Implemented", "changed_files": ["app.py"]}
    agent = SimpleNamespace(working_directory=tmp_path, supports_gateway_task_identity=True, generate=generate)
    c.model.responses = [c.decision(remaining_work="Continue local debugging"), c.decision("FINALIZE")]
    run_turn(c, agent, session_state=state)
    assert len(calls) == 2
    assert state["pending_steering"][0]["status"] == "applied"


def test_research_activity_is_public_and_stays_in_coding_box():
    kind = "investigation.coding_research.finding"
    projected = project_activity({"type": kind, "title": "Sourced recommendation", "task_id": "task", "execution_id": "turn",
                                  "agent_id": "main", "backend": "external", "operation_id": "research-op",
                                  "status": "success", "metadata": {"phase": "coding", "evidence_status": "unverified"}})
    assert projected is not None
    assert classify_activity_category(kind, metadata={"backend": "external"}) == "coding"
    trace = ExecutionTrace("turn")
    trace.apply_event(projected)
    assert len(trace.coding_events) == 1
    assert not trace.main_events


def test_inspection_uses_only_observed_sources_and_no_mutation_tools(coding_research_case):
    from mana_agent.multi_agent.agents.tool_runner_agent import current_operation

    c = coding_research_case
    inspected = []
    def inspect(url):
        request = current_operation().request
        assert request.tool_identity == "browser:browser_inspect"
        assert request.task_id == c.item.task_id
        assert request.arguments == {"url": url}
        inspected.append(url)
        return {"ok": True, "url": url, "text": "Version 2 migration guide"}
    inspect_plan = {"objective": "Inspect version applicability", "inspect_urls": ["https://docs.example.org/migration"]}
    c.model.responses = [c.decision(research_plan=c.plan), c.decision(research_plan=inspect_plan), c.decision()]
    runtime = c.runtime(inspector=inspect)
    runtime.decide(goal=c.goal, result=c.result)
    assert inspected == ["https://docs.example.org/migration"]
    assert next(iter(runtime.state["inspections"].values()))["evidence_kind"] == "source_page"


def test_unknown_source_cannot_be_opened(coding_research_case):
    from mana_agent.coding.research import CodingResearchError
    c = coding_research_case
    c.model.responses = [c.decision(research_plan={"objective": "Read unseen source", "inspect_urls": ["https://unseen.example.org/doc"]})]
    with pytest.raises(CodingResearchError, match="observed"):
        c.runtime(inspector=lambda _: pytest.fail("must not open an unseen source")).decide(goal=c.goal, result=c.result)


def test_main_model_wait_uses_durable_human_input_callback(coding_research_case, tmp_path):
    c = coding_research_case
    agent = SimpleNamespace(working_directory=tmp_path, supports_gateway_task_identity=True,
                            generate=lambda *args, **kwargs: c.result)
    c.model.responses = [c.decision("WAIT_FOR_USER", user_message="Which supported widget release must remain compatible?")]
    requests = []
    def wait(question, decision_id):
        requests.append((question, decision_id))
        return "durable-inbox-item"
    result = run_turn(c, agent, coding_research_waiter=wait)
    assert len(requests) == 1
    assert result.payload["permission_request_id"] == "durable-inbox-item"
    assert result.payload["status"] == "waiting"
    assert result.payload["goal_satisfied"] is False


def test_parent_task_tool_budget_remains_enforced(coding_research_case):
    from mana_agent.coding.research import CodingResearchError
    c = coding_research_case
    c.supervisor.store.update_task(c.item.task_id, lambda task: setattr(task, "autonomous_tool_calls", 1))
    c.model.responses = [c.decision(research_plan=c.plan)]
    with pytest.raises(CodingResearchError, match="Parent task tool budget"):
        c.runtime(max_tool_calls=1).decide(goal=c.goal, result=c.result)
    assert not c.router.calls


def test_researched_fix_still_runs_the_existing_integration_gate(coding_research_case, tmp_path, monkeypatch):
    c = coding_research_case
    calls, gate_calls = [], []
    def generate(*args, **kwargs):
        calls.append(kwargs)
        return c.result if len(calls) == 1 else {"status": "completed", "answer": "Applied fix", "changed_files": ["app.py"]}
    def gate(**kwargs):
        gate_calls.append(kwargs)
        return SimpleNamespace(passed=False, error_code="INCOMPLETE_FEATURE_WIRING", result=kwargs["core_result"])
    monkeypatch.setattr("mana_agent.gateway.turn_engine.FeatureIntegrationCoordinator", lambda **_: SimpleNamespace(run=gate))
    agent = SimpleNamespace(working_directory=tmp_path, supports_gateway_task_identity=True, generate=generate)
    c.model.responses = [c.decision(research_plan=c.plan), c.decision(), c.decision("FINALIZE")]
    result = run_turn(c, agent)
    assert len(calls) == 2 and len(gate_calls) == 1
    assert result.error_code == "INCOMPLETE_FEATURE_WIRING"
    assert gate_calls[0]["gateway_task_id"] == c.item.task_id
