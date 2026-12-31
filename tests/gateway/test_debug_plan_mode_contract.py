"""Mode contracts across the real TaskBoard, supervisor, and human inbox."""

from __future__ import annotations

from contextlib import nullcontext
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Event
from types import SimpleNamespace

import pytest

from ci_wait import ci_wait_seconds
from repository_investigation_fixture import codex_inspection_report, evidence_call, inspection, investigation
from mana_agent.agent.mode import CodingWorkflowDecision, ModePhase, PlanRevision, PlanStep
from mana_agent.agent.plan_service import EvidenceRequest, PlanService
from mana_agent.config.autonomous_config import AutonomousExecutionConfig
from mana_agent.execution.autonomous_controller import AutonomousExecutionController
from mana_agent.execution_supervisor.models import ActionRequestState, ExecutionState, utc_now
from mana_agent.gateway.lane_coordinator import LaneCoordinator
from mana_agent.gateway.lanes import LaneId, LaneTaskState
from mana_agent.gateway.mode_workflow import ModeWorkflow, validate_step_patch
from mana_agent.human_inbox import default_human_inbox_service
from mana_agent.human_inbox.models import InboxStatus, ResponseOperation
from mana_agent.llm.types import ModelResponse
from mana_agent.multi_agent.registry.agent_registry import AgentRegistry


def draft(path="app.py"):
    return {
        "action": "draft", "reason": "Scope identified",
        "draft": {
            "objectives": ["Handle the failure"], "findings": "The handler returns the wrong value.",
            "scope": ["Change the handler"], "exclusions": ["New behavior elsewhere"],
            "steps": [
                {"step_id": "fix", "instruction": "Fix the handler", "changes": {path: ["update"]},
                 "acceptance_criteria": ["The handler returns a value"]},
                {"step_id": "verify", "instruction": "Run the focused check", "depends_on": ["fix"],
                 "verification": [{"argv": ["python", "app.py"]}],
                 "acceptance_criteria": ["The focused check passes"]},
            ],
        },
    }


class Decisions:
    def __init__(self, *decisions):
        self.decisions = iter(decisions)
        self.inputs = []

    def decide_sync(self, messages, schema):
        self.inputs.append(json.loads(messages[-1].content))
        payload = next(self.decisions)
        return {"decision": payload} if schema["title"] == "ModeDecision" else payload

    def with_tools(self, _tools):
        pytest.fail("Repository inspection must not start a second model loop")


def workflow_choice(*, mode="auto", effect="write"):
    return CodingWorkflowDecision(
        mode=mode, requested_effect=effect, objective="Add the handler behavior",
        reason="A repository behavior is missing", investigation_scope="app.py and its tests",
        expected_result="The handler returns a value", risk_and_uncertainty="Potential caller regression",
        verification_requirements=("Run the focused handler check",),
    )


@pytest.fixture
def coding_with_main_review(mode_gateway, monkeypatch):
    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine

    gateway, workflow = mode_gateway
    reviews = []
    calls = []

    class Main:
        model = "main-test-model"
        provider = "test-provider"

        def decide_sync(self, messages, schema):
            proposal = json.loads(messages[-1].content)
            prompt = str(getattr(messages[0], "content", ""))
            assert schema.__name__ == ("StallReviewDecision" if proposal["point"] == "stalled" else "CodingReviewDecision")
            if proposal["point"] == "stalled":
                assert "Select exactly one directive" in prompt
            else:
                assert "Select exactly one directive" not in prompt
                assert "START_EDIT" not in prompt
            if proposal["point"] == "mission":
                assert "This is a mission review" in prompt
                assert "Do not include stalled-review fields" in prompt
            if proposal["point"] == "sensitive_action":
                assert "This is a sensitive-action review" in prompt
                assert "two or more choices" in prompt
            reviews.append(proposal)
            return reviewer(proposal)

    class Coder:
        def with_tools(self, tools):
            return self

        async def generate(self, messages, *, continuation):
            selection = next(actions)
            group = selection if isinstance(selection, list) else [selection]
            if inspect_history:
                inspect_history(group[0][0], messages)
            tool_calls = [{"id": f"coder-{len(calls) + index}", "name": name, "args": args}
                          for index, (name, args) in enumerate(group)]
            calls.extend(tool_calls)
            return ModelResponse(tool_calls=tool_calls)

    async def verify(_root, _command, *, task_id):
        return {"passed": True, "exit_code": 0, "output": "focused check passed"}

    def configure(selections, review, *, observe_history=None, mode="auto"):
        nonlocal actions, reviewer, inspect_history
        actions, reviewer, inspect_history = iter(selections), review, observe_history
        workflow.main_model = Main
        gateway._coding_agent = UnifiedCodingAgentFacade(
            repo_root=gateway.root, default_mode="internal",
            internal_engine=InternalCodingEngine(llm_client=Coder(), programmatic_tool_calling_enabled=False),
        )
        return workflow.start("session", "Fix app.py and verify the requested behavior", mode=mode, repair=True,
                              workflow=workflow_choice(mode=mode))

    actions, reviewer, inspect_history = iter(()), None, None
    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_checkout_verification", verify)
    return gateway, workflow, configure, reviews, calls


def main_review(proposal, action, summary="Continue within the assigned goal"):
    result = {"review_id": proposal["review_id"], "action": action, "summary": summary, "questions": []}
    if proposal["point"] == "stalled":
        write_allowed = proposal["observations"].get("write_allowed", True)
        result.update(directive="START_EDIT" if write_allowed else "CHECK_ONE_FACT",
                      target="app.py", objective="Resolve the handler mismatch",
                      reason="The retained handler is current")
        if not write_allowed:
            result["missing_fact"] = "Which handler currently serves the failing route?"
    return result


@pytest.mark.parametrize("mode", ["auto", "debug"])
def test_main_coding_review_returns_completion_to_the_same_coder(coding_with_main_review, mode):
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL

    gateway, workflow, configure, reviews, calls = coding_with_main_review
    complete = (CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Updated and checked app.py."})

    def decide(proposal):
        if proposal["point"] == "mission":
            return main_review(proposal, "CONTINUE")
        assert proposal["point"] == "completion"
        assert proposal["checks"][-1]["passed"] is True
        if len(reviews) == 2:
            return main_review(proposal, "REPLAN", "Run a check for callers before completion.")
        return main_review(proposal, "FINALIZE")

    def observe_history(name, messages):
        if name == ISOLATED_CHECK_TOOL and len(calls) == 5:
            assert messages[-1].tool_call_id == calls[-1]["id"]
            assert json.loads(messages[-1].content)["decision"] == "REPLAN"

    outcome = configure([
        ("read_file", {"path": "app.py", "start_line": 1, "end_line": 1}),
        ("read_file", {"path": "app.py"}),
        ("write_file", {"path": "app.py", "content": "fixed\n"}),
        (ISOLATED_CHECK_TOOL, {"argv": ["python", "app.py"]}),
        complete,
        (ISOLATED_CHECK_TOOL, {"argv": ["python", "check_callers.py"]}),
        complete,
    ], decide, observe_history=observe_history, mode=mode)
    assert outcome.status == "success", outcome.message
    assert (gateway.root / "app.py").read_text() == "fixed\n"
    assert [review["point"] for review in reviews] == ["mission", "completion", "completion"]
    assert len({review["coding_task_id"] for review in reviews}) == 1
    parent = workflow.board.get_task(outcome.data["task_id"])
    assert parent.mode_workflow["main_supervision"]["assignment"]["model"] == "main-test-model"


@pytest.mark.parametrize("mode", ["auto", "debug"])
@pytest.mark.parametrize("repeat_unverified", [False, True])
def test_completion_can_address_missing_verification_after_a_shape_rejection(
        coding_with_main_review, mode, repeat_unverified):
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL

    _, _, configure, reviews, calls = coding_with_main_review
    complete = (CODING_RESULT_TOOL, {"disposition": "complete", "summary": "The requested change is ready."})
    observed = []

    def decide(proposal):
        if proposal["point"] == "completion":
            assert proposal["checks"][-1]["passed"] is True
            return main_review(proposal, "FINALIZE")
        return main_review(proposal, "CONTINUE")

    def observe_history(_name, messages):
        observed[:] = [json.loads(msg.content) for msg in messages if msg.role == "tool"]

    selections = [
        ("write_file", {"path": "app.py", "content": "fixed\n"}),
        (CODING_RESULT_TOOL, {"disposition": "complete", "summary": ""}),
        complete,
    ]
    selections.extend([complete] if repeat_unverified else [
        (ISOLATED_CHECK_TOOL, {"argv": ["python", "app.py"]}), complete,
    ])
    result = configure(selections, decide, observe_history=observe_history, mode=mode)
    assert [item["reason_code"] for item in observed if item.get("error_code") == "CODING_RESULT_REJECTED"] == [
        "CODING_RESULT_REJECTED", "VERIFICATION_REQUIRED",
    ]
    assert len(calls) == len(selections)
    if repeat_unverified:
        assert result.status == "error" and "passing focused verification" in result.message
        assert all(review["point"] != "completion" for review in reviews)
    else:
        assert result.status == "success", result.message
        assert sum(review["point"] == "completion" for review in reviews) == 1


@pytest.mark.parametrize("response", ["replan", "invalid", "stale"])
def test_main_coding_review_fences_a_destructive_action(coding_with_main_review, monkeypatch, response):
    from mana_agent.coding.background_review import BackgroundCodingReview
    from mana_agent.coding.models import CODING_RESULT_TOOL

    gateway, workflow, configure, reviews, calls = coding_with_main_review
    app = gateway.root / "app.py"
    patch = "*** Begin Patch\n*** Delete File: app.py\n*** End Patch"
    mission_summary = "Continue within the assigned goal."
    blocked_summary = "No authorized repair found."
    release_mission = Event()
    start_review = BackgroundCodingReview.start

    def start(self, point, observation):
        if point == "sensitive_action":
            release_mission.set()
        return start_review(self, point, observation)

    monkeypatch.setattr(BackgroundCodingReview, "start", start)

    def decide(proposal):
        if proposal["point"] == "mission":
            if response == "replan":
                # Deliver mission guidance after the patch receives its review result.
                assert release_mission.wait(10), "The Coder did not reach sensitive-action review"
            return main_review(proposal, "CONTINUE", mission_summary)
        assert proposal["point"] == "sensitive_action"
        assert app.read_bytes() == b"before\n"
        assert proposal["observations"]["actions"][0]["call_id"] == calls[-1]["id"]
        if response == "stale":
            app.write_text("changed while Main was reviewing\n")
            return main_review(proposal, "CONTINUE")
        if response == "invalid":
            return {**main_review(proposal, "CONTINUE"), "review_id": "other-review"}
        return main_review(proposal, "REPLAN", "Preserve the file and reconsider the change.")

    def observe_history(name, messages):
        if name == CODING_RESULT_TOOL:
            receipt, = [message for message in messages
                        if message.role == "tool" and message.tool_call_id == calls[-1]["id"]]
            feedback = json.loads(receipt.content)
            assert feedback["error_code"] == "MAIN_REVIEW"
            assert feedback["decision"] == "REPLAN"
            assert feedback["executed"] == 0
            assert not any(message.role == "user" and mission_summary in message.content
                           for message in messages[messages.index(receipt) + 1:])

    result = configure([
        ("apply_patch", {"patch": patch}),
        (CODING_RESULT_TOOL, {"disposition": "blocked", "summary": blocked_summary,
                             "blocker_kind": "repository"}),
    ], decide, observe_history=observe_history)
    assert result.status == "error"
    if response == "replan":
        assert blocked_summary in result.message
    assert app.read_text() == ("changed while Main was reviewing\n" if response == "stale" else "before\n")
    assert [review["point"] for review in reviews] == ["mission", "sensitive_action"]
    assert len(calls) == (2 if response == "replan" else 1)
    assert not workflow.lane.execution_supervisor.store.actions_for_task(reviews[-1]["coding_task_id"])


def test_question_schema_requires_two_choices_or_none():
    from pydantic import ValidationError
    from mana_agent.agent.plan_service import Question
    from mana_agent.coding.supervision import CodingReviewDecision

    schema = Question.model_json_schema()["properties"]["choices"]
    assert schema["description"].startswith("Leave empty for a free-text question")
    assert any(option.get("maxItems") == 0 for option in schema["anyOf"])
    assert any(option.get("minItems") == 2 for option in schema["anyOf"])
    review_choices = CodingReviewDecision.model_json_schema()["$defs"]["Question"]["properties"]["choices"]
    assert any(option.get("minItems") == 2 for option in review_choices["anyOf"])
    Question.model_validate({
        "field_id": "scope", "prompt": "Which files should change?",
        "reason": "The requested edit needs a write scope.",
    })
    Question.model_validate({
        "field_id": "scope", "prompt": "Which files should change?",
        "reason": "The requested edit needs a write scope.",
        "choices": [
            {"value": "app", "description": "Change app.py"},
            {"value": "tests", "description": "Change the focused test"},
        ],
    })
    with pytest.raises(ValidationError, match="two or more choices"):
        Question.model_validate({
            "field_id": "scope", "prompt": "Which files should change?",
            "reason": "The requested edit needs a write scope.",
            "choices": [{"value": "app", "description": "Change app.py"}],
        })


def test_main_coding_review_rejects_a_single_choice_sensitive_question(coding_with_main_review):
    from mana_agent.coding.models import CODING_RESULT_TOOL

    gateway, workflow, configure, reviews, calls = coding_with_main_review
    app = gateway.root / "app.py"
    patch = "*** Begin Patch\n*** Delete File: app.py\n*** End Patch"

    def decide(proposal):
        if proposal["point"] == "mission":
            return main_review(proposal, "CONTINUE")
        assert proposal["point"] == "sensitive_action"
        return {
            **main_review(proposal, "WAIT_FOR_USER", "Need a decision before deleting the file."),
            "questions": [{
                "field_id": "delete",
                "prompt": "Delete app.py?",
                "reason": "The proposed patch removes the file.",
                "choices": [{"value": "yes", "description": "Delete the file"}],
            }],
        }

    result = configure([
        ("apply_patch", {"patch": patch}),
        (CODING_RESULT_TOOL, {"disposition": "blocked", "summary": "No authorized repair found.",
                             "blocker_kind": "repository"}),
    ], decide)
    assert result.status == "error"
    assert "Main could not make a valid sensitive_action decision (ValidationError)" in result.message
    assert "two or more choices" in result.message
    assert app.read_text() == "before\n"
    assert [review["point"] for review in reviews] == ["mission", "sensitive_action"]
    assert len(calls) == 1
    assert not workflow.lane.execution_supervisor.store.actions_for_task(reviews[-1]["coding_task_id"])


def test_sensitive_action_review_requests_one_decision_repair(coding_with_main_review, monkeypatch):
    from mana_agent.coding.models import CODING_RESULT_TOOL
    from mana_agent.llm.engine import NativeLLMEngine

    gateway, workflow, configure, reviews, calls = coding_with_main_review
    seen = []
    mission_seen = Event()

    class RepairingMain(NativeLLMEngine):
        def __init__(self):
            self.model = "main-test-model"
            self.provider = "test-provider"
            self.timeout = 5

        def decide_sync(self, messages, schema, **options):
            proposal = json.loads(messages[-1].content)
            seen.append((proposal["point"], options.get("repair_decision")))
            reviews.append(proposal)
            if proposal["point"] == "mission":
                mission_seen.set()
                return main_review(proposal, "CONTINUE")
            assert proposal["point"] == "sensitive_action"
            return main_review(proposal, "REPLAN", "Preserve the file and reconsider the change.")

    original_start = workflow.start

    def start(*args, **kwargs):
        workflow.main_model = RepairingMain
        return original_start(*args, **kwargs)

    def observe_history(name, _messages):
        if name == "apply_patch":
            assert mission_seen.wait(5)

    monkeypatch.setattr(workflow, "start", start)
    patch = "*** Begin Patch\n*** Delete File: app.py\n*** End Patch"
    result = configure([
        ("apply_patch", {"patch": patch}),
        (CODING_RESULT_TOOL, {"disposition": "blocked", "summary": "No authorized repair found.",
                             "blocker_kind": "repository"}),
    ], lambda proposal: main_review(proposal, "CONTINUE"), observe_history=observe_history)
    assert result.status == "error"
    assert ("sensitive_action", True) in seen
    assert all(repair is True for _, repair in seen)
    assert gateway.root.joinpath("app.py").read_text() == "before\n"
    assert [review["point"] for review in reviews] == ["mission", "sensitive_action"]
    assert len(calls) == 2


@pytest.mark.parametrize(("invalid", "repair", "diagnostic"), [
    ("identity", True, "Echo the exact review_id"),
    ("phase", True, "other than FINALIZE"),
    ("protected", True, "without quoting protected"),
    ("identity", False, "Echo the exact review_id"),
])
def test_native_sensitive_action_repairs_request_bound_review(
        coding_with_main_review, monkeypatch, invalid, repair, diagnostic):
    from mana_agent.coding.models import CODING_RESULT_TOOL
    from mana_agent.llm.capabilities import ModelProfile, observation
    from mana_agent.llm.engine import NativeLLMEngine

    gateway, workflow, configure, _, calls = coding_with_main_review
    app = gateway.root / "app.py"
    sensitive = []
    secret = "sk-fixture-review-credential"

    class Adapter:
        async def generate(self, request):
            proposal = json.loads(request.messages[1].content)
            if proposal["point"] == "mission":
                response = main_review(proposal, "CONTINUE")
            else:
                assert proposal["point"] == "sensitive_action"
                assert app.read_text() == "before\n"
                assert request.response_schema
                sensitive.append(proposal)
                response = main_review(proposal, "REPLAN", "Preserve app.py and reconsider the deletion.")
                if len(sensitive) == 2:
                    assert diagnostic in request.messages[-1].content
                    assert secret not in request.messages[-1].content
                if len(sensitive) == 1 or not repair:
                    if invalid == "identity":
                        response["review_id"] = "another-review"
                    elif invalid == "phase":
                        response["action"] = "FINALIZE"
                    else:
                        response["summary"] = f"The selected action mentions {secret}."
            return ModelResponse(content=json.dumps(response))

    model = NativeLLMEngine(provider="openai", model="fixture", api_key="fixture",
                            base_url="https://fixture.invalid", endpoint="responses", adapter=Adapter())
    profile = ModelProfile(provider=model.provider, model_id=model.model, facts={
        name: observation(value, source="provider", confidence=1)
        for name, value in {"input_text": True, "output_text": True, "tool_calling": True,
                            "native_structured_output": True, "context_window": 65536,
                            "max_output_tokens": 1024}.items()
    })
    monkeypatch.setattr(model, "profile", lambda *args, **kwargs: profile)
    original_start = workflow.start

    def start(*args, **kwargs):
        workflow.main_model = lambda: model
        return original_start(*args, **kwargs)

    monkeypatch.setattr(workflow, "start", start)

    def observe_history(name, messages):
        if name == CODING_RESULT_TOOL:
            receipt, = [msg for msg in messages if msg.role == "tool" and msg.tool_call_id == "coder-0"]
            feedback = json.loads(receipt.content)
            assert feedback["error_code"] == "MAIN_REVIEW" and feedback["decision"] == "REPLAN"
            assert feedback["executed"] == 0

    result = configure([
        ("apply_patch", {"patch": "*** Begin Patch\n*** Delete File: app.py\n*** End Patch"}),
        (CODING_RESULT_TOOL, {"disposition": "blocked", "summary": "Deletion was reconsidered.",
                             "blocker_kind": "repository"}),
    ], lambda proposal: main_review(proposal, "CONTINUE"), observe_history=observe_history)
    assert result.status == "error" and secret not in result.message
    assert len(sensitive) == 2 and sensitive[0]["review_id"] == sensitive[1]["review_id"]
    assert len(calls) == (2 if repair else 1)
    assert ("Deletion was reconsidered." if repair else diagnostic) in result.message
    assert app.read_text() == "before\n"
    assert not workflow.lane.execution_supervisor.store.actions_for_task(sensitive[0]["coding_task_id"])


def test_main_coding_review_escalates_settled_stall(coding_with_main_review, monkeypatch):
    from mana_agent.coding.background_review import BackgroundCodingReview
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL

    gateway, _, configure, reviews, _ = coding_with_main_review
    gateway._autonomous_controller.config = AutonomousExecutionConfig(max_no_progress_cycles=1)
    original_start = BackgroundCodingReview.start

    def start(self, point, observation):
        future = original_start(self, point, observation)
        if point == "stalled":
            future.result(timeout=5)
        return future

    monkeypatch.setattr(BackgroundCodingReview, "start", start)

    def decide(proposal):
        if proposal["point"] == "stalled":
            return main_review(proposal, "REPLAN", "The read is already available. Verify the revised behavior.")
        return main_review(proposal, "FINALIZE" if proposal["point"] == "completion" else "CONTINUE")

    seen = {"replan": False}

    def observe_history(name, messages):
        if any("Main coding review (REPLAN)" in str(getattr(message, "content", "")) for message in messages):
            seen["replan"] = True

    read = ("read_file", {"path": "app.py"})
    complete = (CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Fixed and checked."})
    result = configure([
        read, read, ("write_file", {"path": "app.py", "content": "fixed\n"}),
        (ISOLATED_CHECK_TOOL, {"argv": ["python", "app.py"]}),
        complete, complete,
    ], decide, observe_history=observe_history)
    assert result.status == "success", result.message
    assert seen["replan"]
    assert [review["point"] for review in reviews] == ["mission", "stalled", "completion"]


def test_main_coding_review_refreshes_after_source_arrival(coding_with_main_review, monkeypatch):
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
    gateway, _, configure, reviews, _ = coding_with_main_review
    gateway._autonomous_controller.config = AutonomousExecutionConfig(max_no_progress_cycles=1)
    from mana_agent.coding.background_review import BackgroundCodingReview
    early, ready = Event(), Event()
    original_start = BackgroundCodingReview.start

    def start(self, point, observation):
        future = original_start(self, point, observation)
        if point == "stalled":
            future.result(timeout=5)  # deterministic delivery ordering in this fixture only
        return future

    monkeypatch.setattr(BackgroundCodingReview, "start", start)
    guidance = []

    def review(proposal):
        if proposal["point"] != "stalled":
            return main_review(proposal, "FINALIZE" if proposal["point"] == "completion" else "CONTINUE")
        result = main_review(proposal, "REPLAN", "Correct the app.py handler.")
        if "app.py:" in proposal["observations"]["implementation_readiness"]:
            ready.set()
        else:
            result.update(directive="CHECK_ONE_FACT", objective="Locate the handler in app.py",
                          missing_fact="Where is the failing handler defined in app.py?")
            early.set()
        return result

    def observe(name, messages):
        if name == "read_file":
            assert early.wait(3)
        elif name == "write_file":
            assert ready.wait(3)
        guidance.extend(str(m.content) for m in messages if "START_EDIT [app.py]" in str(m.content))

    scan = ("list_files", {"path": "."})
    finish = (CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Fixed and checked."})
    result = configure([scan, scan, ("read_file", {"path": "app.py"}),
                        ("write_file", {"path": "app.py", "content": "fixed\\n"}),
                        (ISOLATED_CHECK_TOOL, {"argv": ["python", "app.py"]}), finish, finish],
                       review, observe_history=observe, mode="debug")
    assert result.status == "success", result.message
    assert sum(item["point"] == "stalled" for item in reviews) >= 2
    assert guidance


def test_main_coding_review_rejects_stall_fields_on_mission(coding_with_main_review):
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL

    gateway, workflow, configure, reviews, _ = coding_with_main_review
    mission_seen = Event()

    def decide(proposal):
        if proposal["point"] == "completion":
            return main_review(proposal, "FINALIZE")
        decision = main_review(proposal, "CONTINUE")
        if proposal["point"] == "mission":
            decision.update(directive="START_EDIT", target="app.py",
                            objective="Apply the requested handler change.",
                            reason="The current handler does not match the goal.")
            mission_seen.set()
        return decision

    def observe_history(name, messages):
        assert mission_seen.wait(2)
        assert reviews and reviews[0]["point"] == "mission"

    result = configure([
        ("write_file", {"path": "app.py", "content": "fixed\n"}),
        (ISOLATED_CHECK_TOOL, {"argv": ["python", "app.py"]}),
        (CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Fixed and checked."}),
    ], decide, observe_history=observe_history)
    assert result.status == "success", result.message
    state = workflow.board.get_task(result.data["task_id"]).mode_workflow
    assert [item["point"] for item in state["main_supervision"]["decisions"]] == ["completion"]
    assert reviews and reviews[0]["point"] == "mission"


def test_late_broadcast_review_preserves_accepted_tool_turn(coding_with_main_review, monkeypatch):
    from mana_agent.coding.background_review import BackgroundCodingReview
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
    from mana_agent.llm.engine import _conversation_fingerprint
    from mana_agent.llm.engine import NativeLLMEngine
    from mana_agent.llm.capabilities import ModelProfile, observation
    from mana_agent.llm.messages import validate_conversation
    from mana_agent.llm.types import ContinuationState

    gateway, workflow, _, _, _ = coding_with_main_review
    release, settled = Event(), Event()
    start = BackgroundCodingReview.start
    calls = []

    def capture(self, point, observation):
        future = start(self, point, observation)
        if point == "mission":
            future.add_done_callback(lambda _: settled.set())
        return future

    monkeypatch.setattr(BackgroundCodingReview, "start", capture)

    def decide(proposal):
        if proposal["point"] == "mission":
            assert release.wait(5)
            return main_review(proposal, "CONTINUE", "Check the retained handler.")
        return main_review(proposal, "FINALIZE")

    class Coder:
        async def generate(self, request):
            messages, continuation = request.messages, request.continuation
            validate_conversation(messages)
            index = len(calls)
            if continuation:
                assert _conversation_fingerprint(messages[:continuation.message_count]) == continuation.message_fingerprint
            if index == 0:
                release.set()
                assert settled.wait(5)
                name, args = "read_file", {"path": "app.py"}
            elif index == 1:
                review, = [i for i, m in enumerate(messages) if "Check the retained handler." in m.content]
                assert review > next(i for i, m in enumerate(messages) if m.tool_call_id == "call-0")
                name, args = "write_file", {"path": "app.py", "content": "fixed\n"}
            elif index == 2:
                name, args = ISOLATED_CHECK_TOOL, {"argv": ["python", "app.py"]}
            else:
                name, args = CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Verified the repair."}
            calls.append(name)
            response = ModelResponse(tool_calls=[{"id": f"call-{index}", "name": name, "args": args}])
            response.continuation = ContinuationState(
                provider="openai", endpoint="responses", model="fixture", message_count=len(messages) + 1,
                message_fingerprint=_conversation_fingerprint([*messages, response.message]),
            )
            return response

    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine

    workflow.main_model = lambda: SimpleNamespace(
        provider="fixture", model="main", decide_sync=lambda messages, schema: decide(json.loads(messages[-1].content)),
    )
    client = NativeLLMEngine(provider="openai", model="fixture", api_key="fixture",
                             base_url="https://fixture.invalid", endpoint="responses", adapter=Coder())
    model_profile = ModelProfile(provider="openai", model_id="fixture", facts={
        key: observation(value, source="provider", confidence=1) for key, value in {
            "tool_calling": True, "input_text": True, "output_text": True,
            "context_window": 65536, "max_output_tokens": 1024,
        }.items()
    })
    monkeypatch.setattr(client, "profile", lambda *args, **kwargs: model_profile)
    gateway._coding_agent = UnifiedCodingAgentFacade(
        repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=client, model=client.model, provider=client.provider,
                                            programmatic_tool_calling_enabled=False),
    )
    result = workflow.start("session", "Fix app.py and verify the requested behavior", mode="auto", repair=True,
                            workflow=workflow_choice())
    assert result.status == "success", result.message
    assert calls == ["read_file", "write_file", ISOLATED_CHECK_TOOL, CODING_RESULT_TOOL]


def test_main_coding_review_resumes_from_settled_receipts(coding_with_main_review):
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL

    gateway, workflow, configure, reviews, calls = coding_with_main_review
    completion = (CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Updated and checked."})

    def decide(proposal):
        if proposal["point"] == "mission":
            return main_review(proposal, "CONTINUE")
        if len(reviews) == 2:
            return {**main_review(proposal, "FINALIZE"), "review_id": "stale-decision"}
        return main_review(proposal, "FINALIZE")

    first = configure([
        ("write_file", {"path": "app.py", "content": "fixed\n"}),
        (ISOLATED_CHECK_TOOL, {"argv": ["python", "app.py"]}),
        completion, completion,
    ], decide)
    assert first.status == "error" and "Main could not make a valid completion decision" in first.message
    assert (gateway.root / "app.py").read_text() == "fixed\n"
    last = workflow.retry(first.data["task_id"])
    assert last.status == "success", last.message
    assert [call["name"] for call in calls] == ["write_file", ISOLATED_CHECK_TOOL,
                                               CODING_RESULT_TOOL, CODING_RESULT_TOOL]
    assert reviews[-1]["review_id"] != reviews[-2]["review_id"]
    assert reviews[-1]["checks"] == reviews[-2]["checks"]


@pytest.mark.parametrize("adaptive", [False, True])
@pytest.mark.parametrize("mode", ["auto", "debug"])
def test_main_coding_review_runs_in_background_and_broadcast(coding_with_main_review, monkeypatch, adaptive, mode):
    monkeypatch.setattr("mana_agent.config.agent_broadcast.get_setting",
                        lambda name, default=None: adaptive if name == "MANA_ADAPTIVE_MULTI_AGENT_ENABLED" else default)
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
    from mana_agent.multi_agent.communication.broadcast import BroadcastScope, hub_for

    gateway, workflow, configure, reviews, calls = coding_with_main_review
    mission_started = Event()
    release_mission = Event()

    def decide(proposal):
        if proposal["point"] == "mission":
            mission_started.set()
            assert release_mission.wait(5), "The authorized edit did not settle during Main mission review"
            return main_review(proposal, "CONTINUE")
        return main_review(proposal, "FINALIZE" if proposal["point"] == "completion" else "CONTINUE")

    def observe_history(name, messages):
        if name == "write_file":
            assert mission_started.wait(5)
        if name == ISOLATED_CHECK_TOOL:
            assert (gateway.root / "app.py").read_text() == "fixed\n"
            assert mission_started.is_set() and not release_mission.is_set()
            release_mission.set()

    result = configure([
        ("write_file", {"path": "app.py", "content": "fixed\n"}),
        (ISOLATED_CHECK_TOOL, {"argv": ["python", "app.py"]}),
        (CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Fixed and checked."}),
    ], decide, observe_history=observe_history, mode=mode)
    assert result.status == "success", result.message
    assert calls and reviews[0]["point"] == "mission"
    parent = workflow.board.get_task(result.data["task_id"])
    hub = hub_for(gateway.root)
    events = hub.snapshot(BroadcastScope(hub.workspace_id, parent.root_task_id or parent.task_id))["events"]
    review_events = [event for event in events if event.get("topic") == "review"]
    assert {event["event_type"] for event in review_events} >= {"review.requested", "review.decided"}
    assert any(event.get("payload", {}).get("point") == "mission" for event in review_events)


@pytest.mark.parametrize("mode", ["auto", "debug"])
@pytest.mark.parametrize("response", ["replan", "invalid"])
def test_main_sensitive_review_only_fences_its_node(coding_with_main_review, monkeypatch, mode, response):
    from mana_agent.coding.models import CODING_RESULT_TOOL
    from mana_agent.coding.programmatic import ToolExecutionDispatcher

    gateway, workflow, configure, reviews, _ = coding_with_main_review
    target = gateway.root / "app.py"
    (gateway.root / "check_callers.py").write_text("INDEPENDENT_RESULT = 17\n")
    review_started, read_settled = Event(), Event()
    dispatch = ToolExecutionDispatcher.dispatch_selected

    def observe_dispatch(self, node, **options):
        if node.tool_name == "read_file":
            assert review_started.wait(5)
        result = dispatch(self, node, **options)
        if node.tool_name == "read_file":
            assert result["ok"] is True
            read_settled.set()
        return result

    monkeypatch.setattr(ToolExecutionDispatcher, "dispatch_selected", observe_dispatch)

    def decide(proposal):
        if proposal["point"] == "mission":
            return main_review(proposal, "CONTINUE")
        review_started.set()
        assert read_settled.wait(5), "The independent read did not settle during the sensitive review"
        assert target.read_text() == "before\n"
        if response == "invalid":
            return {**main_review(proposal, "CONTINUE"), "review_id": "unrelated-review"}
        return main_review(proposal, "REPLAN", "Preserve the application file.")

    def observe_history(name, messages):
        if name == CODING_RESULT_TOOL:
            results = [message for message in messages if message.role == "tool"]
            assert [message.tool_call_id for message in results] == ["coder-0", "coder-1"]
            rejected = json.loads(results[0].content)
            assert rejected["error_code"] == ("MAIN_REVIEW_UNAVAILABLE" if response == "invalid" else "MAIN_REVIEW")
            assert rejected["executed"] == 0
            assert "INDEPENDENT_RESULT = 17" in results[1].content

    result = configure([
        [("apply_patch", {"patch": "*** Begin Patch\n*** Delete File: app.py\n*** End Patch"}),
         ("read_file", {"path": "check_callers.py"})],
        (CODING_RESULT_TOOL, {"disposition": "blocked", "summary": "Deletion was reconsidered.",
                             "blocker_kind": "repository"}),
    ], decide, observe_history=observe_history, mode=mode)
    assert result.status == "error" and "Deletion was reconsidered." in result.message
    assert read_settled.is_set() and target.read_text() == "before\n"
    assert not workflow.lane.execution_supervisor.store.actions_for_task(reviews[-1]["coding_task_id"])


@pytest.mark.parametrize("mode", ["auto", "debug"])
@pytest.mark.parametrize("hosted", [False, True], ids=["direct", "hosted"])
def test_model_can_choose_investigation_first_and_search_after_edit(mode_gateway, monkeypatch, mode, hosted):
    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL

    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions()
    monkeypatch.setenv("MANA_TOOL_UTILITY_MODE", "disabled")
    (gateway.root / "dependency.py").write_text("SENTINEL = False\n")
    selections = [
        ("investigate_repository", {"objective": "Read the exact line to update", "paths": ["app.py"],
                                    "requests": [{"tool": "read_file", "path": "app.py"}]}),
        ("write_file", {"path": "app.py", "content": "from dependency import SENTINEL\n"}),
        ("repo_search", {"paths": ["dependency.py"], "query": "SENTINEL ="}),
        ("read_file", {"path": "dependency.py"}),
        ("write_file", {"path": "dependency.py", "content": "SENTINEL = True\n"}),
        (ISOLATED_CHECK_TOOL, {"argv": ["python", "app.py"]}),
        (CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Updated both files and checked the result."}),
    ]
    provider_calls = []

    class Model:
        def profile(self):
            return SimpleNamespace(supports=lambda name: hosted and name == "programmatic_tool_calling")

        def with_tools(self, tools):
            self.offered = {entry.get("function", entry).get("name"): entry for entry in tools}
            return self

        async def generate(self, messages, *, continuation):
            index = len(provider_calls)
            name, args = selections[index]
            assert name in self.offered
            assert "investigate_repository" in self.offered
            assert not {"integrate_repository_evidence", "repository_evidence_query",
                        "repository_evidence_get"} & self.offered.keys()
            assert "read_file" in self.offered and "repo_search" in self.offered
            if hosted and name == "investigate_repository":
                assert self.offered[name]["allowed_callers"] == ["direct"]
            if hosted and index == 3:
                assert messages[-1].caller["caller_id"] == "test-program"
            caller = ({"type": "program", "caller_id": "test-program"}
                      if hosted and name in {"read_file", "repo_search"} else None)
            provider_calls.append(name)
            return ModelResponse(tool_calls=[{"id": f"dependency-{index}", "name": name, "args": args,
                                              "caller": caller}])

    async def verify(root, command, *, task_id):
        assert (root / "app.py").read_text() == "from dependency import SENTINEL\n"
        assert (root / "dependency.py").read_text() == "SENTINEL = True\n"
        return {"passed": True, "exit_code": 0, "output": "checked"}

    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_checkout_verification", verify)
    gateway._coding_agent = UnifiedCodingAgentFacade(
        repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Model(), programmatic_tool_calling_enabled=hosted),
    )
    outcome = workflow.start("session", "Update app.py and its SENTINEL dependency", mode=mode, repair=True,
                             workflow=workflow_choice(mode=mode))
    assert outcome.status == "success", outcome.message
    assert provider_calls == [name for name, _ in selections]
    assert set(outcome.data["changed_files"]) == {"app.py", "dependency.py"}


@pytest.mark.parametrize("utility_mode", ["disabled", "shadow", "advisory"])
def test_native_provider_receives_nested_source_readiness(mode_gateway, monkeypatch, utility_mode):
    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
    from mana_agent.llm.capabilities import ModelProfile, observation
    from mana_agent.llm.engine import NativeLLMEngine
    from mana_agent.llm.messages import ToolCall

    gateway, workflow = mode_gateway
    monkeypatch.setenv("MANA_TOOL_UTILITY_MODE", utility_mode)
    requests = []
    selections = [
        ("investigate_repository", {"objective": "Locate the current line", "paths": ["app.py"],
                                    "requests": [{"tool": "read_file", "path": "app.py"}]}),
        ("write_file", {"path": "app.py", "content": "fixed\n"}),
        (ISOLATED_CHECK_TOOL, {"argv": ["python", "app.py"]}),
        (CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Current app.py was verified."}),
    ]

    class Adapter:
        async def generate(self, request):
            index = len(requests)
            requests.append(request)
            if index == 1:
                observation = next(json.loads(m.content) for m in request.messages if m.tool_call_id == "ready-0")
                assert observation["observations"][0]["result"]["content"] == "before\n"
                assert "app.py: lines 1–1 at the current revision" in observation["implementation_readiness"]
            name, arguments = selections[index]
            return ModelResponse(tool_calls=[ToolCall(id=f"ready-{index}", name=name, args=arguments)])

    profile = ModelProfile(provider="openai", model_id="test-model", facts={
        name: observation(value, source="provider", confidence=1) for name, value in {
            "tool_calling": True, "input_text": True, "output_text": True,
            "context_window": 65536, "max_output_tokens": 1024,
        }.items()
    })
    model = NativeLLMEngine(provider="openai", model="test-model", api_key="fixture",
                            base_url="https://example.invalid", endpoint="responses", adapter=Adapter())
    monkeypatch.setattr(model, "profile", lambda *_args, **_kwargs: profile)

    async def verify(root, _command, *, task_id):
        assert (root / "app.py").read_text() == "fixed\n"
        return {"passed": True, "exit_code": 0, "output": "checked"}

    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_checkout_verification", verify)
    gateway._coding_agent = UnifiedCodingAgentFacade(
        repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(provider=model.provider, model=model.model, llm_client=model,
                                            programmatic_tool_calling_enabled=False),
    )
    result = workflow.start("session", "Fix app.py and check the changed behavior", mode="auto", repair=True,
                            workflow=workflow_choice())
    assert result.status == "success", result.message
    assert len(requests) == 4


def test_adaptive_coding_recovers_from_missing_source_and_a_rejected_patch(mode_gateway, monkeypatch):
    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL

    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions()
    app = gateway.root / "app.py"
    app.write_bytes(b"setting = 1\n")
    patch = "*** Begin Patch\n*** Update File: app.py\n@@\n-{}\n+setting = 2\n*** End Patch"
    actions = [
        ("read_file", {"path": "missing.py"}),
        ("repo_batch_search", {"patterns": [{"query": "setting", "paths": ["app.py"]}]}),
        ("apply_patch", {"patch": patch.format("completely different missing anchor")}),
        ("read_file", {"path": "app.py"}),
        ("apply_patch", {"patch": patch.format("setting = 1")}),
        (ISOLATED_CHECK_TOOL, {"argv": ["python", "app.py"]}),
        (CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Applied and checked the current setting."}),
    ]

    class Model:
        turn = 0

        def with_tools(self, tools):
            self.offered = {item["function"]["name"] for item in tools}
            return self

        async def generate(self, messages, *, continuation):
            if self.turn:
                receipts = {m.tool_call_id: json.loads(m.content) for m in messages if m.role == "tool"}
                if self.turn == 1:
                    assert receipts["0"]["recovery"]["category"] == "file_not_found"
                elif self.turn == 2:
                    assert receipts["1"]["results"][0]["matches"][0]["file"] == "app.py"
                elif self.turn == 3:
                    assert receipts["2"]["recovery"]["category"] == "patch_context_mismatch"
                elif self.turn == 4:
                    assert receipts["3"]["content"] == "setting = 1\n"
                elif self.turn == 6:
                    assert receipts["5"]["passed"]
            name, args = actions[self.turn]
            assert name in self.offered
            result = ModelResponse(tool_calls=[{"id": str(self.turn), "name": name, "args": args}])
            self.turn += 1
            return result

    async def verify(root, command, *, task_id):
        assert app.read_text() == "setting = 2\n"
        return {"passed": True, "exit_code": 0, "output": "checked"}

    model = Model()
    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_checkout_verification", verify)
    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=model, programmatic_tool_calling_enabled=False))
    result = workflow.start("session", "Update setting in app.py", mode="debug", repair=True,
                            workflow=workflow_choice(mode="debug"))
    assert result.status == "success", result.message
    assert model.turn == len(actions)
    assert result.data["changed_files"] == ["app.py"]


@pytest.mark.parametrize("scope_change", [False, True])
def test_adaptive_coding_fences_stale_selection_after_live_steering(mode_gateway, monkeypatch, scope_change):
    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
    from mana_agent.execution.steering import SteeringCoordinator, SteeringKind, SteeringSubmission
    from mana_agent.services.activity_context import current_activity_context

    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions()
    supervisor = workflow.lane.execution_supervisor
    app = gateway.root / "app.py"

    class Model:
        turns = 0

        async def generate(self, messages, *, continuation):
            self.turns += 1
            if self.turns == 1:
                parent = supervisor.get_task(current_activity_context().parent_task_id)
                SteeringCoordinator(supervisor).submit(SteeringSubmission(
                    execution_id=parent.task_id, session_id=parent.session_id, attempt_id=parent.attempt_id,
                    generation=parent.attempt_generation, request_id="updated-guidance",
                    kind=SteeringKind.SCOPE_CHANGE if scope_change else SteeringKind.GUIDANCE,
                    text="Use the corrected value in app.py", requires_approval=scope_change,
                ), authenticated_session_id=parent.session_id)
                return ModelResponse(tool_calls=[
                    {"id": "stale", "name": "write_file", "args": {"path": "app.py", "content": "stale\n"}},
                ])
            if self.turns == 2:
                assert app.read_text() == "before\n"
                assert "Use the corrected value" in messages[-1].content
                return ModelResponse(tool_calls=[
                    {"id": "corrected", "name": "write_file", "args": {"path": "app.py", "content": "corrected\n"}},
                    {"id": "check", "name": ISOLATED_CHECK_TOOL, "args": {"argv": ["python", "check.py"]}},
                ])
            return ModelResponse(tool_calls=[{"id": "done", "name": CODING_RESULT_TOOL,
                "args": {"disposition": "complete", "summary": "Applied the live guidance and verified it."}}])

    async def verify(root, command, *, task_id):
        assert app.read_text() == "corrected\n"
        return {"passed": True, "exit_code": 0, "output": "verified"}

    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_checkout_verification", verify)
    model = Model()
    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=model, programmatic_tool_calling_enabled=False))
    result = workflow.start("session", "Fix the handler", mode="auto", repair=True, workflow=workflow_choice())
    durable = supervisor.get_task(result.data["task_id"])
    steering, = durable.steering_inputs
    if scope_change:
        assert result.status == "error" and "Review the task scope" in result.message
        assert steering["status"] == "pending" and app.read_text() == "before\n"
        assert model.turns == 1
    else:
        assert result.status == "success", result.message
        assert steering["status"] == "applied" and app.read_text() == "corrected\n"
        assert model.turns == 3


@pytest.mark.parametrize(("mode", "first_check"), [
    pytest.param("auto", "failure", id="auto"),
    pytest.param("debug", "failure", id="debug"),
    pytest.param("debug", "setup_failure", id="debug-setup-fails"),
    pytest.param("debug", "missing_exit", id="debug-check-missing-exit"),
    pytest.param("debug", "mutates_source", id="debug-check-mutates-source"),
])
def test_adaptive_coding_edits_and_repairs_on_one_assignment(mode_gateway, monkeypatch, mode, first_check):
    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
    from mana_agent.repository_evidence.models import EvidenceRef

    gateway, workflow = mode_gateway
    filename = "src/handler.py" if mode == "auto" else "app.py"
    if mode == "auto":
        (gateway.root / "src").mkdir()
        (gateway.root / "app.py").rename(gateway.root / filename)
    (gateway.root / "other.py").write_text("other = 0\n")
    gateway._entry_router.llm = Decisions()  # No ModeDecision draft or investigator.
    verify_calls = []
    check_changes_source = first_check == "mutates_source"
    check_has_setup = first_check in {"setup_failure", "missing_exit"}
    failed_exit_code = None if check_has_setup else 1

    async def check(root, command, *, task_id):
        verify_calls.append((task_id, command.argv))
        passed = (root / filename).read_text() == "fixed\n"
        if not passed and check_changes_source:
            (root / "other.py").write_text("other = 2\n")
        outcome = {"passed": passed, "exit_code": 0 if passed else failed_exit_code,
                   "output": "passed" if passed else f"{filename}:1: typecheck found 'first attempt'"}
        if check_has_setup:
            outcome["setup_receipts"] = [{"exit_code": 1 if not passed and first_check == "setup_failure" else 0}]
        return outcome

    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_checkout_verification", check)
    verify = (ISOLATED_CHECK_TOOL, {"argv": ["python", "typecheck.py"],
                                  **({"setup_argv": [["python", "setup.py"]]} if check_has_setup else {})})
    selections = []
    if mode == "auto":
        selections.append(("repo_search", {"query": "before", "paths": ["src"]}))
    selections.extend([
        ("read_file", {"path": filename}),
        ("write_file", {"path": filename, "content": "first attempt\n"}),
        verify,
        ("repo_search", {"query": "first attempt", "paths": [filename], "glob": "**/*.{py,"}),
        ("repo_search", {"query": "first attempt", "paths": [filename]}),
        ("apply_patch", {"patch": f"*** Begin Patch\n*** Update File: {filename}\n@@\n-first attempt\n+fixed\n*** End Patch"}),
    ])
    if mode == "auto":
        selections.append(("write_file", {"path": "other.py", "content": "other = 1\n"}))
    selections.extend([verify, (CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Fixed and checked."})])

    class Model:
        index = 0

        def with_tools(self, tools):
            self.tools = {tool["function"]["name"] for tool in tools}
            assert {"git_add", "git_commit", "git_push"} <= self.tools
            return self

        async def generate(self, messages, *, continuation):
            if self.index:
                observation = json.loads(next(message.content for message in reversed(messages) if message.role == "tool"))
                previous, previous_arguments = selections[self.index - 1]
                if previous == "repo_search":
                    assert not observation.get("repository_evidence_refs")
                    if "glob" in previous_arguments:
                        assert observation["search_status"] == "invalid_pattern"
                    else:
                        assert any(match["file"] == filename for match in observation["matches"])
                if previous == ISOLATED_CHECK_TOOL:
                    is_first_check = self.index == selections.index(verify) + 1
                    assert observation.get("exit_code") == (failed_exit_code if is_first_check else 0), observation
                    if is_first_check:
                        assert "typecheck" in observation["output"]
                if previous == "repo_search" and "glob" not in previous_arguments and self.index > selections.index(verify):
                    assert observation["matches"] == [{"file": filename, "line": 1, "text": "first attempt"}]
            name, args = selections[self.index]
            self.index += 1
            assert name in self.tools
            return SimpleNamespace(tool_calls=[{"id": f"call-{self.index}", "name": name, "args": args}])

    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Model(), programmatic_tool_calling_enabled=False))
    request = "Integrate the replacement handler for the old behavior" if mode == "auto" else "Fix app.py"
    result = workflow.start("session", request, mode=mode, repair=True, workflow=workflow_choice(mode=mode))

    blocked = first_check in {"missing_exit", "mutates_source"}
    assert result.status == ("error" if blocked else "success"), result.message
    assert (gateway.root / filename).read_text() == "fixed\n"
    expected_files = [filename, "other.py"] if mode == "auto" or check_changes_source else [filename]
    assert sorted(result.data["changed_files"]) == sorted(expected_files)
    parent = workflow.board.get_task(result.data["task_id"])
    children = workflow.board.list_tasks(parent_task_id=parent.task_id)
    assert len(children) == 1
    expected_exits = [failed_exit_code] if check_changes_source else [failed_exit_code, 0]
    assert [task_id for task_id, _ in verify_calls] == [children[0].task_id] * len(expected_exits)
    assert not parent.mode_workflow.get("plan")
    assert not gateway._entry_router.llm.inputs
    checks = result.data["verification"]
    assert [check["exit_code"] for check in checks] == expected_exits
    assert len({check["attempt_id"] for check in checks}) == 1
    from mana_agent.coding.file_evidence import store_for
    evidence = store_for(gateway.root).read(filename)
    assert evidence is not None and evidence["status"] == "current"
    assert evidence["last_modified_by"] == "agent"
    actions = workflow.lane.execution_supervisor.store.actions_for_task(children[0].task_id)
    failed_check, = [action for action in actions if action.tool_name == ISOLATED_CHECK_TOOL
                     and action.verification_state["status"] == "failed"]
    if check_changes_source:
        assert failed_check.request_state == ActionRequestState.OUTCOME_UNKNOWN
        assert "reconcile its durable receipt before retry" in result.message
    elif first_check == "missing_exit":
        assert failed_check.request_state == ActionRequestState.FAILED
        assert "supervisor_completion_gate" in result.message
    else:
        assert failed_check.request_state == ActionRequestState.RECONCILED
        assert failed_check.verification_state["exit_code"] == 1


def test_adaptive_coding_reconciles_legacy_mutation_paths(mode_gateway, monkeypatch):
    from mana_agent.repository_evidence.tool_queue import ToolQueueStore

    gateway, workflow = mode_gateway
    receipts = [
        {"mutations": [{"status": "applied", "path": os.path.join("pkg", "handler.py"),
                        "old_path": os.path.join("src", "original.py"),
                        "before_sha256": "original", "after_sha256": "original"}]},
        {"mutations": [{"status": "applied", "path": "pkg/handler.py",
                        "before_sha256": "original", "after_sha256": "updated"}]},
    ]
    monkeypatch.setattr(ToolQueueStore, "operation_receipts", lambda _store, _task_id: receipts)

    assert workflow._adaptive_mutations("child", root=gateway.root) == {
        "pkg/handler.py": "updated", "src/original.py": "missing",
    }


def test_adaptive_coding_identifies_timed_out_receipt_before_resuming(mode_gateway, monkeypatch):
    from mana_agent.repository_evidence.tool_queue import ToolQueueStore

    gateway, workflow = mode_gateway
    child = SimpleNamespace(task_id="coding-child")
    saved = SimpleNamespace(attempt_generation=1)
    receipt = {
        "tool_name": "run_command", "operation_id": "command-call", "status": "timed_out",
        "mutations": [{"path": "app.py", "status": "unknown"}],
    }
    monkeypatch.setattr(ToolQueueStore, "operation_receipts", lambda _store, _task_id: [receipt])
    with pytest.raises(PermissionError, match="Checkout observation was incomplete after coding operation command-call"):
        workflow._adaptive_mutations(child.task_id, root=gateway.root)

    action = SimpleNamespace(action_id="action-timeout", tool_name="run_command",
                             request_state=ActionRequestState.OUTCOME_UNKNOWN,
                             verification_state={"operation_attempt_id": "command-call", "status": "timed_out",
                                                 "checkout_observation_complete": True})
    monkeypatch.setattr(workflow.lane.execution_supervisor.store, "actions_for_task", lambda _task_id: [action])
    match = "run_command action action-timeout is outcome_unknown after a tool timeout"
    with pytest.raises(PermissionError, match=match):
        workflow._start_adaptive_child(None, child, saved, {}, gateway.root, True)

    action.request_state = ActionRequestState.RECONCILED
    with pytest.raises(PermissionError, match="checkpoint has no saved result for run_command action action-timeout"):
        workflow._start_adaptive_child(None, child, saved, {}, gateway.root, True)


def test_adaptive_coding_filters_ignored_command_artifacts(mode_gateway, monkeypatch):
    from mana_agent.repository_evidence.tool_queue import ToolQueueStore

    gateway, workflow = mode_gateway
    root = gateway.root
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    (root / "tracked.cache").write_text("tracked\n")
    subprocess.run(["git", "add", "-f", "tracked.cache"], cwd=root, check=True)
    (root / ".gitignore").write_text("node_modules/\n*.cache\n")

    def mutation(path, status="applied"):
        return {"status": status, "path": path, "before_sha256": "", "after_sha256": "recorded"}

    lockfile = "frontend/node_modules/.package-lock.json"
    command_paths = (lockfile, "frontend/package-lock.json", "tracked.cache", "explicit.cache")
    receipts = [
        {"tool_name": "shell", "mutations": [mutation(path) for path in command_paths]},
        {"tool_name": "write_file", "mutations": [mutation("explicit.cache")]},
    ]
    monkeypatch.setattr(ToolQueueStore, "operation_receipts", lambda _store, _task_id: receipts)

    assert workflow._adaptive_mutations("child", root=root) == {
        "frontend/package-lock.json": "recorded", "tracked.cache": "recorded", "explicit.cache": "recorded",
    }
    receipts.append({"tool_name": "shell", "mutations": [mutation(lockfile, "unknown")]})
    with pytest.raises(PermissionError, match="uncertain mutation"):
        workflow._adaptive_mutations("child", root=root)


@pytest.mark.parametrize("external_edit", [b"external edit\n", b"external edit\r\n"], ids=["lf", "crlf"])
def test_adaptive_coding_reconciles_workspace_drift_before_dispatch(mode_gateway, monkeypatch, external_edit):
    from hashlib import sha256

    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
    from mana_agent.repository_evidence.tool_queue import ToolQueueStore

    gateway, workflow = mode_gateway
    path = gateway.root / "app.py"
    verify = (ISOLATED_CHECK_TOOL, {"argv": ["python", "app.py"]})
    read = ("read_file", {"path": "app.py"})
    complete = (CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Verified the current workspace."})
    selections = [
        ("write_file", {"path": "app.py", "content": "tool edit\n"}),
        read,
        verify,
        ("write_file", {"path": "app.py", "content": "stale selection\n"}),
        read,
        complete,
        verify,
        complete,
    ]
    check_inputs = []

    class Model:
        index = 0

        def with_tools(self, tools):
            self.offered = {tool["function"]["name"] for tool in tools}
            return self

        async def generate(self, messages, *, continuation):
            index = self.index
            self.index += 1
            if index == 3:
                path.write_bytes(external_edit)
            if index == 4:
                assert any("Repository files changed" in message.content for message in messages)
                assert any('"stale": true' in message.content for message in messages)
                assert continuation is None
                assert not any(call.id == "drift-3" for message in messages for call in message.tool_calls)
            if index == 5:
                latest_read = next(message for message in reversed(messages) if message.role == "tool")
                assert json.loads(latest_read.content)["content"].encode() == external_edit
            if index == 6:
                rejection = next(message for message in reversed(messages) if message.role == "tool")
                assert json.loads(rejection.content)["error_code"] == "CODING_RESULT_REJECTED"
            tool, args = selections[index]
            assert tool in self.offered
            return SimpleNamespace(tool_calls=[{"id": f"drift-{index}", "name": tool, "args": args}])

    async def check(root, command, *, task_id):
        check_inputs.append((task_id, path.read_text()))
        return {"passed": True, "exit_code": 0, "output": "passed"}

    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_checkout_verification", check)
    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Model(), programmatic_tool_calling_enabled=False))
    result = workflow.start("session", "Fix app.py", mode="debug", repair=True, workflow=workflow_choice(mode="debug"))

    assert result.status == "success", result.message
    child, = workflow.board.list_tasks(parent_task_id=result.data["task_id"])
    assert check_inputs == [(child.task_id, "tool edit\n"), (child.task_id, "external edit\n")]
    assert len({receipt["attempt_id"] for receipt in result.data["verification"]}) == 1
    assert result.data["verification"][-1]["source_versions"] == {"app.py": sha256(external_edit).hexdigest()}
    assert result.data["changed_files"] == []
    assert path.read_bytes() == external_edit
    receipts = ToolQueueStore(workflow.board.store.db).operation_receipts(child.task_id)
    assert [row["tool_name"] for row in receipts].count("write_file") == 1


@pytest.mark.parametrize("rejected_kind", [
    "unoffered_tool", "unscoped_search", "shell_schema", "search_context",
    "batch_search_context", "malformed_chat_json",
])
def test_adaptive_coding_keeps_valid_actions_after_evidence_rejection(mode_gateway, monkeypatch, rejected_kind):
    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
    from mana_agent.llm.errors import InvalidResponseError
    from mana_agent.llm.providers.openai import OpenAIProvider
    from mana_agent.llm.types import InferenceRequest

    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions()
    (gateway.root / "caller.py").write_bytes(b"from app import handler\n")
    patch = "*** Begin Patch\n*** Update File: app.py\n@@\n-before\n+after\n*** End Patch"

    def call(identity, name, args):
        return {"id": identity, "name": name, "args": args}

    if rejected_kind == "unscoped_search":
        rejected = [call("rejected-search", "repo_search", {"query": "caller"})]
        expected_error = "SCOPED_EVIDENCE_REQUIRED"
    else:
        rejected = []
        expected_error = "TOOL_NOT_OFFERED"

    selections = [
        [call("initial-read", "read_file", {"path": "app.py"})],
        rejected,
        [call("focused-read", "read_file", {"path": "caller.py"})],
        [call("patch", "apply_patch", {"patch": patch})],
        [call("check", ISOLATED_CHECK_TOOL, {"argv": ["python", "check.py"]})],
        [call("done", CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Applied and verified the fix."})],
    ]
    checks = []

    async def check(root, command, *, task_id):
        assert (root / "app.py").read_text() == "after\n"
        checks.append(task_id)
        return {"passed": True, "exit_code": 0, "output": "pass"}

    class Model:
        turn = 0

        def with_tools(self, tools):
            self.offered = {tool["function"]["name"] for tool in tools}
            return self

        async def generate(self, messages, *, continuation):
            if self.turn == 1:
                assert {"read_file", "repo_search", "apply_patch", ISOLATED_CHECK_TOOL} <= self.offered
                if rejected_kind == "unoffered_tool":
                    self.turn += 1
                    raise InvalidResponseError("Unregistered tool", reason_code="tool_not_offered")
                if rejected_kind == "shell_schema":
                    self.turn += 1
                    raise InvalidResponseError("Invalid shell arguments", public_detail="Shell arguments failed validation.",
                                               reason_code="tool_arguments_invalid")
                if rejected_kind in {"search_context", "batch_search_context"}:
                    self.turn += 1
                    error = InvalidResponseError("Invalid search context", reason_code="tool_arguments_invalid")
                    error.tool_name = "repo_batch_search" if rejected_kind == "batch_search_context" else "repo_search"
                    raise error
                if rejected_kind == "malformed_chat_json":
                    self.turn += 1
                    adapter = OpenAIProvider(provider="openrouter", api_key="test", base_url="https://example.org",
                                             endpoint="chat_completions")
                    calls = [
                        {"id": "rejected-write", "function": {
                            "name": "write_file", "arguments": '{"path":"app.py","content":"rejected edit"}',
                        }},
                        {"id": "bad-json", "function": {
                            "name": "repo_search", "arguments": '{"query": fixture-private-input}',
                        }},
                    ]
                    reply = {"choices": [{"finish_reason": "tool_calls", "message": {"tool_calls": calls}}]}
                    request = InferenceRequest(provider="openrouter", model="test", messages=messages,
                                               tools=[{"name": name} for name in self.offered])
                    return adapter.normalize(reply, request)
            elif self.turn == 2:
                outputs = {message.tool_call_id: json.loads(message.content) for message in messages if message.role == "tool"}
                assert outputs["initial-read"]["content"] == "before\n"
                if rejected_kind == "unoffered_tool":
                    assert any("outside the offered set" in message.content for message in messages[-2:])
                if rejected_kind == "shell_schema":
                    assert any("Shell arguments failed validation." in message.content and
                               "arguments declared in each offered tool schema" in message.content
                               for message in messages[-2:])
                if rejected_kind in {"search_context", "batch_search_context"}:
                    assert any("For context, use 0 through 10 lines." in message.content for message in messages[-2:])
                if rejected_kind == "batch_search_context":
                    assert any("inside patterns, an array of objects" in message.content for message in messages[-2:])
                if rejected_kind == "malformed_chat_json":
                    assert (gateway.root / "app.py").read_text() == "before\n"
                    assert set(outputs) == {"initial-read"}
                    assert any("Tool arguments for repo_search must be a valid JSON object" in message.content
                               for message in messages[-2:])
                    assert all("fixture-private-input" not in message.content for message in messages[-2:])
                for rejected_call in rejected:
                    error = outputs[rejected_call["id"]]
                    assert error["error_code"] == expected_error
                    assert error["executed"] == 0
                assert (gateway.root / "app.py").read_text() == "before\n"
            elif self.turn == 3:
                output = json.loads(messages[-1].content)
                assert output["content"] == "from app import handler\n"
                assert "read_file" in self.offered
            elif self.turn == 5:
                assert {CODING_RESULT_TOOL, "read_file"} <= self.offered
            selected = selections[self.turn]
            if self.turn != 1:
                assert {item["name"] for item in selected} <= self.offered
            self.turn += 1
            return SimpleNamespace(tool_calls=selected)

    model = Model()
    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_checkout_verification", check)
    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=model, max_tool_calls=4, programmatic_tool_calling_enabled=False))
    result = workflow.start("session", "Fix app.py", mode="auto", repair=True, workflow=workflow_choice())

    assert result.status == "success", result.message
    assert result.data["changed_files"] == ["app.py"]
    parent = workflow.board.get_task(result.data["task_id"])
    child, = workflow.board.list_tasks(parent_task_id=parent.task_id)
    assert checks == [child.task_id]
    assert model.turn == len(selections)
    assert parent.mode_workflow["tool_operations"] == 4


@pytest.mark.parametrize(("search_scope", "scope_error"), [({}, "SCOPED_EVIDENCE_REQUIRED"),
    ({"paths": ["src/*.py"]}, "INVALID_SEARCH_SCOPE")])
def test_adaptive_coding_corrects_shell_and_search_scope_separately(mode_gateway, monkeypatch, search_scope, scope_error):
    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL

    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions()
    (gateway.root / "src").mkdir()
    (gateway.root / "src/handler.py").write_text("before\n")
    search = {"query": "before"}
    scoped_search = {**search, "paths": ["src"]}
    selections = [
        [("repo_search", scoped_search), ("run_script_once", {"script": "ls"})],
        [("repo_search", {**search, **search_scope})],
        [("ls", {})],
        [("repo_search", scoped_search)],
        [("write_file", {"path": "src/handler.py", "content": "after\n"})],
        [(ISOLATED_CHECK_TOOL, {"argv": ["python", "src/handler.py"]})],
        [(CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Changed and checked the handler."})],
    ]

    async def check(root, command, *, task_id):
        assert (root / "src/handler.py").read_text() == "after\n"
        return {"passed": True, "exit_code": 0, "output": "passed"}

    class Model:
        turn = 0

        def with_tools(self, tools):
            self.offered = {tool["function"]["name"] for tool in tools}
            return self

        async def generate(self, messages, *, continuation):
            outputs = {message.tool_call_id: json.loads(message.content) for message in messages if message.role == "tool"}
            if self.turn == 1:
                assert outputs["0-0"]["rejected_call_id"] == "0-1"
                assert outputs["0-0"]["executed"] == 0 and "resubmit" in outputs["0-0"]["error"]
                assert outputs["0-1"]["error_code"] == "USE_REPOSITORY_TOOL"
            if self.turn == 2:
                assert outputs["1-0"]["error_code"] == scope_error
                assert outputs["1-0"]["executed"] == 0 and "Use ls" in outputs["1-0"]["error"]
                if search_scope:
                    assert "must name literal files or directories" in outputs["1-0"]["error"]
            if self.turn == 3:
                assert "src" in outputs["2-0"]["directories"]
            if self.turn == 4:
                assert outputs["3-0"]["matches"][0]["file"] == "src/handler.py"
            calls = [{"id": f"{self.turn}-{index}", "name": name, "args": args}
                     for index, (name, args) in enumerate(selections[self.turn])]
            assert all(call["name"] in self.offered for call in calls)
            self.turn += 1
            return SimpleNamespace(tool_calls=calls)

    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_checkout_verification", check)
    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Model(), max_tool_calls=4, programmatic_tool_calling_enabled=False))
    result = workflow.start("session", "Fix the handler", mode="auto", repair=True, workflow=workflow_choice())

    assert result.status == "success", result.message
    assert result.data["changed_files"] == ["src/handler.py"]
    parent = workflow.board.get_task(result.data["task_id"])
    assert parent.mode_workflow["tool_operations"] == 4


def test_adaptive_coding_recovers_from_shell_inspection_and_checks_build(mode_gateway, monkeypatch):
    from mana_agent.coding.adaptive import SHELL_TOOL_NAMES, USE_REPOSITORY_TOOL
    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
    from mana_agent.llm.errors import InvalidResponseError

    gateway, workflow = mode_gateway
    subprocess.run(["git", "init", "--quiet"], cwd=gateway.root, check=True)
    gateway._entry_router.llm = Decisions()
    ls = ("ls", {})
    verify = (ISOLATED_CHECK_TOOL, {"argv": ["python", "app.py"]})
    edit = ("write_file", {"path": "app.py", "content": "after\n"})
    selections = [
        [("run_command", {"cmd": "ls -la && git status --short"}), ls],
        None,
        [ls, ("git_status", {})],
        [("read_file", {"path": "app.py"})],
        [("shell", {"action": {"commands": ["ls -la && python app.py"]}, "cwd": "."}), edit],
        [edit, verify],
        [(CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Repaired and checked app.py."})],
    ]
    checks = []

    async def check(root, command, *, task_id):
        assert command.argv == ("python", "app.py")
        contents = (root / "app.py").read_text()
        checks.append(contents)
        return {"passed": contents == "after\n", "exit_code": int(contents != "after\n"), "output": contents}

    class Model:
        turn = 0

        def with_tools(self, tools):
            self.offered = {tool["function"]["name"]: tool["function"] for tool in tools}
            return self

        async def generate(self, messages, *, continuation):
            turn = self.turn
            self.turn += 1
            outputs = {message.tool_call_id: json.loads(message.content) for message in messages if message.role == "tool"}
            if turn < 6:
                assert SHELL_TOOL_NAMES <= self.offered.keys()
                assert {"ls", "git_status", "read_file", ISOLATED_CHECK_TOOL} <= self.offered.keys()
                assert set(self.offered["ls"]["parameters"]["properties"]) == {
                    "after", "depends_on",
                }
            if turn == 1:
                assert outputs["0-1"]["executed"] == 0 and outputs["0-1"]["rejected_call_id"] == "0-0"
                rejection = outputs["0-0"]
                assert rejection["error_code"] == USE_REPOSITORY_TOOL and rejection["executed"] == 0
                assert "ls" in rejection["error"].split()
                assert "git_status" in rejection["error"].split()
                raise InvalidResponseError("Unexpected ls argument", reason_code="tool_arguments_invalid",
                    public_detail="Provider tool arguments violate the registered schema for ls")
            if turn == 2:
                assert any("registered schema for ls" in message.content for message in messages[-2:])
            if turn == 3:
                assert outputs["2-0"]["ok"] and outputs["2-1"]["ok"]
            if turn == 5:
                assert outputs["3-0"]["content"] == "before\n"
                assert outputs["4-0"]["error_code"] == USE_REPOSITORY_TOOL
                assert ISOLATED_CHECK_TOOL in outputs["4-0"]["error"]
                assert "read_file" in outputs["4-0"]["error"]
                assert outputs["4-1"]["executed"] == 0
            selected = selections[turn]
            assert selected and all(name in self.offered for name, _ in selected)
            return SimpleNamespace(tool_calls=[{"id": f"{turn}-{index}", "name": name, "args": args}
                                              for index, (name, args) in enumerate(selected)])

    model = Model()
    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_checkout_verification", check)
    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=model, max_tool_calls=6, programmatic_tool_calling_enabled=False))
    result = workflow.start("session", "Fix the failing build", mode="debug", repair=True,
                            workflow=workflow_choice(mode="debug"))

    assert result.status == "success", result.message
    assert result.data["changed_files"] == ["app.py"]
    assert model.turn == len(selections)
    assert checks == ["after\n"]
    parent = workflow.board.get_task(result.data["task_id"])
    assert parent.mode_workflow["tool_operations"] == 5


@pytest.mark.parametrize("mode", ["auto", "debug"])
def test_interleaved_evidence_uses_one_supervised_coding_assignment(mode_gateway, monkeypatch, mode):
    from mana_agent.approval.models import ApprovalMode
    from mana_agent.approval.policy import resolve_effective_approval_mode, set_approval_mode
    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
    from mana_agent.multi_agent.agents.tool_runner_agent import ToolRunnerAgent
    from mana_agent.repository_evidence.models import EvidenceRef
    from mana_agent.repository_evidence.tool_queue import ToolQueueStore

    gateway, workflow = mode_gateway
    root = gateway.root
    (root / "app.py").write_text("value = 'before'\n")
    (root / "helper.py").write_text("def helper():\n    return 1\n")
    subprocess.run(["git", "init", "--quiet"], cwd=root, check=True)
    subprocess.run(["git", "add", "--", "app.py", "helper.py"], cwd=root, check=True)
    subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.com",
                    "commit", "--no-gpg-sign", "-qm", "Initial fixture"], cwd=root, check=True)

    set_approval_mode(ApprovalMode.FULL_ACCESS)
    gateway._entry_router.llm = Decisions()
    gateway._autonomous_controller.config = AutonomousExecutionConfig(max_no_progress_cycles=16)
    read = ("read_file", {"path": "app.py", "start_line": 1, "end_line": 1})
    search = ("repo_search", {"query": "before", "paths": ["app.py"]})
    git = [("git_status", {}), ("git_log", {"limit": 1, "oneline": False})]
    check = (ISOLATED_CHECK_TOOL, {"argv": ["python", "app.py"]})
    selections = ([search, read] if mode == "auto" else [read, *git, search]) + [
        ("run_command", {"argv": [sys.executable, "-V"]}),
        ("repo_search", {"query": "helper", "paths": ["helper.py"]}),
        ("read_file", {"path": "helper.py", "start_line": 1, "end_line": 1}),
        *([*git, read] if mode == "auto" else []),
        ("write_file", {"path": "app.py", "content": "value = 'first_attempt'\n"}),
        check,
        ("repo_search", {"query": "first_attempt", "paths": ["app.py"]}),
        read,
        ("apply_patch", {"patch": "*** Begin Patch\n*** Update File: app.py\n@@\n-value = 'first_attempt'\n+value = 'fixed'\n*** End Patch"}),
        check,
        (CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Fixed and checked app.py."}),
    ]

    bindings = []
    execute = ToolRunnerAgent.execute

    def capture(runner, request, implementation):
        bindings.append((request, runner.authority, resolve_effective_approval_mode()))
        return execute(runner, request, implementation)

    monkeypatch.setattr(ToolRunnerAgent, "execute", capture)
    checks = []

    async def verify(checkout, command, *, task_id):
        current = (checkout / "app.py").read_text()
        checks.append((task_id, current))
        passed = current == "value = 'fixed'\n"
        return {"passed": passed, "exit_code": int(not passed),
                "output": "passed" if passed else "app.py:1: AssertionError: unexpected first_attempt"}

    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_checkout_verification", verify)

    class Model:
        turn = 0

        def with_tools(self, tools):
            self.offered = {entry["function"]["name"] for entry in tools}
            return self

        async def generate(self, messages, *, continuation):
            if self.turn:
                previous = next(message for message in reversed(messages) if message.role == "tool")
                assert previous.tool_call_id == f"interleaved-{self.turn - 1}"
                observation = json.loads(previous.content)
                tool, args = selections[self.turn - 1]
                if tool == ISOLATED_CHECK_TOOL:
                    assert observation["passed"] is (len(checks) == 2)
                else:
                    assert observation["ok"], observation
                if tool == "git_log":
                    assert "Initial fixture" in observation["stdout"]
                    assert observation["command"] == ["git", "log", "-1"]
                if tool == "repo_search":
                    assert args["query"] in observation["matches"][0]["text"]
                if tool == "read_file" and len(checks) == 1:
                    assert observation["content"] == "value = 'first_attempt'\n"
            tool, args = selections[self.turn]
            assert tool in self.offered
            call = {"id": f"interleaved-{self.turn}", "name": tool, "args": args}
            self.turn += 1
            return ModelResponse(tool_calls=[call])

    model = Model()
    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=model, programmatic_tool_calling_enabled=False))
    result = workflow.start("session", "Fix the value in app.py and check helper.py", mode=mode,
                            repair=True, workflow=workflow_choice(mode=mode))

    assert result.status == "success", result.message
    assert model.turn == len(selections)
    child, = workflow.board.list_tasks(parent_task_id=result.data["task_id"])
    assert child.task_kind not in {"investigation", "understanding"}
    assert not workflow.board.list_tasks(parent_task_id=child.task_id)
    supervised = workflow.lane.execution_supervisor.get_task(child.task_id)
    assert not supervised.child_task_ids
    receipts = ToolQueueStore(workflow.board.store.db).operation_receipts(child.task_id)
    assert [receipt["tool_name"] for receipt in receipts] == [tool for tool, _ in selections[:-1]]
    assert {receipt["attempt_id"] for receipt in receipts} == {supervised.attempt_id}
    assert [request.tool_call_id for request, _, _ in bindings] == [receipt["tool_call_id"] for receipt in receipts]
    assert {request.task_id for request, _, _ in bindings} == {child.task_id}
    assert all(authority is bindings[0][1] and approval == ApprovalMode.FULL_ACCESS
               for _, authority, approval in bindings)
    assert checks == [(child.task_id, "value = 'first_attempt'\n"), (child.task_id, "value = 'fixed'\n")]
    from mana_agent.coding.file_evidence import store_for
    helper = store_for(root).read("helper.py")
    app = store_for(root).read("app.py")
    assert helper is not None and helper["status"] == "current"
    assert app is not None and app["status"] == "current"


@pytest.mark.parametrize("mode", ["auto", "debug"])
@pytest.mark.parametrize("interruption", [None, "after_edit", "legacy_allowance"])
def test_realtime_coding_continues_past_usage_estimates(mode_gateway, monkeypatch, mode, interruption):
    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
    from mana_agent.coding.verification_evidence import pytest_observation

    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions()
    gateway._autonomous_controller.config = AutonomousExecutionConfig(max_tool_calls=2, max_model_turns=2)
    (gateway.root / "caller.py").write_bytes(b"from app import handler\n")
    test_path = "test_app.py"
    (gateway.root / test_path).write_text(
        "from pathlib import Path\n\ndef test_result():\n"
        "    assert Path('app.py').read_text() == 'fixed\\n'\n")
    (gateway.root / "pyproject.toml").write_text('[tool.pytest.ini_options]\naddopts = "-q"\n')
    checks, milestones = [], []

    def activity(_event, **fields):
        metadata = fields.get("metadata") or {}
        if metadata.get("reason_code") == "CODING_USAGE_ESTIMATE_REACHED":
            milestones.append((metadata["unit"], metadata["actual"], metadata["estimate"]))

    async def check(root, command, *, task_id):
        assert (root / "app.py").read_text() == "fixed\n"
        checks.append(task_id)
        output = f"{test_path}::test_result PASSED [100%]\n================ 1 passed in 0.01s ================\n"
        return {"passed": True, "exit_code": 0, "output": output,
                "test_execution": pytest_observation(command.argv, command.cwd, output, truncated=False)}

    monkeypatch.setattr("mana_agent.gateway.mode_workflow.emit_activity", activity)
    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_checkout_verification", check)
    selections = [("read-app", "read_file", {"path": "app.py"}),
                  ("read-caller", "read_file", {"path": "caller.py"})]
    if interruption == "legacy_allowance":
        selections.append(None)
    selections.extend([
        ("read-check", "read_file", {"path": test_path}),
        ("false-blocker", CODING_RESULT_TOOL, {"disposition": "blocked", "blocker_kind": "accounting",
                                             "summary": "The local allowance was exhausted."}),
        ("edit", "write_file", {"path": "app.py", "content": "fixed\n"}),
    ])
    if interruption == "after_edit":
        selections.append(None)
    selections.extend([
        ("check", ISOLATED_CHECK_TOOL, {"argv": [sys.executable, "-m", "pytest", "-v", test_path]}),
        ("done", CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Applied and verified the repair."}),
    ])

    class Model:
        turns = 0

        def with_tools(self, tools):
            self.offered = {tool["function"]["name"] for tool in tools}
            return self

        async def generate(self, messages, *, continuation):
            assert {"read_file", "write_file", ISOLATED_CHECK_TOOL, CODING_RESULT_TOOL} <= self.offered
            assert "renew_coding_budget" not in self.offered
            selection = selections[self.turns]
            self.turns += 1
            if selection is None:
                raise TimeoutError("Interrupted after saving the observations")
            call_id, name, args = selection
            outputs = {message.tool_call_id: json.loads(message.content) for message in messages
                       if message.role == "tool"}
            if call_id == "read-check":
                assert outputs["read-app"]["content"] == "before\n"
                assert outputs["read-caller"]["content"] == "from app import handler\n"
                return ModelResponse(tool_calls=[
                    {"id": call_id, "name": name, "args": args},
                    {"id": "read-config", "name": "read_file", "args": {"path": "pyproject.toml"}},
                ])
            if call_id == "edit":
                assert outputs["false-blocker"]["error_code"] == "CODING_RESULT_REJECTED"
                assert outputs["read-config"]["ok"]
                assert (gateway.root / "app.py").read_text() == "before\n"
            if call_id == "check":
                assert outputs["edit"]["ok"]
            return ModelResponse(tool_calls=[{"id": call_id, "name": name, "args": args}])

    model = Model()
    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=model, max_tool_calls=4 if mode == "auto" else 3,
                                            programmatic_tool_calling_enabled=False))
    result = workflow.start("session", "Fix app.py using caller.py and check.py", mode=mode, repair=True,
                            workflow=workflow_choice(mode=mode))
    task_id = result.data["task_id"]
    child, = workflow.board.list_tasks(parent_task_id=task_id)
    if interruption:
        assert result.status == "error", result.message
        parent = workflow.board.get_task(task_id)
        if interruption == "legacy_allowance":
            saved = parent.mode_workflow["adaptive_continuation"]
            assert parent.mode_workflow["tool_operations"] == 2
            saved.pop("adaptive_usage_estimates_only")
            saved["native_adaptive_progress"].update(recovering=True, exhausted=True, renewal_waiting=True)
            workflow.board.update_task(task_id, mode_workflow=parent.mode_workflow)
        else:
            assert (gateway.root / "app.py").read_text() == "fixed\n"
        result = workflow.retry(task_id)

    assert result.status == "success", result.message
    assert result.data["changed_files"] == ["app.py"]
    persisted = workflow.board.get_task(task_id).mode_workflow
    assert persisted["decision_count"] == model.turns == len(selections)
    assert persisted["tool_operations"] == 6
    assert sorted(op["call_id"] for op in persisted["adaptive_continuation"]["executed_operations"]) == [
        "check", "edit", "read-app", "read-caller", "read-check", "read-config",
    ]
    assert checks == [child.task_id]
    assert milestones == [("model turns", 2, 2), ("tool calls", 2, 2)]
    assert [row.task_id for row in workflow.board.list_tasks(parent_task_id=task_id)] == [child.task_id]


@pytest.mark.parametrize("limit", ["spending", "task_spending", "provider_context"])
def test_realtime_coding_honors_host_accounting_denial(mode_gateway, monkeypatch, limit):
    from decimal import Decimal

    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.config.settings import Settings
    from mana_agent.context_cost.governor import ContextCostGovernor
    from mana_agent.context_cost.profiles import ModelIdentity, ModelTokenProfile
    from mana_agent.llm.capabilities import ModelProfile, observation
    from mana_agent.llm.engine import NativeLLMEngine

    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions()
    gateway._autonomous_controller.config = AutonomousExecutionConfig(max_tool_calls=1, max_model_turns=1)
    governor = ContextCostGovernor(session_id="session", mode="observe", settings=Settings(
        mana_context_cost_log_enabled=False, mana_routing_session_cost_budget=0.000001 if limit == "spending" else None,
        mana_routing_task_cost_budget=0.000001 if limit == "task_spending" else None,
    ))
    provider, model = "openrouter", "fixture-model"
    window = 256 if limit == "provider_context" else 65536
    governor.register_model_profiles([ModelTokenProfile(
        identity=ModelIdentity(provider, model), context_window=window,
        max_output_tokens=128, input_price_per_million=Decimal("1"), output_price_per_million=Decimal("1"),
        source="fixture", confidence="high",
    )])

    calls = []

    class Rejected(Exception):
        status_code = 400
        body = {"error": {"code": "context_length_exceeded"}}

    class Adapter:
        async def generate(self, request):
            calls.append(request)
            if limit != "provider_context":
                pytest.fail("An authorized spending cap must stop before provider dispatch")
            raise Rejected

    client = NativeLLMEngine(provider=provider, model=model, api_key="fixture", base_url="https://example.invalid",
        endpoint="chat_completions", adapter=Adapter(), parameters={"max_output_tokens": 64})
    client.context_cost_governor = governor
    profile = ModelProfile(provider=provider, model_id=model, facts={
        key: observation(value, source="provider", confidence=1) for key, value in {
            "tool_calling": True, "input_text": True, "output_text": True, "context_window": window,
            "max_output_tokens": 128,
        }.items()
    })
    monkeypatch.setattr(client, "profile", lambda *_args, **_kwargs: profile)
    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(model=model, provider=provider, llm_client=client,
                                            programmatic_tool_calling_enabled=False))
    result = workflow.start("session", "Fix app.py", mode="debug", repair=True, workflow=workflow_choice(mode="debug"))

    assert result.status == "error" and result.data["phase"] == "blocked"
    reason = "context_limit_deficit" if limit == "provider_context" else "monetary_budget_exhausted"
    assert reason in result.message
    assert len(calls) == (1 if limit == "provider_context" else 0)
    assert (gateway.root / "app.py").read_text() == "before\n"
    assert workflow.board.get_task(result.data["task_id"]).mode_workflow.get("tool_operations", 0) == 0


def test_realtime_native_verifies_after_advisory_usage(mode_gateway, monkeypatch):
    from decimal import Decimal

    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
    from mana_agent.coding.verification_evidence import pytest_observation
    from mana_agent.config.settings import Settings
    from mana_agent.context_cost.governor import ContextCostGovernor
    from mana_agent.context_cost.profiles import ModelIdentity, ModelTokenProfile
    from mana_agent.llm.capabilities import ModelProfile, observation
    from mana_agent.llm.engine import NativeLLMEngine
    from mana_agent.llm.types import Usage

    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions()
    (gateway.root / "test_app.py").write_text(
        "from pathlib import Path\n\ndef test_result():\n"
        "    assert Path('app.py').read_text() == 'fixed\\n'\n",
    )
    provider, model = "openrouter", "fixture-model"
    governor = ContextCostGovernor(session_id="session", mode="enforce", settings=Settings(
        mana_routing_task_token_budget=1, mana_context_cost_log_enabled=False,
    ))
    governor.register_model_profiles([ModelTokenProfile(
        identity=ModelIdentity(provider, model), context_window=65536, max_output_tokens=128,
        input_price_per_million=Decimal("0"), output_price_per_million=Decimal("0"), source="fixture",
    )])
    forecast_reasons = []

    def forecast(value):
        forecast_reasons.append(value.advisory_tokens)
        workflow.lane.recalculate_budget(
            value.task_id, forecast_input_tokens=value.forecast_input_tokens,
            forecast_output_tokens=value.forecast_output_tokens, forecast_cost=value.forecast_cost,
            accounting_reservation_id=value.accounting_reservation_id, advisory_tokens=value.advisory_tokens,
        )

    def finish(task_id, **kwargs):
        usage = governor.task_usage(task_id)
        workflow.lane.synchronize_usage(task_id, consumed_input_tokens=usage["consumed_input_tokens"],
                                       consumed_output_tokens=usage["consumed_output_tokens"], actual_cost=0)
        return workflow.lane.finish(task_id, **kwargs)

    governor.set_task_budget_reconciler(forecast)
    gateway._finish_lane = finish
    checks = []

    async def check(root, command, *, task_id):
        assert (root / "app.py").read_text() == "fixed\n"
        output = "test_app.py::test_result PASSED [100%]\n================ 1 passed in 0.01s ================\n"
        checks.append(task_id)
        return {"passed": True, "exit_code": 0, "output": output,
                "test_execution": pytest_observation(command.argv, command.cwd, output, truncated=False)}

    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_checkout_verification", check)
    selections = iter([
        ("read", "read_file", {"path": "app.py"}),
        ("test", "read_file", {"path": "test_app.py"}),
        ("edit", "write_file", {"path": "app.py", "content": "fixed\n"}),
        ("check", ISOLATED_CHECK_TOOL, {"argv": [sys.executable, "-m", "pytest", "-v", "test_app.py"]}),
        ("result", CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Verified the edit."}),
    ])

    class Adapter:
        async def generate(self, request):
            identity, name, args = next(selections)
            usage = Usage(input_tokens=60000, output_tokens=10, total_tokens=60010) if identity == "result" else Usage(
                input_tokens=100, output_tokens=10, total_tokens=110,
            )
            return ModelResponse(tool_calls=[{"id": identity, "name": name, "args": args}], usage=usage)

    engine = NativeLLMEngine(provider=provider, model=model, api_key="fixture", base_url="https://fixture.invalid",
                             endpoint="chat_completions", adapter=Adapter(), parameters={"max_output_tokens": 64})
    engine.context_cost_governor = governor
    profile = ModelProfile(provider=provider, model_id=model, facts={
        key: observation(value, source="provider", confidence=1) for key, value in {
            "tool_calling": True, "input_text": True, "output_text": True, "context_window": 65536,
            "max_output_tokens": 128,
        }.items()
    })
    monkeypatch.setattr(engine, "profile", lambda *_args, **_kwargs: profile)
    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(model=model, provider=provider, llm_client=engine,
                                            programmatic_tool_calling_enabled=False))
    outcome = workflow.start("session", "Fix app.py and verify it with test_app.py", mode="debug", repair=True,
                             workflow=workflow_choice(mode="debug"))

    assert outcome.status == "success", outcome.message
    child, = workflow.board.list_tasks(parent_task_id=outcome.data["task_id"])
    record = workflow.lane.execution_supervisor.get_task(child.task_id)
    assert checks == [child.task_id]
    assert forecast_reasons == [True] * 5
    assert record.budget_overrun["status"] == "advisory"
    assert record.token_usage > record.token_budget
    assert workflow.lane.execution_supervisor.get_verified_execution_result(child.task_id).is_verified


@pytest.mark.parametrize("branch_created, external_edit", [(True, False), (True, True), (False, False)])
def test_branch_creation_preserves_only_matching_reads(mode_gateway, branch_created, external_edit):
    from hashlib import sha256

    gateway, workflow = mode_gateway
    path = gateway.root / "app.py"
    digest = sha256(path.read_bytes()).hexdigest()
    state = {"adaptive_source_versions": {"app.py": digest}}
    message = {"role": "tool", "content": json.dumps({
        "ok": True, "source_evidence": {"source_kind": "file", "path": "app.py", "sha256": digest},
        "content": "before\n",
    })}
    if external_edit:
        path.write_text("external\n")
    refreshed = workflow._reconcile_adaptive_context(
        gateway.root, state, {"native_messages": [message]}, {}, poll=False,
        checkout_changed=True, preserve_reads=branch_created,
    )
    if branch_created and not external_edit:
        assert refreshed["native_messages"] == [message]
        assert refreshed["native_progress_drift"] == []
    else:
        assert json.loads(refreshed["native_messages"][0]["content"])["stale"]


def test_agent_edit_keeps_its_current_version_without_a_drift_notice(mode_gateway):
    from hashlib import sha256

    gateway, workflow = mode_gateway
    path = gateway.root / "app.py"
    before = sha256(path.read_bytes()).hexdigest()
    path.write_text("edited\n")
    after = sha256(path.read_bytes()).hexdigest()
    state = {"adaptive_source_versions": {"app.py": before}}
    resume = {"native_messages": [{"role": "tool", "content": json.dumps({
        "ok": True, "source_evidence": {"source_kind": "file", "path": "app.py", "sha256": before},
        "content": "before\n",
    })}]}
    refreshed = workflow._reconcile_adaptive_context(gateway.root, state, resume, {"app.py": after}, poll=True)
    assert refreshed["native_progress_drift"] == []
    assert refreshed["changed_files"] == ["app.py"]
    assert state["adaptive_file_versions"] == {"app.py": after}
    assert len(refreshed["native_messages"]) == 1
    assert "content" not in json.loads(refreshed["native_messages"][0]["content"])


def test_checkout_identity_change_marks_observations_historical_with_unchanged_content(mode_gateway):
    from hashlib import sha256

    from mana_agent.coding.models import ISOLATED_CHECK_TOOL

    gateway, workflow = mode_gateway
    digest = sha256((gateway.root / "app.py").read_bytes()).hexdigest()
    state = {"adaptive_source_versions": {"app.py": digest}}
    resume = {"native_continuation": {"response_id": "original"}, "native_messages": [
        {"role": "tool", "content": json.dumps({
            "ok": True, "source_evidence": {"source_kind": "file", "path": "app.py", "sha256": digest},
            "content": "before\n",
        })},
    ], "verification_results": [{"tool": ISOLATED_CHECK_TOOL, "result": {"passed": True}}]}
    refreshed = workflow._reconcile_adaptive_context(gateway.root, state, resume, {}, poll=True, checkout_changed=True)
    observation = json.loads(refreshed["native_messages"][0]["content"])
    assert observation["source_evidence"]["sha256"] == digest
    assert observation["stale"] and observation["freshness"] == "historical"
    assert "content" not in observation
    assert refreshed["native_continuation"] is None
    assert refreshed["verification_results"] == []


@pytest.mark.parametrize("mode", ["auto", "debug"])
@pytest.mark.parametrize("new_ranges", [False, True], ids=["repeated-read", "new-ranges"])
@pytest.mark.parametrize("parallel", [False, True], ids=["sequential", "parallel"])
def test_realtime_recovery_keeps_working_past_the_old_cutoffs(mode_gateway, monkeypatch, mode, new_ranges, parallel):
    from datetime import timedelta

    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
    from mana_agent.repository_evidence.tool_queue import ToolQueueStore

    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions()
    gateway._autonomous_controller.config = AutonomousExecutionConfig(max_no_progress_cycles=1)
    supervisor = workflow.lane.execution_supervisor
    started = utc_now()
    now = started
    monkeypatch.setattr(supervisor, "clock", lambda: now)
    monkeypatch.setattr(supervisor.config, "default_task_deadline_seconds", 2)
    (gateway.root / "app.py").write_text("\n".join(f"value_{i} = {i}" for i in range(1, 6)) + "\n", newline="\n")
    (gateway.root / "dependency.py").write_bytes(b"expected = True\n")
    (gateway.root / "caller.py").write_bytes(b"from dependency import expected\n")
    warnings = []
    milestones = []
    calls = []

    def activity(_event, *, title=None, **fields):
        metadata = fields.get("metadata", {})
        if metadata.get("reason_code") == "CODING_NO_PROGRESS":
            warnings.append(title)
        if _event == "context.coding_milestone":
            milestones.append(metadata.get("phase"))

    monkeypatch.setattr("mana_agent.services.activity_context.emit_activity", activity)
    inspection = [
        (f"inspection-{index}", "read_file", {"path": "app.py", "start_line": line, "end_line": line})
        for index, line in enumerate(range(1, 6) if new_ranges else [1] * 5)
    ]
    selections = [
        *inspection,
        ("cached", "read_file", inspection[0][2]),
        ("focused-search", "repo_search", {"query": "expected", "paths": ["dependency.py"]}),
        ("baseline", ISOLATED_CHECK_TOOL, {"argv": ["python", "app.py"], "purpose": "baseline"}),
        ("missing-scope", "repo_search", {"query": "expected"}),
        ("focused-read", "read_file", {"path": "dependency.py"}),
        ("diagnostic", ISOLATED_CHECK_TOOL, {"argv": ["python", "dependency.py"], "purpose": "diagnostic",
                                           "criterion": "Distinguish a dependency load failure from the caller fallback."}),
        ("edit", "write_file", {"path": "app.py", "content": "from dependency import expected\n"}),
        ("check", ISOLATED_CHECK_TOOL, {"argv": ["python", "app.py"]}),
        ("complete", CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Verified the repair."}),
    ]
    class Model:
        def with_tools(self, tools):
            self.offered = {entry["function"]["name"] for entry in tools}
            for entry in tools:
                assert {"evidence_need", "evidence_from"}.isdisjoint(
                    entry["function"]["parameters"].get("properties", {})
                )
            return self

        async def generate(self, messages, *, continuation):
            nonlocal now
            index = len(calls)
            assert {"read_file", "write_file", ISOLATED_CHECK_TOOL} <= self.offered
            call_id, name, args = selections[index]
            if index >= 2:
                receipts = {message.tool_call_id: json.loads(message.content) for message in messages
                            if message.role == "tool"}
                assert receipts["inspection-0"]["source_evidence"]["sha256"]
                if new_ranges and "edit" not in calls:
                    assert receipts["inspection-1"]["content"] == "value_2 = 2\n"
                if call_id == "focused-search":
                    assert receipts["cached"]["reused"]
                    assert receipts["cached"]["source_evidence"]["sha256"] == receipts["inspection-0"]["sha256"]
                    assert "retained source" in receipts["cached"]["progress_notice"]
                    now = started + timedelta(seconds=3)
                if call_id == "missing-scope":
                    assert receipts["focused-search"]["matches"]
                    assert receipts["baseline"]["purpose"] == "baseline" and receipts["baseline"]["passed"]
                if call_id == "focused-read":
                    assert receipts["scoped-sibling"]["content"] == "from dependency import expected\n"
                    assert receipts["dependent"]["error_code"] == "DEPENDENCY_FAILED"
                    assert receipts["missing-scope"]["error_code"] == "SCOPED_EVIDENCE_REQUIRED"
                if call_id == "diagnostic":
                    assert receipts["focused-read"]["content"] == "expected = True\n"
                    assert "next_action" not in receipts["focused-read"]
                if call_id == "edit":
                    assert receipts["diagnostic"]["purpose"] == "diagnostic" and receipts["diagnostic"]["passed"]
            calls.append(call_id)
            group = [{"id": call_id, "name": name, "args": args}]
            if call_id == "missing-scope":
                group.extend([
                    {"id": "scoped-sibling", "name": "read_file", "args": {
                        "path": "caller.py", "after": [call_id],
                    }},
                    {"id": "dependent", "name": "read_file", "args": {
                        "path": "dependency.py", "depends_on": [call_id],
                    }},
                ])
            return ModelResponse(tool_calls=group)

    async def verify(root, command, *, task_id):
        assert now > started + timedelta(seconds=supervisor.config.default_task_deadline_seconds)
        content = (root / "app.py").read_text()
        if command.purpose in {"baseline", "diagnostic"}:
            assert content.startswith("value_1 = 1\n")
        else:
            assert content == "from dependency import expected\n"
        return {"passed": True, "exit_code": 0, "output": "checked"}

    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_checkout_verification", verify)
    gateway._coding_agent = UnifiedCodingAgentFacade(
        repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Model(), programmatic_tool_calling_enabled=False,
                                            parallel_scheduling_enabled=parallel),
    )
    result = workflow.start("session", "Fix app.py", mode=mode, repair=True, workflow=workflow_choice(mode=mode))

    assert result.status == "success", result.message
    assert calls == [call_id for call_id, _, _ in selections]
    assert len(warnings) == 1
    assert milestones.count("first_focused_diagnostic") == 1
    assert milestones.index("first_focused_diagnostic") < milestones.index("first_source_edit")
    task_id = result.data["task_id"]
    child, = workflow.board.list_tasks(parent_task_id=task_id)
    assert all(supervisor.get_task(task).deadline_at is None for task in (task_id, child.task_id))
    receipts = ToolQueueStore(workflow.board.store.db).operation_receipts(child.task_id)
    executed = {row["tool_call_id"] for row in receipts}
    assert {"scoped-sibling", "focused-search", "focused-read"} <= executed
    assert {"dependent", "missing-scope"}.isdisjoint(executed)
    saved_progress = workflow.board.get_task(task_id).mode_workflow["adaptive_continuation"]["native_adaptive_progress"]
    assert not saved_progress["recovering"] and not saved_progress["recovery_episode"]
    assert "recovery_observations" not in saved_progress
    assert supervisor.get_verified_execution_result(child.task_id).is_verified


@pytest.mark.parametrize("repairs_until_success", [4, None], ids=["success", "repeat"])
def test_adaptive_checkout_build_continues_or_alarms_on_repeat(mode_gateway, monkeypatch, repairs_until_success):
    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL

    gateway, workflow = mode_gateway
    subprocess.run(["git", "init", "--quiet"], cwd=gateway.root, check=True)
    (gateway.root / ".gitignore").write_text("build/\n")
    (gateway.root / "build").mkdir()
    gateway._entry_router.llm = Decisions()
    controller = gateway._autonomous_controller
    controller.config = AutonomousExecutionConfig(max_tool_calls=2 if repairs_until_success else 8,
        max_model_turns=4, max_no_progress_cycles=1)
    builds, alarms = [], []

    def run(_gateway, adapter):
        assert adapter.cwd == gateway.root.resolve()
        if adapter.argv == ["cmake", "-S", ".", "-B", "build"]:
            (adapter.cwd / "build" / "configured").touch()
            return {"ok": True, "returncode": 0}
        assert adapter.argv == ["cmake", "--build", "build"]
        assert (adapter.cwd / "build" / "configured").is_file()
        builds.append((adapter.parent_task_id, adapter.idempotency_key))
        (adapter.cwd / "build" / "output").write_text(str(len(builds)))
        passed = repairs_until_success is not None and len(builds) > repairs_until_success
        return {"ok": passed, "returncode": 0 if passed else 2, "stderr": f"Build output after {len(builds)}ms"}

    def activity(_event, *, title, **fields):
        if fields.get("metadata", {}).get("reason_code") == "CODING_NO_PROGRESS":
            alarms.append(title)

    monkeypatch.setattr("mana_agent.coding.programmatic.execute_coding_shell_action", run)
    monkeypatch.setattr("mana_agent.services.activity_context.emit_activity", activity)
    verify = (ISOLATED_CHECK_TOOL, {"argv": ["cmake", "--build", "build"],
                                  "setup_argv": [["cmake", "-S", ".", "-B", "build"]]})
    if repairs_until_success is None:
        groups = [[verify], [verify], [verify], [
            (CODING_RESULT_TOOL, {"disposition": "blocked", "blocker_kind": "no_progress",
                                  "summary": "The build still fails after recovery."}),
        ]]
    else:
        groups = []
        for index in range(repairs_until_success + 1):
            groups.append([("write_file", {"path": "app.py", "content": f"repair = {index}\n"}), verify])
        groups.append([(CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Build passed."})])

    class Model:
        turn = 0

        def with_tools(self, tools):
            self.offered = {tool["function"]["name"] for tool in tools}
            return self

        async def generate(self, messages, *, continuation):
            group = groups[self.turn]
            self.turn += 1
            assert all(name in self.offered for name, _ in group)
            return SimpleNamespace(tool_calls=[{"id": f"build-{self.turn}-{index}", "name": name, "args": args}
                                              for index, (name, args) in enumerate(group)])

    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Model(), max_tool_calls=controller.config.max_tool_calls,
                                            programmatic_tool_calling_enabled=False))
    result = workflow.start("session", "Repair and build", mode="auto", repair=True, workflow=workflow_choice())

    assert len({task_id for task_id, _ in builds}) == 1
    assert len({key for _, key in builds}) == len(builds)
    if repairs_until_success is None:
        assert result.status == "error"
        assert len(builds) == 1  # Repeated failures on the same observed source reuse the diagnostic.
        assert alarms
    else:
        assert result.status == "success", result.message
        parent = workflow.board.get_task(result.data["task_id"])
        assert parent.mode_workflow["tool_operations"] == 2 * (repairs_until_success + 1)
        assert result.data["changed_files"] == ["app.py"]
        assert [row["exit_code"] for row in result.data["verification"]] == [2] * repairs_until_success + [0]
        assert not alarms


@pytest.mark.parametrize("external_edit", [False, True])
def test_adaptive_coding_resumes_after_a_model_wait_failure(mode_gateway, monkeypatch, external_edit):
    from datetime import timedelta

    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL

    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions()
    from mana_agent.repository_evidence.tool_queue import ToolQueueStore

    (gateway.root / "caller.py").write_bytes(b"from app import handler\n")
    actions = iter([
        ("read_file", {"path": "app.py"}),
        ("write_file", {"path": "app.py", "content": "fixed\n"}),
        None,
        (ISOLATED_CHECK_TOOL, {"argv": ["python", "app.py"]}),
        (CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Fixed and checked."}),
    ])
    calls = []

    class Model:
        def with_tools(self, tools):
            self.offered = {tool["function"]["name"] for tool in tools}
            return self

        async def generate(self, messages, *, continuation):
            selection = next(actions)
            calls.append(selection)
            if selection is None:
                raise TimeoutError("Provider attempt interrupted")
            tool, args = selection
            if len(calls) == 1:
                return SimpleNamespace(tool_calls=[
                    {"id": "resume-1", "name": tool, "args": args},
                    {"id": "missing", "name": "read_file", "args": {"path": "missing.py"}},
                    {"id": "dependent", "name": "read_file", "args": {"path": "caller.py"},
                     "caller": {"type": "direct", "depends_on": ["missing"]}},
                    {"id": "ordering-only", "name": "read_file", "args": {"path": "caller.py"},
                     "caller": {"type": "direct", "after": ["missing"]}},
                ])
            if tool == ISOLATED_CHECK_TOOL:
                assert any("same assignment" in message.content for message in messages)
                assert any('"stale": true' in message.content for message in messages)
                assert "read_file" in self.offered
                assert "investigate_repository" in self.offered
                results = {message.tool_call_id: json.loads(message.content) for message in messages
                           if message.role == "tool"}
                assert results["missing"]["error_code"] == "file_not_found"
                assert results["dependent"]["error_code"] == "DEPENDENCY_FAILED"
                assert results["ordering-only"]["content"] == "from app import handler\n"
            return SimpleNamespace(tool_calls=[{"id": f"resume-{len(calls)}", "name": tool, "args": args}])

    async def check(root, command, *, task_id):
        assert (root / "app.py").read_text() == ("external edit\n" if external_edit else "fixed\n")
        return {"passed": True, "exit_code": 0, "output": "passed"}

    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_checkout_verification", check)
    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Model(), programmatic_tool_calling_enabled=False))
    first = workflow.start("session", "Fix app.py", mode="debug", repair=True, workflow=workflow_choice(mode="debug"))
    task_id = first.data["task_id"]
    child, = workflow.board.list_tasks(parent_task_id=task_id)
    initial_attempt = workflow.lane.execution_supervisor.get_task(child.task_id).attempt_id
    assert first.status == "error"
    assert first.data["changed_files"] == ["app.py"]
    receipts = ToolQueueStore(workflow.board.store.db).operation_receipts(child.task_id)
    assert any(row["tool_name"] == "read_file" and row["output_references"].get("result") for row in receipts)
    if external_edit:
        (gateway.root / "app.py").write_text("external edit\n")

    parent = workflow.board.get_task(task_id)
    state = parent.mode_workflow
    saved_progress = state["adaptive_continuation"]["native_adaptive_progress"]
    saved_progress.update(recovering=True, exhausted=True, recovery_cycles=3)
    workflow.board.update_task(task_id, mode_workflow=state)
    supervisor = workflow.lane.execution_supervisor

    def set_legacy_default_deadline(task):
        task.deadline_at = supervisor.clock() - timedelta(seconds=1)
        task.deadline_is_explicit = False

    for legacy_id in (task_id, child.task_id):
        supervisor.store.update_task(legacy_id, set_legacy_default_deadline)
    resumed = workflow.retry(task_id)
    assert resumed.status == "success", resumed.message
    assert all(supervisor.get_task(resumed_id).deadline_at is None for resumed_id in (task_id, child.task_id))
    assert resumed.data["changed_files"] == ([] if external_edit else ["app.py"])
    assert len(workflow.board.list_tasks(parent_task_id=task_id)) == 1
    assert resumed.data["verification"][0]["attempt_id"] != initial_attempt
    receipts = ToolQueueStore(workflow.board.store.db).operation_receipts(child.task_id)
    assert {row["tool_call_id"] for row in receipts if row["tool_name"] == "read_file"} == {
        "resume-1", "missing", "ordering-only",
    }
    assert [row["attempt_id"] for row in receipts if row["tool_name"] == "read_file"] == [initial_attempt] * 3


def test_adaptive_coding_continues_after_baseline_timeout(mode_gateway, monkeypatch):
    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
    from mana_agent.multi_agent.agents import tool_runner_agent

    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions()
    app = gateway.root / "app.py"
    snapshot = tool_runner_agent._snapshot
    expired = False

    def timeout_first_edit(root, arguments, limit, **kwargs):
        nonlocal expired
        if arguments.get("path") == "app.py" and not expired:
            expired = True
            raise TimeoutError("Baseline observation expired")
        return snapshot(root, arguments, limit, **kwargs)

    write = ("write_file", {"path": "app.py", "content": "fixed\n"})
    selections = iter([
        ("read", "read_file", {"path": "app.py"}),
        ("first-edit", *write),
        ("second-edit", *write),
        ("check", ISOLATED_CHECK_TOOL, {"argv": ["python", "app.py"]}),
        ("result", CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Fixed and checked."}),
    ])

    class Model:
        async def generate(self, messages, *, continuation):
            identity, tool, arguments = next(selections)
            if identity == "second-edit":
                outputs = {message.tool_call_id: json.loads(message.content)
                           for message in messages if message.role == "tool"}
                assert "Tool did not execute" in outputs["first-edit"]["error"]
                assert app.read_text() == "before\n"
            return SimpleNamespace(tool_calls=[{"id": identity, "name": tool, "args": arguments}])

    async def verify(root, command, *, task_id):
        assert (root / "app.py").read_text() == "fixed\n"
        return {"passed": True, "exit_code": 0, "output": "passed"}

    monkeypatch.setattr(tool_runner_agent, "_snapshot", timeout_first_edit)
    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_checkout_verification", verify)
    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Model(), programmatic_tool_calling_enabled=False))
    result = workflow.start("session", "Fix app.py", mode="debug", repair=True, workflow=workflow_choice(mode="debug"))

    assert result.status == "success", result.message
    assert result.data["goal_satisfied"] is True
    child, = workflow.board.list_tasks(parent_task_id=result.data["task_id"])
    supervisor = workflow.lane.execution_supervisor
    actions = supervisor.store.actions_for_task(child.task_id)
    assert {action.verification_state["operation_attempt_id"] for action in actions} == {"second-edit", "check"}
    assert supervisor.get_task(child.task_id).state is ExecutionState.COMPLETED


def test_adaptive_coding_explicit_deadline_stops_checkpointing_without_retry(mode_gateway, monkeypatch):
    from datetime import timedelta
    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.gateway.chat_gateway import AgentChatGateway

    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions()
    supervisor = workflow.lane.execution_supervisor
    now = utc_now()
    monkeypatch.setattr(supervisor, "clock", lambda: now)
    checkpoint = workflow.lane.checkpoint
    saved_checkpoints = []

    def checkpoint_at_deadline(task_id, *, boundary, **kwargs):
        nonlocal now
        if boundary != "adaptive_coding_tools":
            return checkpoint(task_id, boundary=boundary, **kwargs)
        if model.calls == 2:
            now = supervisor.get_task(task_id).deadline_at
        saved = checkpoint(task_id, boundary=boundary, **kwargs)
        saved_checkpoints.append((now, saved))
        return saved

    monkeypatch.setattr(workflow.lane, "checkpoint", checkpoint_at_deadline)
    actions = iter([
        ("write_file", {"path": "app.py", "content": "fixed\n"}),
        ("read_file", {"path": "app.py"}),
    ])

    class Model:
        calls = 0

        async def generate(self, messages, *, continuation):
            self.calls += 1
            tool, args = next(actions)
            return SimpleNamespace(tool_calls=[{"id": f"deadline-{self.calls}", "name": tool, "args": args}])

    model = Model()
    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=model, programmatic_tool_calling_enabled=False))
    workspace = gateway._workspaces.store.get_session("session")
    reservation = workflow.lane.reserve(
        normalized_intent="debug: Fix app.py", lane_id=LaneId.CODING, workflow_coordinator=True,
        session_id="session", workspace_id=workspace.workspace_id, repository_id=workspace.primary_repository_id,
    )

    def set_explicit_deadline(task):
        task.deadline_at = now + timedelta(seconds=15)
        task.deadline_is_explicit = True

    parent_id = reservation.execution.task_id
    supervisor.store.update_task(parent_id, set_explicit_deadline)
    workflow.lane.start(reservation)
    result = workflow.start("session", "Fix app.py", task_id=parent_id, mode="debug",
                            repair=True, workflow=workflow_choice(mode="debug"))

    assert result.status == "error"
    assert result.data["error_code"] == "DEADLINE_EXPIRED"
    assert "new task" in result.message
    assert result.data["changed_files"] == ["app.py"]
    turn = AgentChatGateway._mode_turn_result(result)
    assert turn.payload["status"] == "timed_out"
    assert turn.error_code == "DEADLINE_EXPIRED"
    assert turn.error_category == "deadline"
    assert (gateway.root / "app.py").read_text() == "fixed\n"
    task_id = result.data["task_id"]
    child, = workflow.board.list_tasks(parent_task_id=task_id)
    for expired_id in (task_id, child.task_id):
        durable = supervisor.get_task(expired_id)
        assert durable.state == ExecutionState.FAILED
        assert not durable.lease_token
        assert workflow.lane.inspect_task(expired_id).state == LaneTaskState.TIMED_OUT
    assert all(saved_at < now for saved_at, _ in saved_checkpoints)
    last_checkpoint_id = saved_checkpoints[-1][1]
    assert last_checkpoint_id and last_checkpoint_id == supervisor.get_task(child.task_id).checkpoint_id
    assert "/task resume" not in workflow.describe(workflow.board.get_task(task_id)).message
    retry = workflow.retry(task_id)
    assert retry.data["error_code"] == "DEADLINE_EXPIRED"
    assert "new task" in retry.message
    assert model.calls == 2


def test_adaptive_coding_rejects_unsupported_completion_and_read_only_write(mode_gateway):
    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL

    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions()
    finish = {"disposition": "complete", "summary": "Claimed completion."}
    selections = iter([(CODING_RESULT_TOOL, finish), ("write_file", {"path": "app.py", "content": "forbidden"}),
                       (CODING_RESULT_TOOL, finish)])

    class Model:
        calls = 0

        def with_tools(self, tools):
            assert "write_file" not in {tool["function"]["name"] for tool in tools}
            return self

        async def generate(self, messages, *, continuation):
            if self.calls:
                result = json.loads(messages[-1].content)
                assert result["error_code"] == ("CODING_RESULT_REJECTED" if self.calls == 1 else "TOOL_NOT_AUTHORIZED")
            tool, args = next(selections)
            self.calls += 1
            return SimpleNamespace(tool_calls=[{"id": f"denied-{self.calls}", "name": tool, "args": args}])

    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Model(), programmatic_tool_calling_enabled=False))
    result = workflow.start("session", "Diagnose app.py", mode="debug", workflow=workflow_choice(mode="debug", effect="read"))
    assert result.status == "error"
    assert "after correction" in result.message
    assert not result.data["goal_satisfied"]
    assert (gateway.root / "app.py").read_text() == "before\n"


@pytest.mark.parametrize("corrected", [True, False], ids=["repaired-chain", "still-disconnected"])
def test_adaptive_coding_corrects_runtime_wiring(mode_gateway, monkeypatch, corrected):
    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL

    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions()
    checks, accepted = [], []

    async def check(root, command, *, task_id):
        assert (root / "app.py").read_text() == "fixed\n"
        checks.append(task_id)
        return {"passed": True, "exit_code": 0, "output": "passed"}

    def accept_wiring(_task_id, state, plan):
        assert plan is None
        assert len(state["verification"]) == 1
        assert state["verification"][0]["source_versions"] == state["adaptive_file_versions"]
        accepted.append(state["runtime_wiring"])

    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_checkout_verification", check)
    monkeypatch.setattr(workflow, "_require_runtime_evidence", accept_wiring)

    def edge(source, target):
        return {"source": source, "target": target, "path": "app.py", "relation": "calls", "line": 1}

    finish = {"disposition": "complete", "summary": "Verified the change."}
    connected = {"reason": "Main calls the new handler.", "edges": [
        edge("main", "dispatch"), edge("dispatch", "handler"), edge("handler", "render"),
    ]}
    disconnected = {"reason": "The submitted report skipped intermediate links.", "edges": [
        edge("main", "dispatch"), edge("rejected_source_label", "other_path"), edge("handler", "render"),
    ]}
    selections = [
        ("write_file", {"path": "app.py", "content": "fixed\n"}),
        (ISOLATED_CHECK_TOOL, {"argv": ["python", "check.py"]}),
        (CODING_RESULT_TOOL, {**finish, "wiring": disconnected}),
        (CODING_RESULT_TOOL, {**finish, "wiring": connected if corrected else disconnected}),
    ]

    class Model:
        calls = 0

        def with_tools(self, tools):
            schema = next(tool["function"]["parameters"] for tool in tools
                          if tool["function"]["name"] == CODING_RESULT_TOOL)
            assert "Required for complete" in schema["properties"]["wiring"]["description"]
            edges = schema["$defs"]["RuntimeWiringEvidence"]["properties"]["edges"]
            assert "exactly match the source of the next edge" in edges["description"]
            return self

        async def generate(self, messages, *, continuation):
            if self.calls == 3:
                feedback = json.loads(next(message.content for message in reversed(messages) if message.role == "tool"))
                assert feedback["error_code"] == "CODING_RESULT_REJECTED"
                assert "wiring.edges" in feedback["error"]
                assert "1 → 2, 2 → 3" in feedback["error"]
                assert "input_value" not in feedback["error"] and "rejected_source_label" not in feedback["error"]
            name, args = selections[self.calls]
            self.calls += 1
            return SimpleNamespace(tool_calls=[{"id": f"wiring-{self.calls}", "name": name, "args": args}])

    model = Model()
    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=model, programmatic_tool_calling_enabled=False))
    result = workflow.start("session", "Add the default handler", mode="auto", repair=True,
                            runtime_capability_change=True, workflow=workflow_choice())

    assert model.calls == 4
    assert len(checks) == 1
    assert result.data["changed_files"] == ["app.py"]
    if corrected:
        assert result.status == "success", result.message
        assert accepted == [connected]
    else:
        assert result.status == "error"
        assert "after correction" in result.message and "1 → 2, 2 → 3" in result.message
        assert "input_value" not in result.message and "rejected_source_label" not in result.message
        assert not accepted and not result.data["goal_satisfied"]


def test_adaptive_coding_corrects_evidence_reference_and_reuses_the_read(mode_gateway):
    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL

    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions()
    gateway._autonomous_controller.config = AutonomousExecutionConfig(max_tool_calls=1, max_model_turns=1)

    class Model:
        step = 0

        async def generate(self, messages, *, continuation):
            self.step += 1
            if self.step == 1:
                name, args = "read_file", {"path": "app.py"}
            elif self.step == 2:
                first = json.loads(messages[-1].content)
                assert first["repository_evidence_refs"] == []
                assert first["file_evidence"][0]["path"] == "app.py"
                name, args = "evidence_read", {"path": "app.py"}
            elif self.step == 3:
                current = json.loads(messages[-1].content)
                assert current["ok"] and current["evidence"]["path"] == "app.py"
                name, args = "evidence_read", {"path": "app.py"}
            elif self.step == 4:
                assert json.loads(messages[-1].content)["evidence"]["status"] == "current"
                name, args = "read_file", {"path": "app.py"}
            else:
                duplicate = json.loads(messages[-1].content)
                assert duplicate["reused"] and "content" not in duplicate
                assert duplicate["repository_evidence_refs"] == []
                name, args = CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Observed the current value."}
            return SimpleNamespace(tool_calls=[{"id": f"evidence-{self.step}", "name": name, "args": args}])

    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Model(), max_tool_calls=1, programmatic_tool_calling_enabled=False))
    result = workflow.start("session", "Diagnose app.py", mode="debug",
                            workflow=workflow_choice(mode="debug", effect="read"))
    assert result.status == "success", result.message
    from mana_agent.coding.file_evidence import store_for
    saved = store_for(gateway.root).read("app.py")
    assert saved is not None and saved["status"] == "current"
    assert result.data["repository_observations"]["workflow_model_decisions"] == 5


@pytest.fixture
def mode_gateway(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "app.py").write_bytes(b"before\n")
    lane = LaneCoordinator(root)
    repository = lane.taskboard.store
    session = SimpleNamespace(workspace_id=repository.workspace_id, primary_repository_id=repository.repository_id)
    gateway = SimpleNamespace(
        root=root, _lane_coordinator=lane,
        _workspaces=SimpleNamespace(store=SimpleNamespace(get_session=lambda _: session)),
        _autonomous_controller=AutonomousExecutionController(
            config=AutonomousExecutionConfig(), supervisor=lane.execution_supervisor,
            taskboard=lane.taskboard,
        ),
        human_inbox_service=default_human_inbox_service(branch_controller=lane),
        _entry_router=SimpleNamespace(llm=None), _coding_agent=None,
        _event_sink=None, _append_session_message=lambda *a, **kw: None,
        _execution_registry=AgentRegistry(default_main_agent_id="main"),
    )
    workflow = ModeWorkflow(gateway)

    def resume(task_id, inbox_id, claim_id, _response):
        inbox = gateway.human_inbox_service
        item = inbox.repository.get(inbox_id)
        protected = inbox.repository.read_protected_context(item.protected_context_ref)
        if parent_id := protected.get("adaptive_coding_parent_task_id"):
            workflow.resume_adaptive_action(parent_id, item, claim_id)
        else:
            workflow.resume(task_id, item, protected, claim_id)

    lane.set_human_resume_dispatcher(resume)
    return gateway, workflow


def test_workflow_persistence_takes_supervisor_fence_before_state_lock(mode_gateway, monkeypatch):
    from contextlib import contextmanager
    from mana_agent.services.activity_context import ActivityContext, activity_scope

    _, workflow = mode_gateway
    supervisor = workflow.lane.execution_supervisor
    task = workflow.board.create_task(title="Parallel coding")
    store_lock = supervisor.store.locked
    state_lock = workflow._state_lock
    fenced = Event()

    @contextmanager
    def track_fence():
        with store_lock():
            outer = not fenced.is_set()
            fenced.set()
            try:
                yield
            finally:
                if outer:
                    fenced.clear()

    @contextmanager
    def check_order():
        assert fenced.is_set(), "A concurrent tool can hold the supervisor fence while waiting for state"
        with state_lock:
            yield

    monkeypatch.setattr(supervisor.store, "locked", track_fence)
    monkeypatch.setattr(workflow, "_state_lock", check_order())
    with activity_scope(ActivityContext("session", "turn", task_id=task.task_id, supervisor=supervisor)):
        workflow._persist(task.task_id, {"phase": "executing"})
    assert workflow.board.get_task(task.task_id).mode_workflow["phase"] == "executing"


@pytest.mark.parametrize("outcome", ["completed", "backend_error", "outside_scope"])
def test_external_debug_dispatches_read_only_inspection_without_native_fallback(mode_gateway, monkeypatch, outcome):
    gateway, workflow = mode_gateway
    (gateway.root / "helper.py").write_text("second source\n")
    model = Decisions(inspection("app.py"), inspection("helper.py"), {
        "action": "diagnose", "reason": "The checked source explains the behavior",
        "root_cause": "The handler reads the second source", "cause_evidence": ["evidence-2"],
    })
    calls = []

    def inspect_with_codex(_prompt, **kwargs):
        calls.append(kwargs)
        assignment = kwargs["repository_investigation"]
        assert kwargs["execution_mode"] == "read_only"
        assert kwargs["gateway_task_id"] == assignment["task_id"]
        assert kwargs["turn_id"] == assignment["decision_id"]
        assert assignment["backend"] == "external"
        if outcome == "backend_error":
            return {"status": "failed", "errors": ["Codex unavailable"]}
        path = "helper.py" if outcome == "outside_scope" else assignment["allowed_scope"][0]
        return {"status": "completed", "investigation_result": codex_inspection_report(path)}

    gateway._coding_agent = SimpleNamespace(active_engine_mode="external", generate=inspect_with_codex)
    monkeypatch.setattr(PlanService, "inspect", lambda *_: pytest.fail("Native inspection would bypass Codex"))
    result = workflow.start("session", "Explain the handler's current behavior", mode="debug", llm=model,
                            workflow=workflow_choice(mode="debug", effect="read"))

    task = workflow.board.get_task(result.data["task_id"])
    assert task.mode_workflow["inspection_backend"] == "external"
    if outcome == "completed":
        assert result.status == "success", result.message
        assert len(calls) == 2
        assert calls[0]["turn_id"] != calls[1]["turn_id"]
        assert [row["result"]["path"] for row in task.mode_workflow["evidence"]] == ["app.py", "helper.py"]
    else:
        assert task.mode_workflow["phase"] == "blocked"
        assert len(calls) == 1
        assert not task.mode_workflow["evidence"]
        assert ("Codex unavailable" if outcome == "backend_error" else "outside the selected inspection scope") in result.message
    assert not workflow.board.list_tasks(parent_task_id=task.task_id)
    assert (gateway.root / "app.py").read_bytes() == b"before\n"


@pytest.mark.parametrize("backend", ["internal", "external"])
@pytest.mark.parametrize("initial_evidence", ["none", "inspect", "investigate"])
def test_auto_records_internal_plan_before_applying_and_verifying(mode_gateway, monkeypatch, backend, initial_evidence):
    gateway, workflow = mode_gateway
    investigate = initial_evidence == "investigate"
    inspect = initial_evidence == "inspect"
    if not investigate:
        budget = 4 if inspect else 3
        if inspect and backend == "external":
            budget += 1
        gateway._autonomous_controller.config = AutonomousExecutionConfig(max_model_turns=budget, max_tool_calls=budget)
    initial = {"none": [], "inspect": [inspection("app.py")],
               "investigate": [investigation("app.py", paths=["app.py"])]}
    gateway._entry_router.llm = Decisions(*initial[initial_evidence],
                                        draft(), {"disposition": "in_scope", "reason": "Only app.py differs"})

    def propose(_prompt, **kwargs):
        task = next(row for row in workflow.board.list_tasks() if row.mode_workflow.get("mode") == "auto")
        if kwargs.get("repository_investigation"):
            assert backend == "external"
            assert task.mode_workflow["phase"] == "active"
            assert kwargs["execution_mode"] == "read_only"
            assert kwargs["gateway_task_id"] == task.task_id
            return {"status": "completed", "investigation_result": codex_inspection_report("app.py")}
        assert task.mode_workflow["plan"]["draft"]["steps"][0]["step_id"] == "fix"
        assert task.mode_workflow["phase"] == "executing"
        assert task.owning_lane == "coding"
        if not inspect:
            assert bool(task.mode_workflow.get("evidence")) is investigate
        assert not any(child.task_kind == "investigation"
                       for child in workflow.board.list_tasks(parent_task_id=task.task_id))
        assert kwargs["execution_mode"] == "read_only"
        assert (Path(kwargs["coding_mode_root"]) / "app.py").read_text() == "before\n"
        assert kwargs["execution_mode"] == "read_only"
        assert (gateway.root / "app.py").read_text() == "before\n"
        patch = "*** Begin Patch\n*** Update File: app.py\n@@\n-before\n+after\n*** End Patch"
        return {"status": "completed", "output": json.dumps({"patch": patch})}

    async def verify(root, command, **kwargs):
        assert (root / "app.py").read_text() == "after\n"
        return {"passed": True, "exit_code": 0, "output": "focused check passed"}

    gateway._coding_agent = SimpleNamespace(generate=propose, active_engine_mode=backend)
    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_isolated_verification", verify)
    from mana_agent.approval.models import ApprovalMode
    from mana_agent.approval.policy import set_approval_mode

    set_approval_mode(ApprovalMode.FULL_ACCESS)
    result = workflow.start("session", "Add the handler behavior", mode="auto", repair=True,
                            workflow=workflow_choice(), source_message_ids=("user-1",))
    assert result.status == "success", result.message
    assert result.data["verification"][0]["passed"]
    assert result.message == "Changed `app.py`. All required verification checks passed."
    assert result.data["repository_observations"]["findings"] == "The handler returns the wrong value."
    task = workflow.board.get_task(result.data["task_id"])
    if investigate:
        from mana_agent.coding.file_evidence import store_for

        observed = task.mode_workflow["evidence"][0]
        assert observed["id"] == "evidence-1" and observed["result"]["path"] == "app.py"
        saved = store_for(gateway.root).read("app.py")
        assert saved is not None and saved["status"] == "current"
    else:
        assert len(task.mode_workflow["evidence"]) == int(inspect)
        assert result.data["repository_observations"]["workflow_model_decisions"] == budget
        draft_input = gateway._entry_router.llm.inputs[int(inspect)]
        assert "draft" in draft_input["allowed_actions"]
        assert draft_input["remaining_inspections"] == 0
        assert "reserved for patching and verification" in draft_input["inspection_stop"]
    assert task.mode_workflow["approved_digest"] == ""
    assert not task.mode_workflow.get("inbox_id")


@pytest.mark.parametrize("case", ["corrected", "malformed", "out_of_scope", "model_budget", "tool_budget"])
def test_realtime_patch_format_correction_is_bounded(mode_gateway, monkeypatch, case):
    import mana_agent.gateway.mode_workflow as mode_module
    from mana_agent.approval.policy import set_approval_mode

    gateway, workflow = mode_gateway
    set_approval_mode("full_access")
    gateway._autonomous_controller.config = AutonomousExecutionConfig(
        max_model_turns=3 if case == "model_budget" else 4,
        max_tool_calls=3 if case == "tool_budget" else 4,
    )
    decisions = Decisions(draft(), {"disposition": "in_scope", "reason": "Only app.py differs"})
    gateway._entry_router.llm = decisions
    valid = "*** Begin Patch\n*** Update File: app.py\n@@\n-before\n+after\n*** End Patch"
    malformed = valid + "\n@@\n+unexpected\n*** End Patch"
    replacement = {
        "corrected": valid,
        "malformed": malformed,
        "out_of_scope": valid.replace("app.py", "other.py"),
    }.get(case)
    proposals = []
    original_apply = mode_module.safe_apply_patch
    writes = []
    checks = []

    def propose(prompt, **kwargs):
        assert (gateway.root / "app.py").read_text() == "before\n"
        assert kwargs["execution_mode"] == "read_only"
        assert kwargs["coding_mode_files"] == ["app.py"]
        if proposals:
            assert len(proposals) == 1 and replacement is not None
            assert kwargs["gateway_task_id"] == proposals[0]["gateway_task_id"]
            assert kwargs["turn_id"] != proposals[0]["turn_id"]
            assert kwargs["execution_runtime"]["remaining_model_turns"] == 1
            assert kwargs["execution_runtime"]["remaining_tool_calls"] == 0
            assert "premature *** End Patch at patch line 6" in prompt
        patch = replacement if proposals else malformed
        proposals.append(kwargs)
        return {"status": "completed", "output": json.dumps({"patch": patch})}

    def observe_apply(**kwargs):
        if not kwargs.get("check_only"):
            writes.append(kwargs["patch"])
        return original_apply(**kwargs)

    async def verify(root, command, **kwargs):
        assert (root / "app.py").read_text() == "after\n"
        checks.append(command.argv)
        return {"passed": True, "exit_code": 0, "output": "focused check passed"}

    gateway._coding_agent = SimpleNamespace(generate=propose, active_engine_mode="internal")
    monkeypatch.setattr(mode_module, "safe_apply_patch", observe_apply)
    monkeypatch.setattr(mode_module, "run_isolated_verification", verify)
    result = workflow.start("session", "Add the handler behavior", mode="auto", repair=True,
                            workflow=workflow_choice())

    reviewed = [entry["patch"] for entry in decisions.inputs if "patch" in entry]
    assert len(proposals) == (1 if replacement is None else 2)
    if case == "corrected":
        assert result.status == "success", result.message
        assert reviewed == writes == [valid]
        assert checks == [("python", "app.py")]
        assert result.data["repository_observations"]["workflow_model_decisions"] == 4
        assert result.data["repository_observations"]["workflow_tool_operations"] == 4
    else:
        assert result.data["phase"] == "blocked", result.message
        assert not reviewed and not writes and not checks
        assert (gateway.root / "app.py").read_text() == "before\n"
        assert not (gateway.root / "other.py").exists()
        if case == "out_of_scope":
            assert "outside step fix" in result.message
        else:
            assert "premature *** End Patch at patch line 6" in result.message
            assert "patch_context_not_found" not in result.message
            assert ("workflow budget" if replacement is None else "Patch correction failed") in result.message


def test_verification_history_is_reopened_with_checkout_versions(mode_gateway, monkeypatch):
    from mana_agent.approval.policy import set_approval_mode
    from mana_agent.human_inbox.models import canonical_digest
    from mana_agent.services.coding_memory_service import CodingMemoryService

    gateway, workflow = mode_gateway
    gateway.config = SimpleNamespace(coding_memory=True)
    set_approval_mode("full_access")
    gateway._entry_router.llm = Decisions(draft(), {"disposition": "in_scope", "reason": "Only app.py changes"})
    patch = "*** Begin Patch\n*** Update File: app.py\n@@\n-before\n+after\n*** End Patch"
    gateway._coding_agent = SimpleNamespace(
        generate=lambda *_args, **_kwargs: {"status": "completed", "output": json.dumps({"patch": patch})},
    )

    async def verify(*_args, **_kwargs):
        return {"passed": True, "exit_code": 0, "output": "observed check"}

    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_isolated_verification", verify)
    result = workflow.start("session", "Verify the named entrypoint", mode="auto", repair=True,
                            workflow=workflow_choice())
    assert result.status == "success", result.message
    task = workflow.board.get_task(result.data["task_id"])
    history = CodingMemoryService(project_root=gateway.root, session_id="session")
    flow_id = canonical_digest([task.workspace_id, task.primary_repository_id, str(gateway.root), task.task_id])
    with history._connect() as connection:
        rows = connection.execute("SELECT results_json FROM coding_flow_verification_results WHERE flow_id=?",
                                  (flow_id,)).fetchall()
    receipt, = [json.loads(row["results_json"]) for row in rows]
    assert receipt["checkout"] == task.mode_workflow["plan"]["base_checkout"]
    assert receipt["operation_id"] == result.data["verification"][0]["operation_id"]
    assert receipt["source_versions"] == {"app.py": workflow._file_digest(gateway.root, "app.py")}
    assert history.get_active_flow_id() != flow_id


def test_auto_switches_to_debug_on_the_same_task_with_observed_evidence(mode_gateway):
    gateway, workflow = mode_gateway

    class Reassessment(Decisions):
        def decide_sync(self, messages, schema):
            payload = super().decide_sync(messages, schema)
            if payload["decision"]["action"] == "switch_workflow":
                payload["decision"]["task_id"] = self.inputs[-1]["task_id"]
            return payload

    gateway._entry_router.llm = Reassessment(
        inspection("app.py"),
        {"action": "switch_workflow", "reason": "The handler exists but is broken", "mode": "debug",
         "evidence_ids": ["evidence-1"], "task_id": "filled from request"},
        {"action": "block", "reason": "The repair needs an unavailable dependency"},
    )
    result = workflow.start("session", "Add the handler behavior", mode="auto", repair=True,
                            workflow=workflow_choice(), source_message_ids=("user-1",))
    assert result.status == "error"
    assert result.data["mode"] == "auto"
    assert result.data["strategy"] == "debug"
    inputs = gateway._entry_router.llm.inputs
    assert {item["task_id"] for item in inputs} == {result.data["task_id"]}
    assert inputs[-1]["evidence"] == inputs[-2]["evidence"]
    assert inputs[-1]["user_mode"] == "auto"
    assert inputs[-1]["mode"] == "debug"
    assert (gateway.root / "app.py").read_text() == "before\n"


@pytest.mark.parametrize("case,code", [
    ("wrong_task", "mode_task_identity"),
    ("unknown_switch_citation", "mode_unknown_evidence_reference"),
    ("unoffered_action", "mode_action_unavailable"),
    ("unauthorized_repair", "mode_repair_unauthorized"),
    ("missing_repair_check", "mode_passing_check"),
    ("missing_recheck", "mode_required_recheck"),
    ("old_evidence_revision", "mode_unknown_evidence_reference"),
    ("wrong_checkpoint", "mode_resume_checkpoint"),
    ("unsatisfied_checkpoint", "mode_resume_evidence"),
])
def test_mode_decision_rejects_invalid_handoff_in_schema(case, code):
    from dataclasses import replace
    from pydantic import ValidationError
    from mana_agent.agent.plan_service import InvestigationScope, ModeDecision, ModeDecisionContext
    from mana_agent.repository_evidence.models import EvidenceRef

    board_id = "repo_ev_" + "a" * 32
    workflow = ModeDecisionContext(
        task_id="active", strategy="debug", repair_authorized=True,
        allowed_actions=frozenset({"switch_workflow", "repair", "use_evidence", "resume_implementation"}),
        current_evidence_refs=(EvidenceRef(evidence_id=board_id, revision=2),),
        waiting_task_id="waiting", checkpoint_id="checkpoint-current", resume_ready=True,
    )
    if case in {"wrong_task", "unknown_switch_citation"}:
        decision = {"action": "switch_workflow", "reason": "New source evidence", "mode": "auto",
                    "task_id": "unrelated" if case == "wrong_task" else "active",
                    "evidence_ids": ["evidence-9" if case == "unknown_switch_citation" else "evidence-1"]}
    elif case == "unoffered_action":
        decision = draft()
    elif case in {"unauthorized_repair", "missing_repair_check", "missing_recheck"}:
        decision = draft()
        decision.update(action="repair", root_cause="Old handler value", cause_evidence=["evidence-1"])
        if case == "unauthorized_repair":
            workflow = replace(workflow, repair_authorized=False)
        elif case == "missing_repair_check":
            decision["draft"]["steps"].pop()
        else:
            workflow = replace(workflow, repair_limits={"app.py": ["update"]}, required_recheck={"argv": ["check"]})
    elif case == "old_evidence_revision":
        decision = {"action": "use_evidence", "reason": "Use the source", "evidence": [
            {"evidence_id": board_id, "revision": 1},
        ]}
    else:
        decision = {"action": "resume_implementation", "reason": "Continue the assigned step", "recovery": {
            "decision_id": "resume", "task_id": "waiting", "action": "resume_checkpoint", "reason": "Continue",
            "resume_checkpoint_id": "checkpoint-old" if case == "wrong_checkpoint" else "checkpoint-current",
            "safe_to_continue": True,
        }}
        if case == "unsatisfied_checkpoint":
            workflow = replace(workflow, resume_ready=False)

    with pytest.raises(ValidationError) as rejected:
        ModeDecision.model_validate({"decision": decision}, context={
            "mode_decision_context": workflow, "investigation_scope": InvestigationScope({"evidence-1": 1}),
        })
    assert rejected.value.errors(include_input=False)[0]["type"] == code


def test_auto_corrects_investigation_recovery_after_direct_inspection(mode_gateway, monkeypatch):
    from mana_agent.llm.capabilities import ModelProfile, observation
    from mana_agent.llm.engine import NativeLLMEngine
    from mana_agent.llm.messages import ToolCall

    gateway, workflow = mode_gateway
    proposed = draft()
    proposed["draft"]["steps"][0]["changes"] = [{"path": "app.py", "operations": ["update"]}]
    invalid = investigation("app.py", paths=["app.py"], recovery={
        "decision_id": "recover", "task_id": "evidence-1", "action": "resume_checkpoint",
        "reason": "Use the observation", "resume_checkpoint_id": "evidence-1", "safe_to_continue": True,
    })
    actions = iter([inspection("app.py"), invalid, proposed])
    requests = []

    class Adapter:
        async def generate(self, request):
            requests.append(request)
            return ModelResponse(tool_calls=[ToolCall(
                id=f"decision-{len(requests)}", name="record_decision", args={"decision": next(actions)},
            )])

    profile = ModelProfile(provider="openrouter", model_id="anthropic/claude-haiku-5.5", facts={
        name: observation(value, source="provider", confidence=1) for name, value in {
            "tool_calling": True, "input_text": True, "output_text": True, "native_structured_output": True,
            "context_window": 65536, "max_output_tokens": 1024,
        }.items()
    })
    model = NativeLLMEngine(provider=profile.provider, model=profile.model_id, api_key="fixture",
                            base_url="https://example.invalid", endpoint="anthropic_messages", adapter=Adapter())
    monkeypatch.setattr(model, "profile", lambda *_a, **_kw: profile)
    gateway._entry_router.llm = model
    gateway._coding_agent = SimpleNamespace(for_assignment=lambda **_: pytest.fail("Recovery must not reach the worker"))
    result = workflow.start("session", "Plan a focused change to the handler", mode="auto", repair=True,
                            no_code=True, workflow=workflow_choice())

    assert result.status == "success", result.message
    assert len(requests) == 3
    assert requests[1].tools == requests[2].tools
    context = json.loads(requests[1].messages[1].content)
    assert context["saved_investigation"] is None
    assert context["evidence_levels"] == {"evidence-1": 1}
    assert "No saved investigation is available to recover" in requests[2].messages[-1].content
    task_id = result.data["task_id"]
    assert workflow.board.get_task(task_id).mode_workflow["plan"]["draft"]["steps"][0]["step_id"] == "fix"
    assert workflow.board.list_tasks(parent_task_id=task_id) == []


def test_auto_uses_the_required_worktree_and_preserves_dirty_primary_checkout(mode_gateway, monkeypatch):
    gateway, workflow = mode_gateway
    from mana_agent.approval.models import ApprovalMode
    from mana_agent.approval.policy import set_approval_mode

    subprocess.run(["git", "init", "-q"], cwd=gateway.root, check=True)
    subprocess.run(["git", "add", "app.py"], cwd=gateway.root, check=True)
    subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    "commit", "-qm", "Fixture"], cwd=gateway.root, check=True)
    source = gateway.root / "app.py"
    source.write_text("uncommitted user work\n")
    gateway._entry_router.llm = Decisions(
        inspection("app.py"),
        draft(), {"disposition": "in_scope", "reason": "Only app.py differs"},
    )

    def propose(_prompt, **kwargs):
        if assignment := kwargs.get("repository_investigation"):
            assert kwargs["execution_mode"] == "read_only"
            root = Path(assignment["source_view"])
            assert root != gateway.root
            assert (root / "app.py").read_text() == "before\n"
            return {"status": "completed", "investigation_result": codex_inspection_report("app.py")}
        worktree = Path(kwargs["coding_mode_root"])
        assert worktree != gateway.root
        assert (worktree / "app.py").read_text() == "before\n"
        patch = "*** Begin Patch\n*** Update File: app.py\n@@\n-before\n+after\n*** End Patch"
        return {"status": "completed", "output": json.dumps({"patch": patch})}

    async def verify(root, command, **kwargs):
        assert root != gateway.root
        assert (root / "app.py").read_text() == "after\n"
        return {"passed": True, "exit_code": 0, "output": "verified in worktree"}

    gateway._coding_agent = SimpleNamespace(
        generate=propose, active_engine_mode="external",
        codex_settings=SimpleNamespace(worktree_isolation=True),
    )
    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_isolated_verification", verify)
    set_approval_mode(ApprovalMode.FULL_ACCESS)
    result = workflow.start("session", "Add the handler behavior", mode="auto", repair=True,
                            workflow=workflow_choice(), source_message_ids=("user-1",))
    assert result.status == "success", result.message
    assert "Verified in worktree" in result.message
    assert source.read_text() == "uncommitted user work\n"


def test_auto_repairs_failed_verification_without_repeating_completed_patch(mode_gateway, monkeypatch):
    gateway, workflow = mode_gateway
    from mana_agent.approval.models import ApprovalMode
    from mana_agent.approval.policy import set_approval_mode

    second = draft()
    second["draft"]["steps"][0]["step_id"] = "repair"
    second["draft"]["steps"][1]["depends_on"] = ["repair"]
    review = {"disposition": "in_scope", "reason": "Only app.py changes"}
    third = draft()
    third["draft"]["steps"][0]["step_id"] = "repair_again"
    third["draft"]["steps"][1]["depends_on"] = ["repair_again"]
    third.update(action="repair", root_cause="The revised handler still returns a wrong value",
                 cause_evidence=["evidence-2"])
    model = Decisions(draft(), review, second, review, third, review)
    gateway._entry_router.llm = model
    writes = []

    def propose(_prompt, **kwargs):
        prior = (gateway.root / "app.py").read_text().strip()
        new = {"before": "after", "after": "partially repaired", "partially repaired": "repaired"}[prior]
        writes.append((prior, new))
        patch = f"*** Begin Patch\n*** Update File: app.py\n@@\n-{prior}\n+{new}\n*** End Patch"
        return {"status": "completed", "output": json.dumps({"patch": patch})}

    async def verify(root, command, **kwargs):
        state = (root / "app.py").read_text().strip()
        passed = state == "repaired"
        return {"passed": passed, "exit_code": 0 if passed else 1, "output": f"handler behavior: {state}"}

    gateway._coding_agent = SimpleNamespace(generate=propose, active_engine_mode="internal")
    set_approval_mode(ApprovalMode.FULL_ACCESS)
    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_isolated_verification", verify)
    result = workflow.start("session", "Add the handler behavior", mode="auto", repair=True,
                            workflow=workflow_choice(), source_message_ids=("user-1",))
    assert result.status == "success", result.message
    assert writes == [("before", "after"), ("after", "partially repaired"), ("partially repaired", "repaired")]
    assert [row["passed"] for row in result.data["verification"]] == [False, False, True]
    assert len({row["operation_id"] for row in result.data["verification"]}) == 3
    assert all(row["argv"] == ["python", "app.py"] and row["attempt_id"] for row in result.data["verification"])
    assert len({row["task_id"] for row in model.inputs if "task_id" in row}) == 1
    assert [item["verification_failure"]["result"]["exit_code"] for item in model.inputs
            if item.get("verification_failure")] == [1, 1]


def test_equivalent_evidence_queries_stop_without_using_the_tool_budget(mode_gateway):
    gateway, workflow = mode_gateway
    gateway._autonomous_controller.config = AutonomousExecutionConfig(max_no_progress_cycles=2)
    query = {"action": "query_evidence", "reason": "Find saved handler behavior", "query": {"paths": ["app.py"]}}
    model = Decisions(query, {**query, "reason": "Look for the handler result"}, query)
    gateway._entry_router.llm = model
    result = workflow.start("session", "Add the handler behavior", mode="auto", repair=True,
                            workflow=workflow_choice())
    assert result.status == "error"
    assert "Repeated evidence queries" in result.message
    assert result.data["repository_observations"]["workflow_model_decisions"] == 3
    assert result.data["repository_observations"]["workflow_tool_operations"] == 0
    assert "no new current knowledge" in model.inputs[-1]["evidence_discovery_stop"]


def test_repeated_verification_failure_retains_patches_and_blocks_completion(mode_gateway, monkeypatch):
    from mana_agent.approval.policy import set_approval_mode

    gateway, workflow = mode_gateway
    set_approval_mode("full_access")
    gateway._autonomous_controller.config = AutonomousExecutionConfig(max_no_progress_cycles=2)
    review = {"disposition": "in_scope", "reason": "Only app.py changes"}
    repair = draft()
    repair["draft"]["steps"][0]["step_id"] = "retry_handler"
    repair["draft"]["steps"][1]["depends_on"] = ["retry_handler"]
    gateway._entry_router.llm = Decisions(draft(), review, repair, review)
    patches = iter([("before", "after"), ("after", "repaired")])

    def propose(*_args, **_kwargs):
        before, after = next(patches)
        patch = f"*** Begin Patch\n*** Update File: app.py\n@@\n-{before}\n+{after}\n*** End Patch"
        return {"status": "completed", "output": json.dumps({"patch": patch})}

    async def verify(*_args, **_kwargs):
        return {"passed": False, "exit_code": 1, "output": "same failing assertion"}

    gateway._coding_agent = SimpleNamespace(generate=propose, active_engine_mode="internal")
    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_isolated_verification", verify)
    result = workflow.start("session", "Fix the handler", mode="auto", repair=True, workflow=workflow_choice())
    assert result.status == "error"
    assert "same verification failure recurred" in result.message
    assert len(result.data["verification"]) == 2
    assert not result.data["goal_satisfied"]
    assert (gateway.root / "app.py").read_text() == "repaired\n"
    assert workflow.board.get_task(result.data["task_id"]).mode_workflow["plan"]


def test_implementation_resumes_exact_step_after_reusing_evidence_from_another_session(mode_gateway, monkeypatch):
    from mana_agent.approval.policy import set_approval_mode
    from mana_agent.multi_agent.taskboard.taskboard import TaskBoard
    from mana_agent.repository_evidence.models import EvidenceQuery

    gateway, workflow = mode_gateway
    (gateway.root / "config.py").write_text("ENABLED = True\n")
    (gateway.root / "other.py").write_text("before\n")
    set_approval_mode("full_access")
    gateway._entry_router.llm = Decisions(inspection("config.py"), {
        "action": "diagnose", "reason": "Read the named option", "root_cause": "The option is enabled",
        "cause_evidence": ["evidence-1"],
    })
    seed = workflow.start("old-session", "Read the named option", mode="debug",
                          workflow=workflow_choice(mode="debug", effect="read"))
    assert seed.status == "success", seed.message
    reopened = TaskBoard(gateway.root)
    from mana_agent.coding.file_evidence import store_for
    from mana_agent.repository_evidence.models import EvidenceProvenance, EvidenceRecord, EvidenceSource
    from mana_agent.repository_evidence.observations import read_source
    saved = store_for(gateway.root).read("config.py")
    assert saved is not None and saved["status"] == "current"
    source = EvidenceSource.model_validate(read_source(gateway.root, "config.py")["source_evidence"])
    knowledge = reopened.evidence_board(root=gateway.root)
    record = EvidenceRecord(
        evidence_id="file-config", revision=1, workspace_id=knowledge.db.workspace_id,
        repository_id=knowledge.repository_id, source_view=str(gateway.root), category="code_behavior",
        statement="Read the named option", classification="observed", validation="supported",
        freshness="current", confidence=1, sources=(source,), observation={"tool": "read_file"},
        provenance=EvidenceProvenance(task_id="seed", attempt_id="seed", attempt_generation=1,
            decision_id="seed", invocation_id="seed", agent_id="coding", backend="internal",
            result_digest=source.sha256),
    )
    encoded = json.dumps(record.model_dump(mode="json"), ensure_ascii=False, sort_keys=True)
    with knowledge.db.transaction() as conn:
        conn.execute("INSERT INTO repository_evidence VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (record.evidence_id, 1, record.repository_id, record.source_view, record.category,
                      record.classification, record.validation, record.freshness, encoded))
        conn.execute("INSERT INTO evidence_sources VALUES (?, ?, ?, ?, ?, ?)",
                     (record.evidence_id, 1, record.repository_id, source.path, source.symbol, source.sha256))
    ref = {"evidence_id": "file-config", "revision": 1}

    proposed_steps = draft()
    proposed_steps["draft"]["steps"].insert(1, {
        "step_id": "consumer", "instruction": "Update consumer", "depends_on": ["fix"],
        "changes": {"other.py": ["update"]}, "acceptance_criteria": ["Consumer handles the option"],
    })
    proposed_steps["draft"]["steps"][-1]["depends_on"] = ["consumer"]
    review = {"disposition": "in_scope", "reason": "Matches the scoped change"}
    proposed = []
    gap_task_id = ""
    continuation = {"executed_operations": [{"tool": "read_file", "call_id": "before-wait"}]}

    class AdaptiveDecisions(Decisions):
        def decide_sync(self, messages, schema):
            response = super().decide_sync(messages, schema)
            selected = response.get("decision", {})
            if selected.get("action") == "resume_implementation":
                assert self.inputs[-1]["completed_step_ids"] == ["fix"]
                assert self.inputs[-1]["pending_repository_evidence"]["task_id"] == gap_task_id
                saved_task = workflow.lane.execution_supervisor.get_task(gap_task_id)
                assert saved_task.checkpoint_id == self.inputs[-1]["pending_coding_checkpoint_id"]
                checkpoint = workflow.lane.execution_supervisor.store.get_checkpoint(saved_task.checkpoint_id)
                assert checkpoint.resume_payload["continuation"] == continuation
                selected["recovery"] = {
                    "decision_id": "resume-consumer", "task_id": gap_task_id, "action": "resume_checkpoint",
                    "retry_category": "model", "reason": "The exact requirement is satisfied",
                    "resume_checkpoint_id": saved_task.checkpoint_id,
                    "same_task_retry_authorized": True, "safe_to_continue": True,
                }
            return response

    gateway._entry_router.llm = AdaptiveDecisions(
        proposed_steps, review,
        {"action": "query_evidence", "reason": "Find the observed option", "query": {"paths": ["config.py"]}},
        {"action": "use_evidence", "reason": "Reuse the observed option", "evidence": [ref], "requirement_id": "option"},
        {"action": "resume_implementation", "reason": "The exact requirement is satisfied"}, review,
    )

    def propose(_prompt, *, gateway_task_id, coding_mode_files, coding_resume_context, **kwargs):
        nonlocal gap_task_id
        path, = coding_mode_files
        proposed.append((gateway_task_id, path))
        if path == "other.py" and not gap_task_id:
            assert (gateway.root / "app.py").read_text() == "after\n"
            gap_task_id = gateway_task_id
            return {"status": "waiting", "continuation_context": continuation, "missing_evidence": [{
                "task_id": gap_task_id, "reason": "Need the configuration option",
                "requirement": {"requirement_id": "option", "objective": "Read the option",
                                "paths": ["config.py"], "acceptance_criteria": ["Current config is observed"]},
            }]}
        if path == "other.py":
            assert coding_resume_context == continuation
            assert gateway_task_id == gap_task_id
            assert ref in workflow.board.get_task(gateway_task_id).evidence_refs
        patch = f"*** Begin Patch\n*** Update File: {path}\n@@\n-before\n+after\n*** End Patch"
        return {"status": "completed", "output": json.dumps({"patch": patch})}

    async def verify(*_args, **_kwargs):
        assert (gateway.root / "other.py").read_text() == "after\n"
        return {"passed": True, "exit_code": 0, "output": "Both changes verified"}

    monkeypatch.setattr("mana_agent.agent.plan_service.PlanService.inspect",
                        lambda *_args: pytest.fail("Current evidence should not require a new inspection"))
    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_isolated_verification", verify)
    gateway._coding_agent = SimpleNamespace(generate=propose, active_engine_mode="internal")
    result = workflow.start("new-session", "Implement handler and consumer", mode="auto", repair=True,
                            workflow=workflow_choice())
    assert result.status == "success", result.message
    assert [path for _, path in proposed] == ["app.py", "other.py", "other.py"]
    children = workflow.board.list_tasks(parent_task_id=result.data["task_id"])
    assert [child.task_kind for child in children] == ["implementation", "implementation"]
    assert result.data["repository_observations"]["evidence_accounting"]["reused_evidence"] == 1


def test_optional_scoped_investigation_does_not_block_implementation(mode_gateway, monkeypatch):
    from mana_agent.approval.policy import set_approval_mode

    gateway, workflow = mode_gateway
    set_approval_mode("full_access")
    gateway._entry_router.llm = Decisions(
        investigation("optional.py", paths=["optional.py"]), draft(),
        {"disposition": "in_scope", "reason": "Only app.py changes"},
    )

    def propose(_prompt, **kwargs):
        assert not kwargs.get("repository_investigation")
        patch = "*** Begin Patch\n*** Update File: app.py\n@@\n-before\n+after\n*** End Patch"
        return {"status": "completed", "output": json.dumps({"patch": patch})}

    async def verify(*_args, **_kwargs):
        return {"passed": True, "exit_code": 0, "output": "Independent check passed"}

    gateway._coding_agent = SimpleNamespace(active_engine_mode="internal", generate=propose)
    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_isolated_verification", verify)
    result = workflow.start("session", "Add the handler behavior", mode="auto", repair=True,
                            workflow=workflow_choice())
    assert result.status == "success", result.message
    assert result.data["verification"][-1]["passed"]
    assert (gateway.root / "app.py").read_text() == "after\n"
    assert all(child.task_kind != "investigation" for child in workflow.board.list_tasks(
        parent_task_id=result.data["task_id"],
    ))


def test_draft_waits_for_exact_approval_and_executes_ordered_steps(mode_gateway, monkeypatch):
    from mana_agent.services.activity_context import ActivityContext, activity_scope
    from mana_agent.services.execution_event_hub import get_execution_event_hub

    gateway, workflow = mode_gateway
    events = []
    (gateway.root / "untouched.txt").write_text("user work")
    decisions = Decisions(draft(), {"disposition": "in_scope", "reason": "Only the handler changed"})
    gateway._entry_router.llm = decisions

    class Coding:
        def generate(self, _prompt, **kwargs):
            assert kwargs["execution_mode"] == "read_only"
            assert kwargs["coding_mode_files"] == ["app.py"]
            assert kwargs["coding_mode_proposal"]
            events.append("fix")
            patch = "*** Begin Patch\n*** Update File: app.py\n@@\n-before\n+after\n*** End Patch"
            return {"status": "completed", "output": json.dumps({"patch": patch})}

    gateway._coding_agent = Coding()

    async def verify(root, command, **kwargs):
        assert (root / "app.py").read_text() == "after\n"
        assert command.argv == ("python", "app.py")
        events.append("verify")
        return {"passed": True, "exit_code": 0, "output": "passed"}

    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_isolated_verification", verify)
    from mana_agent.approval.policy import set_approval_mode
    from mana_agent.approval.models import ApprovalMode

    set_approval_mode(ApprovalMode.FULL_ACCESS)
    repository_id = workflow.board.store.repository_id
    with activity_scope(ActivityContext(
        conversation_id="session", execution_id="plan-request-turn", repository_id=repository_id,
    )):
        result = workflow.start("session", "Fix the handler", save=False)
    assert result.status == "input_required", result.message
    assert result.data["phase"] == "awaiting_approval"
    assert not events and (gateway.root / "app.py").read_text() == "before\n"
    key = result.data["inbox_id"]
    with pytest.raises(PermissionError):
        workflow.respond("other-session", key, ResponseOperation.APPROVE, frontend="cli")
    workflow.respond("session", key, ResponseOperation.APPROVE, frontend="cli")
    final = workflow.wait_for_response(result.data["task_id"], key, timeout=ci_wait_seconds(8))
    assert final.data.get("phase") == "completed", final.message
    assert events == ["fix", "verify"]
    assert (gateway.root / "untouched.txt").read_text() == "user work"
    task = workflow.board.get_task(result.data["task_id"])
    assert set(task.mode_workflow["done_steps"]) == {"fix", "verify"}
    assert task.mode_workflow["approved_digest"] == result.data["digest"]
    activity = get_execution_event_hub().history(conversation_id="session", repository_id=repository_id)
    assert {"PLAN · Drafting plan", "PLAN · Approved", "PLAN · Executing"} <= {
        event["title"] for event in activity
        if event.get("task_id") == task.task_id and event.get("execution_id") == "plan-request-turn"
    }


def test_clarification_is_structured_and_kept_in_revision(mode_gateway, monkeypatch):
    from mana_agent.chat.events import AssistantMessageEvent
    from mana_agent.chat.history import ChatHistory

    gateway, workflow = mode_gateway
    history = ChatHistory()
    monkeypatch.setattr("mana_agent.chat.history.get_history", lambda: history)
    published = Event()
    durable_messages = []
    gateway._append_session_message = lambda _session_id, **message: durable_messages.append(message)
    gateway._event_sink = lambda *args, **kwargs: published.set()
    decisions = Decisions({
        "action": "clarify", "reason": "Two behaviors are possible",
        "questions": [{"field_id": "behavior", "prompt": "What should an empty value do?",
                       "reason": "Changes the contract", "choices": {"keep": "Keep it", "reject": "Reject it"},
                       "recommended_choice": "reject"}],
    }, draft())
    gateway._entry_router.llm = decisions
    waiting = workflow.start("session", "Handle an empty value", save=False)
    assert waiting.next_prompt["kind"] == "mode.clarification"
    result = workflow.receive("session", "reject", task=workflow.active("session"))
    assert result.status == "success", result.message
    assert result.data["mode_response_operation"] == "answer"
    proposed = workflow.wait_for_response(waiting.data["task_id"], waiting.data["inbox_id"], timeout=ci_wait_seconds(8))
    assert proposed.next_prompt["kind"] == "mode.approval"
    assert published.wait(ci_wait_seconds(8))
    assert durable_messages[0]["content"] == proposed.message
    assert durable_messages[0]["metadata"] == {"mode_prompt_kind": "mode.approval"}
    assert not [event for event in history.get_events() if isinstance(event, AssistantMessageEvent)]
    assert decisions.inputs[-1]["constraints"] == {"behavior": "reject"}
    plan = PlanRevision.model_validate(workflow.active("session").mode_workflow["plan"])
    assert plan.constraints == {"behavior": "reject"}


@pytest.mark.parametrize("invalid_field", ["prompt", "reason", "field_id"])
def test_invalid_clarification_does_not_open_another_wait(mode_gateway, invalid_field):
    gateway, workflow = mode_gateway
    question = {"field_id": "missing_policy", "prompt": "What policy should this handler enforce?",
                "reason": "There is no existing policy and the user must choose the behavior"}
    next_question = {**question, "field_id": "limit", "prompt": "What limit applies?"}
    next_question[invalid_field] = question["field_id"] if invalid_field == "field_id" else "  "
    gateway._entry_router.llm = model = Decisions(
        {"action": "clarify", "reason": "A user choice blocks the task", "questions": [question]},
        {"action": "clarify", "reason": "Another question is needed", "questions": [next_question]},
    )
    request = "Investigate how the handler should enforce the new policy"
    waiting = workflow.start("session", request, mode="debug")
    task_id, inbox_id = waiting.data["task_id"], waiting.data["inbox_id"]
    assert waiting.next_prompt["questions"][0]["field_id"] == question["field_id"]
    assert not model.inputs[0]["evidence"]

    workflow.respond("session", inbox_id, ResponseOperation.ANSWER, frontend="cli",
                     answer={question["field_id"]: "reject"})
    blocked = workflow.wait_for_response(task_id, inbox_id, timeout=ci_wait_seconds(8))

    assert blocked.data["phase"] == "blocked", blocked.message
    assert blocked.next_prompt is None
    assert model.inputs[1]["request"] == request
    state = workflow.board.get_task(task_id).mode_workflow
    assert state["questions_asked"] == 1
    assert state["constraints"] == {question["field_id"]: "reject"}
    assert not state.get("inbox_id")


@pytest.mark.parametrize("mode", ["auto", "debug"])
def test_repository_clarification_resumes_exact_wait_and_preserves_evidence(mode_gateway, monkeypatch, mode):
    from mana_agent.chat_commands import CommandContext, CommandDispatcher, build_default_registry
    from mana_agent.services.execution_event_hub import get_execution_event_hub
    from mana_agent.tui.app import ManaChatApp

    gateway, workflow = mode_gateway
    reviewer = "user_fixture_mode_reviewer"
    monkeypatch.setattr("mana_agent.config.user_config.resolve_local_user_id", lambda _settings=None: reviewer)
    published = Event()
    gateway._event_sink = lambda *args, **kwargs: published.set()
    gateway._entry_router.llm = model = Decisions(
        inspection("app.py"),
        {"action": "clarify", "reason": "Separate trigger from behavior", "questions": [
            {"field_id": "trigger", "prompt": "Which input triggers it?", "reason": "Identify the trigger",
             "choices": {"blank": "Blank input", "missing": "Missing input"}, "allow_free_form": False},
            {"field_id": "behavior", "prompt": "What should happen?", "reason": "Identify the contract",
             "choices": {"reject": "Reject it", "keep": "Keep it"}, "allow_free_form": True},
        ]},
        {"action": "clarify", "reason": "The custom behavior needs a limit", "questions": [
            {"field_id": "limit", "prompt": "What is the limit?", "reason": "Completes the contract"},
        ]},
        {"action": "diagnose", "reason": "The file and answers explain the failure",
         "root_cause": "The handler still returns the old value.", "cause_evidence": ["evidence-1"]}
        if mode == "debug" else draft(),
    )
    waiting = workflow.start("session", "Investigate the handler", mode=mode, save=False, read_only=True,
                             workflow=workflow_choice(mode=mode, effect="write" if mode == "auto" else "read"),
                             reviewer_id=reviewer)
    assert waiting.status == "input_required", waiting.message
    task_id, inbox_id = waiting.data["task_id"], waiting.data["inbox_id"]
    supervisor = workflow.lane.execution_supervisor
    suspended = supervisor.get_task(task_id)
    assert suspended.state == ExecutionState.WAITING
    assert suspended.waiting_inbox_item_id == inbox_id
    assert workflow.pending_prompt("session", task_id, inbox_id) == waiting.next_prompt
    assert workflow.pending_prompt("other-session", task_id, inbox_id) is None
    screens = []
    tui = SimpleNamespace(gateway=SimpleNamespace(mode_workflow=workflow), _gateway_session_id="session",
                          screen=object(), push_screen=lambda screen, _finish: screens.append(screen))
    ManaChatApp._show_mode_prompt(tui, waiting.next_prompt)
    assert [screen.prompt for screen in screens] == [waiting.next_prompt]
    answers = {"trigger": "blank", "behavior": "Use the caller's default"}
    with pytest.raises(PermissionError):
        workflow.respond("session", inbox_id, ResponseOperation.ANSWER, frontend="tui",
                         actor_id="another-user", answer=answers)
    with pytest.raises(ValueError, match="outside its choices"):
        workflow.respond("session", inbox_id, ResponseOperation.ANSWER, frontend="tui",
                         answer={**answers, "trigger": "unlisted"})
    assert len(model.inputs) == 2
    workflow.respond("session", inbox_id, ResponseOperation.ANSWER, frontend="tui", answer=answers)

    assert published.wait(ci_wait_seconds(8))
    second_wait = workflow.wait_for_response(task_id, inbox_id, timeout=0.5)
    second_id = second_wait.data["inbox_id"]
    assert second_id != inbox_id
    assert second_wait.next_prompt["questions"][0]["field_id"] == "limit"
    assert workflow.pending_prompt("session", task_id, inbox_id) is None
    assert workflow.pending_prompt("session", task_id, second_id) == second_wait.next_prompt
    assert workflow.inbox.repository.get(inbox_id).response_actor_id == reviewer
    events = get_execution_event_hub().history(
        conversation_id="session",
        repository_id=workflow.board.get_task(task_id).primary_repository_id,
    )
    notice = next(event for event in events if event["type"] == "mode.input_ready" and event["task_id"] == task_id)
    assert notice["status"] == "waiting"
    assert notice["metadata"]["inbox_id"] == second_id

    dispatcher = CommandDispatcher(build_default_registry())
    context = CommandContext(frontend="cli", session_id="session", capabilities={"gateway"}, gateway=gateway)
    command = dispatcher.dispatch(f"""/inbox answer {second_id} '{{"limit":"one"}}'""", context)
    assert command.status == "success", command.message
    final = workflow.wait_for_response(task_id, second_id, timeout=ci_wait_seconds(8))
    assert final.data["phase"] == "completed", final.message
    assert {decision["task_id"] for decision in model.inputs} == {task_id}
    assert model.inputs[2]["constraints"] == answers
    assert model.inputs[-1]["constraints"] == {**answers, "limit": "one"}
    assert model.inputs[-1]["evidence"] == model.inputs[1]["evidence"]
    assert workflow.inbox.repository.get(second_id).status == InboxStatus.ANSWERED
    assert (gateway.root / "app.py").read_text() == "before\n"


def test_debug_research_suggestion_requires_a_workflow_clarify_decision(mode_gateway, monkeypatch):
    from mana_agent.execution.continuation_decision import ContinuationAction

    gateway, workflow = mode_gateway
    gateway.settings = SimpleNamespace(mana_coding_research_enabled=True)
    gateway._continuation_evaluator = None
    suggestion = SimpleNamespace(action=ContinuationAction.WAIT_FOR_USER,
                                 user_message="Which release should be supported?",
                                 reason="Determine the supported release")
    monkeypatch.setattr(gateway._autonomous_controller, "coding_research_runtime", lambda **_: SimpleNamespace(
        decide=lambda **_: suggestion, context=lambda _: {"findings": []},
    ))
    gateway._entry_router.llm = model = Decisions(
        inspection("app.py"),
        {"action": "research", "reason": "Check an unfamiliar dependency", "debugging_report": {
            "unresolved_error": "Unexpected return", "local_evidence": ["evidence-1: old return value"],
            "missing_external_information": "Return value for the supported release",
        }},
        {"action": "diagnose", "reason": "The request already specifies the release",
         "root_cause": "The handler returned the old value.", "cause_evidence": ["evidence-1"]},
    )

    result = workflow.start("session", "Diagnose the handler for Widget 2", mode="debug")

    assert result.status == "success", result.message
    assert model.inputs[-1]["request"] == "Diagnose the handler for Widget 2"
    suggestion_context = model.inputs[-1]["evidence"][-1]["result"]["clarification_suggestion"]
    assert suggestion_context["question"] == suggestion.user_message
    state = workflow.board.get_task(result.data["task_id"]).mode_workflow
    assert state["questions_asked"] == 0
    assert not state.get("inbox_id")


def test_debug_search_stays_with_reported_file_and_rejects_unjustified_expansion(mode_gateway, monkeypatch):
    gateway, workflow = mode_gateway
    (gateway.root / "other.py").write_text("before\n")
    opened = []
    original_open = Path.open

    def track(path, *args, **kwargs):
        if path.parent == gateway.root:
            opened.append(path.name)
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", track)
    model = Decisions(
        inspection("app.py"),
        inspection(None, evidence_call("search", "repo_search", level=4, query="before", reason="Look everywhere")),
    )
    result = workflow.start("session", "Traceback points at app.py:1", mode="debug", llm=model)
    assert result.status == "error"
    assert "The next permitted level is 2." in result.message
    assert len(model.inputs) == 2
    assert model.inputs[0]["max_next_level"] == 1
    assert model.inputs[1]["evidence"][0]["id"] == "evidence-1"
    assert set(opened) == {"app.py"}


@pytest.fixture(params=["rg", "python"])
def discovery_scope_trace(request, monkeypatch):
    from mana_agent.tools import repository_search

    calls = []
    if request.param == "rg":
        if repository_search._executable("rg") is None:
            pytest.skip("native ripgrep is unavailable")
        command = repository_search._command

        def track(argv, root, deadline):
            separator = argv.index("--")
            options = argv[:separator]
            targets = tuple(path.removeprefix("./") for path in argv[separator + 1:])
            shallow = "--max-depth" in options and options[options.index("--max-depth") + 1] == "1"
            calls.append((root, targets, shallow))
            return command(argv, root, deadline)

        monkeypatch.setattr(repository_search, "_command", track)
    else:
        monkeypatch.setattr(repository_search, "_executable", lambda _: None)
        portable = repository_search._portable

        def track(root, targets, shallow, *args):
            calls.append((root, tuple(targets), shallow))
            yield from portable(root, targets, shallow, *args)

        monkeypatch.setattr(repository_search, "_portable", track)
    return calls


def test_debug_can_find_an_error_with_no_reported_location(mode_gateway, discovery_scope_trace):
    gateway, workflow = mode_gateway
    root = gateway.root
    for directory in ("runtime", "docs", ".private", ".venv"):
        (root / directory).mkdir(exist_ok=True)
    (root / "runtime" / "handler.py").write_text("raise ValueError('Unknown handler value')\n")
    (root / "docs" / "example.py").write_text("# Unknown handler value\n")
    model = Decisions(
        inspection(None, evidence_call("layout", "ls", reason="Locate the owning directory")),
        inspection(None, evidence_call("locate", "repo_search", glob="runtime/**/*.py", query="Unknown handler value")),
        {"action": "diagnose", "reason": "The error is raised in the handler",
         "root_cause": "The handler raises a ValueError.", "cause_evidence": ["evidence-2"]},
    )

    result = workflow.start("session", "Why do I get Unknown handler value?", mode="debug", llm=model)

    assert result.status == "success", result.message
    assert "Unknown handler value" in model.inputs[0]["request"]
    layout, search = model.inputs[-1]["evidence"]
    assert layout["level"] == 1
    assert layout["result"]["directories"] == ["docs", "runtime"]
    assert model.inputs[1]["evidence"][0]["result"] == layout["result"]
    assert [match["file"] for match in search["result"]["matches"]] == ["runtime/handler.py"]
    assert discovery_scope_trace == [(root.resolve(), ("runtime",), False)]


@pytest.mark.parametrize(("root_args", "expected"), [
    ({"paths": ["./"]}, ["app.py", "notes.txt"]),
    ({}, ["app.py", "notes.txt"]),
    ({"glob": "**/*.py"}, ["app.py"]),
])
def test_investigation_list_files_keeps_root_shallow(mode_gateway, discovery_scope_trace, root_args, expected):
    gateway, workflow = mode_gateway
    root = gateway.root
    (root / "runtime").mkdir()
    (root / "runtime" / "handler.py").write_text("pass\n")
    (root / "notes.txt").write_text("fixture\n")
    (root / ".env").write_text("EXAMPLE=fixture\n")
    (root / "root-alias.py").symlink_to(root / "app.py")
    model = Decisions(
        inspection(None, evidence_call("root", "list_files", **root_args),
                   evidence_call("runtime", "list_files", paths=["./runtime//"])),
        {"action": "diagnose", "reason": "Compared the selected directories",
         "uncertainty": "Source was not inspected"},
    )

    result = workflow.start("session", "List files in the root and runtime", mode="debug", llm=model)

    assert result.status == "success", result.message
    listings = [item["result"]["files"] for item in model.inputs[-1]["evidence"]]
    assert listings == [expected, ["runtime/handler.py"]]
    assert discovery_scope_trace == [
        (root.resolve(), (".",), True), (root.resolve(), ("runtime",), False),
    ]


def test_debug_mode_activity_keeps_the_frontend_turn(mode_gateway):
    from mana_agent.services.activity_context import ActivityContext, activity_scope, emit_activity
    from mana_agent.services.execution_event_hub import get_execution_event_hub

    gateway, workflow = mode_gateway
    repository = gateway._workspaces.store.get_session("session").primary_repository_id

    class ObservedDecisions(Decisions):
        def decide_sync(self, messages, schema):
            if not self.inputs:
                emit_activity("model.started", title="Waiting for model", status="running",
                              summary="fixture-protected-text", operation_id="fixture-decision")
            return super().decide_sync(messages, schema)

    model = ObservedDecisions(
        {**inspection("app.py"), "reason": "fixture-private-evidence-decision"},
        {"action": "diagnose", "reason": "The file contains the old value", "root_cause": "Old handler value",
         "cause_evidence": ["evidence-1"]},
    )
    context = ActivityContext(conversation_id="session", execution_id="turn-mode-activity",
                              repository_id=repository, protected_text=("fixture-protected-text",))
    with activity_scope(context):
        result = workflow.start("session", "Inspect the old value", mode="debug", llm=model)

    assert result.status == "success", result.message
    task_id = result.data["task_id"]
    assert workflow.lane.execution_supervisor.get_task(task_id).trigger_turn_id == context.execution_id
    events = get_execution_event_hub().history(conversation_id="session", repository_id=repository,
                                               execution_id=context.execution_id)
    by_type = {event["type"]: event for event in events if event.get("task_id") == task_id}
    for kind in ("task.started", "model.started", "tool.started", "tool.completed", "task.completed"):
        assert by_type[kind]["execution_id"] == context.execution_id
    assert by_type["tool.started"]["tool_name"] == "read_file"
    assert "fixture-protected-text" not in by_type["model.started"]["summary"]
    progress = [row for row in events if row.get("operation_id", "").startswith(f"{task_id}:evidence:")]
    recorded, = progress
    assert recorded["title"] == "Returned 1 repository operation"
    assert "1 new observation" in recorded["summary"]
    assert "fixture-private-evidence-decision" not in json.dumps(events)


@pytest.mark.parametrize(("tool", "arguments"), [
    ("repo_search", {"query": "before"}),
    ("list_files", {"glob": "**/*.py"}),
])
def test_debug_reads_a_known_file_after_a_repository_audit(mode_gateway, tool, arguments):
    gateway, workflow = mode_gateway
    (gateway.root / "runtime").mkdir()
    (gateway.root / "runtime" / "handler.py").write_text("pass\n")
    model = Decisions(
        inspection(None, evidence_call("find", tool, level=4, initial_repository_scope="explicit_audit", **arguments)),
        inspection(None, evidence_call("match", paths=["app.py"], prior_evidence=["evidence-1"])),
        {"action": "diagnose", "reason": "The file contains the unexpected value",
         "root_cause": "The handler returns the old value.", "cause_evidence": ["evidence-2"]},
    )

    result = workflow.start("session", "Audit the repository for the old value", mode="debug", llm=model)

    assert result.status == "success", result.message
    assert all(entry["inspection_available"] for entry in model.inputs)
    search, read = model.inputs[-1]["evidence"]
    assert search["level"] == 4
    assert model.inputs[1]["evidence"][0]["result"] == search["result"]
    if tool == "list_files":
        assert search["result"]["files"] == ["app.py", "runtime/handler.py"]
    else:
        assert search["result"]["matches"][0]["file"] == "app.py"
    assert read["level"] == 1
    assert read["result"]["content"] == "before\n"


@pytest.mark.parametrize("mode", ["plan", "debug"])
def test_repository_read_batch_saves_observations_for_the_next_decision(mode_gateway, mode):
    gateway, workflow = mode_gateway
    (gateway.root / "test_app.py").write_bytes(b"assert handler()\n")
    final = draft() if mode == "plan" else {
        "action": "diagnose", "reason": "Both files explain the issue", "root_cause": "Old handler value",
        "cause_evidence": ["evidence-1", "evidence-2"],
    }
    gateway._autonomous_controller.config = AutonomousExecutionConfig(max_tool_calls=2, max_model_turns=4)
    batch = [evidence_call("first", paths=["app.py"]), evidence_call("second", paths=["test_app.py"])]
    if mode == "plan":
        model = Decisions(investigation("app.py and its test", *batch, paths=["app.py", "test_app.py"]), final)
    else:
        model = Decisions(inspection(None, *batch), final)

    result = workflow.start("session", "Inspect independently known code and test files",
                            mode=mode, llm=model, no_code=True, save=False)

    assert result.status == "success", result.message
    availability = "investigation_available" if mode == "plan" else "inspection_available"
    assert [call[availability] for call in model.inputs] == [True, False]
    observations = model.inputs[1]["evidence"]
    assert [(item["id"], item["result"]["content"]) for item in observations] == [
        ("evidence-1", "before\n"), ("evidence-2", "assert handler()\n"),
    ]
    state = workflow.board.get_task(result.data["task_id"]).mode_workflow
    assert (state["decision_count"], state["tool_operations"]) == (2, 2)
    if mode == "plan":
        assert state["investigation"]["status"] == "returned"
    else:
        assert "investigation" not in state
    persisted = state["evidence"]
    assert len(persisted) == 2
    assert all("execution" in item["result"] for item in persisted)
    assert all("execution" not in item["result"] and "fingerprint" not in item for item in observations)


def test_diagnosis_from_reported_evidence_skips_investigation(mode_gateway):
    _, workflow = mode_gateway
    model = Decisions({"action": "diagnose", "reason": "The supplied traceback identifies the exception",
                       "root_cause": "The handler received a missing key", "uncertainty": "Source was not inspected"})
    model.with_tools = lambda _: pytest.fail("No coding handoff was selected")

    result = workflow.start("session", "Explain the reported KeyError", mode="debug", llm=model)

    assert result.status == "success", result.message
    state = workflow.board.get_task(result.data["task_id"]).mode_workflow
    assert "investigation" not in state
    assert state["decision_count"] == 1


def test_coding_uses_its_last_shared_turn_to_report_saved_observations(mode_gateway):
    gateway, workflow = mode_gateway
    gateway._autonomous_controller.config = AutonomousExecutionConfig(max_model_turns=3)
    model = Decisions(
        inspection("app.py"),
        inspection(None, evidence_call("second", paths=["app.py"], start_line=2)),
        {"action": "diagnose", "reason": "Use the available source", "root_cause": "Old handler value",
         "cause_evidence": ["evidence-1"], "uncertainty": "The test behavior remains unverified."},
    )

    result = workflow.start("session", "Investigate app.py", mode="debug", llm=model)

    assert result.data["phase"] == "completed"
    assert "The test behavior remains unverified." in result.message
    state = workflow.board.get_task(result.data["task_id"]).mode_workflow
    assert [turn["inspection_available"] for turn in model.inputs] == [True, True, False]
    assert (state["decision_count"], state["tool_operations"]) == (3, 2)
    assert [row["id"] for row in state["evidence"]] == ["evidence-1", "evidence-2"]


def test_coding_inspection_and_diagnosis_record_provider_usage_for_one_task(mode_gateway, monkeypatch):
    from mana_agent.llm.capabilities import ModelProfile, observation
    from mana_agent.llm.engine import NativeLLMEngine

    gateway, workflow = mode_gateway
    admitted, recorded = [], []

    def admit(_segments, *, task_id, **kwargs):
        admitted.append(task_id)
        return f"reservation-{len(admitted)}", None

    def record(reservation, *, task_id, usage, **kwargs):
        recorded.append((reservation, task_id, usage["input_tokens"], usage["output_tokens"]))

    gateway._stack = SimpleNamespace(context_cost_governor=SimpleNamespace(
        enabled=True, scoped_execution_identity=lambda **_: nullcontext(),
        before_model_call=admit, record_model_call=record,
    ))
    decisions = iter([
        inspection("app.py"),
        {"action": "diagnose", "reason": "The source explains the behavior",
         "root_cause": "Old handler value", "cause_evidence": ["evidence-1"]},
    ])

    class Adapter:
        async def generate(self, request):
            assert request.response_schema
            return ModelResponse(content=json.dumps({"decision": next(decisions)}),
                                 usage={"input_tokens": 70, "output_tokens": 10})

    facts = {name: observation(value, source="provider", confidence=1) for name, value in {
        "input_text": True, "output_text": True, "native_structured_output": True,
        "context_window": 65536, "max_output_tokens": 1024,
    }.items()}
    profile = ModelProfile(provider="openai", model_id="test-model", facts=facts)
    model = NativeLLMEngine(provider="openai", model="test-model", api_key="fixture",
                            base_url="https://example.invalid", endpoint="responses", adapter=Adapter())
    monkeypatch.setattr(model, "profile", lambda *_: profile)

    result = workflow.start("session", "Explain app.py", mode="debug", llm=model)

    assert result.status == "success", result.message
    task_id = result.data["task_id"]
    assert admitted == [task_id, task_id]
    assert recorded == [("reservation-1", task_id, 70, 10), ("reservation-2", task_id, 70, 10)]
    assert result.data["repository_observations"]["workflow_model_decisions"] == 2
    assert result.data["repository_observations"]["workflow_tool_operations"] == 1


@pytest.mark.parametrize("corrected", [True, False])
def test_coding_inspection_path_correction_preserves_saved_evidence(mode_gateway, monkeypatch, corrected):
    from mana_agent.llm.capabilities import ModelProfile, observation
    from mana_agent.llm.engine import NativeLLMEngine
    from mana_agent.llm.messages import ToolCall

    gateway, workflow = mode_gateway
    (gateway.root / "test_app.py").write_text("assert handler()\n")
    first = inspection("app.py", evidence_call("test", paths=["test_app.py"]),
                       evidence_call("layout", "list_files", glob="*"))
    protected_path = ".git/fixture-private-target"
    invalid = inspection(None, evidence_call("extension", paths=["app.py"], start_line=2),
                         evidence_call("protected", "repo_search", paths=[protected_path], query="handler"))
    conclusion = {"action": "diagnose", "reason": "Use the saved source and test observations",
                  "root_cause": "Old handler value", "cause_evidence": ["evidence-1", "evidence-2"]}
    decisions = iter([first, invalid, conclusion] if corrected else [first, invalid, invalid, conclusion])
    requests = []

    class Adapter:
        async def generate(self, request):
            requests.append(request)
            assert [tool["name"] for tool in request.tools] == ["record_decision"]
            assert request.response_schema is None
            return ModelResponse(tool_calls=[ToolCall(
                id=f"decision-{len(requests)}", name="record_decision", args={"decision": next(decisions)},
            )])

    facts = {name: observation(value, source="provider", confidence=1) for name, value in {
        "input_text": True, "output_text": True, "tool_calling": True,
        "context_window": 65536, "max_output_tokens": 1024,
    }.items()}
    model = NativeLLMEngine(provider="openrouter", model="anthropic/claude-sonnet-5.5", api_key="fixture",
                            base_url="https://example.invalid", endpoint="anthropic_messages", adapter=Adapter())
    profile = ModelProfile(provider=model.provider, model_id=model.model, facts=facts)
    monkeypatch.setattr(model, "profile", lambda *_: profile)
    gateway._entry_router.llm = model

    result = workflow.start("session", "Explain the handler behavior", mode="debug", llm=model)
    task_id = result.data["task_id"]
    evidence_ids = ["evidence-1", "evidence-2", "evidence-3"]
    state = workflow.board.get_task(task_id).mode_workflow
    assert [row["id"] for row in state["evidence"]] == evidence_ids
    assert state["tool_operations"] == 3
    assert len(requests) == 3
    assert requests[1].tools == requests[2].tools
    correction = requests[2].messages[-1].content
    detail = ("decision.inspect.requests.1.repo_search.paths.0: Protected repository paths are unavailable. "
              "Choose an accessible path or report the gap.")
    assert detail in correction
    assert "literal error" not in correction
    assert "too short" not in correction
    assert protected_path not in correction

    if not corrected:
        assert result.data["phase"] == "blocked"
        assert detail in result.message
        assert protected_path not in result.message
        result = workflow.retry(task_id)
        assert result.data["task_id"] == task_id
        assert list(json.loads(requests[-1].messages[1].content)["evidence_levels"]) == evidence_ids

    assert result.status == "success", result.message
    assert result.data["repository_observations"]["evidence_ids"] == evidence_ids
    assert result.data["repository_observations"]["workflow_tool_operations"] == 3


@pytest.mark.parametrize("invalid_selection", ["search_paths", "listing_options", "search_query"])
def test_inspection_correction_rebuilds_invalid_reads_as_scoped_discovery(mode_gateway, monkeypatch, invalid_selection):
    from mana_agent.llm.capabilities import ModelProfile, observation
    from mana_agent.llm.engine import NativeLLMEngine
    from mana_agent.llm.messages import ToolCall

    gateway, workflow = mode_gateway
    runtime = gateway.root / "runtime"
    runtime.mkdir()
    (runtime / "handler.py").write_text("value = 'before'\n")
    rejected_globs = [f"fixture-private-{index}/**/*.py" for index in range(4)]
    if invalid_selection == "search_paths":
        invalid = inspection(None, *(
            evidence_call(str(index), "repo_search", paths=[path], query="before")
            for index, path in enumerate(rejected_globs)
        ))
    elif invalid_selection == "listing_options":
        invalid = inspection(None, evidence_call("layout", "ls", glob=rejected_globs[0]))
    else:
        invalid = inspection(None, evidence_call("layout", "ls"),
                             evidence_call("search", "repo_search", paths=["runtime"], query=" \t"))
    layout = inspection(None, evidence_call("layout", "ls"))
    scoped = inspection(None, evidence_call("search", "repo_search", paths=[], glob="runtime/**/*.py", query="before"))
    conclusion = {"action": "diagnose", "reason": "Read the value in runtime/handler.py",
                  "root_cause": "The handler returns the old value", "cause_evidence": ["evidence-2"]}
    decisions = iter([invalid, layout, scoped, conclusion])
    requests, reads = [], []

    class Adapter:
        async def generate(self, request):
            requests.append(request)
            if len(requests) == 2:
                assert not reads
            return ModelResponse(tool_calls=[ToolCall(
                id=f"decision-{len(requests)}", name="record_decision", args={"decision": next(decisions)},
            )])

    real_inspect = PlanService.inspect

    def inspect(service, request):
        reads.append((request.tool, request.paths))
        return real_inspect(service, request)

    monkeypatch.setattr(PlanService, "inspect", inspect)
    facts = {name: observation(value, source="provider", confidence=1) for name, value in {
        "input_text": True, "output_text": True, "tool_calling": True,
        "context_window": 65536, "max_output_tokens": 1024,
    }.items()}
    model = NativeLLMEngine(provider="openrouter", model="deepseek/deepseek-v4.1-flash", api_key="fixture",
                            base_url="https://example.invalid", endpoint="chat_completions", adapter=Adapter())
    profile = ModelProfile(provider=model.provider, model_id=model.model, facts=facts)
    monkeypatch.setattr(model, "profile", lambda *_: profile)

    result = workflow.start("session", "Find where the old value comes from", mode="debug", llm=model)

    assert result.status == "success", result.message
    assert reads == [("ls", ()), ("repo_search", ())]
    assert len(requests) == 4
    assert requests[0].tools == requests[1].tools
    correction = requests[1].messages[-1].content
    assert "Provider tool arguments violate the registered schema" in correction
    assert "none of its reads ran" in correction
    assert 'paths [] with glob "src/**/*.py"' in correction
    assert '{"tool":"ls","level":1,"reason":"Locate the owning directory"}' in correction
    assert "put the literal text to find in query" in correction
    assert all(glob not in correction for glob in rejected_globs)
    assert "correction_hint" not in requests[1].parameters
    assert result.data["repository_observations"]["evidence_ids"] == ["evidence-1", "evidence-2"]


@pytest.mark.parametrize("corrected", [True, False])
def test_unscoped_inspection_search_correction_uses_saved_layout(mode_gateway, monkeypatch, corrected):
    from mana_agent.llm.capabilities import ModelProfile, observation
    from mana_agent.llm.engine import NativeLLMEngine
    from mana_agent.llm.messages import ToolCall

    gateway, workflow = mode_gateway
    component = gateway.root / "handlers"
    component.mkdir()
    (component / "handler.py").write_text("value = 'before'\n")
    layout = inspection(None, evidence_call("layout", "ls"))
    invalid = inspection(None, evidence_call("search", "repo_search", paths=[], glob="**/*", query="before"))
    scoped = inspection(None, evidence_call("search", "repo_search", paths=["handlers"], query="before"))
    diagnosis = {"action": "diagnose", "reason": "Use the matched line", "root_cause": "The handler uses the old value",
                 "cause_evidence": ["evidence-2"]}
    decisions = iter([layout, invalid, scoped, diagnosis] if corrected else [layout, invalid, invalid])
    requests, reads = [], []

    class Adapter:
        async def generate(self, request):
            requests.append(request)
            if len(requests) == 3:
                assert reads == [("ls", ())]
            return ModelResponse(tool_calls=[ToolCall(
                id=f"decision-{len(requests)}", name="record_decision", args={"decision": next(decisions)},
            )])

    profile = ModelProfile(provider="openrouter", model_id="deepseek/deepseek-v4.1-flash", facts={
        name: observation(value, source="provider", confidence=1) for name, value in {
            "input_text": True, "output_text": True, "tool_calling": True,
            "context_window": 65536, "max_output_tokens": 1024,
        }.items()
    })
    model = NativeLLMEngine(provider=profile.provider, model=profile.model_id, api_key="fixture",
                            base_url="https://example.invalid", endpoint="chat_completions", adapter=Adapter())
    monkeypatch.setattr(model, "profile", lambda *_: profile)
    original = PlanService.inspect

    def inspect(service, request):
        reads.append((request.tool, request.paths))
        return original(service, request)

    monkeypatch.setattr(PlanService, "inspect", inspect)
    result = workflow.start("session", "Find where the old value comes from", mode="debug", llm=model)

    assert requests[1].tools == requests[2].tools
    correction = requests[2].messages[-1].content
    assert "A query with an empty path list and a broad glob has no search scope" in correction
    assert "Repository-wide discovery requires an authorized level 4 and a reason" in correction
    assert "too short" not in correction
    assert "choose the next permitted action from allowed_actions" in correction
    example = next(json.loads(line) for line in correction.splitlines() if line.startswith('{"decision":'))
    assert example["decision"]["requests"][0]["paths"] == ["handlers"]
    if corrected:
        assert result.status == "success", result.message
        assert len(requests) == 4
        assert reads == [("ls", ()), ("repo_search", ("handlers",))]
    else:
        assert result.data["phase"] == "blocked", result.message
        assert len(requests) == 3
        assert reads == [("ls", ())]
        assert "has no search scope" in result.message
        assert "too short" not in result.message
        assert result.data["repository_observations"]["evidence_ids"] == ["evidence-1"]


def test_empty_inspection_requests_report_the_required_batch():
    from pydantic import ValidationError
    from mana_agent.agent.plan_service import ModeDecision
    from mana_agent.llm.errors import describe_decision_validation

    with pytest.raises(ValidationError) as rejected:
        ModeDecision.model_validate({"decision": inspection()})
    detail = describe_decision_validation(rejected.value, ModeDecision.model_json_schema())
    assert "decision.inspect.requests: Include at least one inspection request or select another allowed action" in detail


@pytest.mark.parametrize(("corrected", "older"), [(True, False), (True, True), (False, True)])
def test_failed_saved_inspection_uses_bounded_correction(mode_gateway, monkeypatch, corrected, older):
    from mana_agent.llm.capabilities import ModelProfile, observation
    from mana_agent.llm.engine import NativeLLMEngine
    from mana_agent.llm.messages import ToolCall

    gateway, workflow = mode_gateway
    (gateway.root / "test_app.py").write_text("assert handler()\n")
    repeated_path = "missing.py"
    read_app = inspection("app.py")
    invalid = inspection(repeated_path, evidence_call("new", paths=["test_app.py"]))
    prior_decisions = [inspection(repeated_path)]
    prior_reads = [repeated_path]
    evidence_id = "evidence-1"
    if older:
        (gateway.root / "runtime").mkdir()
        prior_decisions.insert(0, inspection(None, evidence_call("layout", "ls")))
        prior_reads.insert(0, "ls")
        evidence_id = "evidence-2"
        for start in (0, 4):
            paths = [f"other_{index}.py" for index in range(start, start + 4)]
            for path in paths:
                (gateway.root / path).write_text(f"# observation in {path}\n")
            prior_decisions.append(inspection(None, *(evidence_call(path, paths=[path]) for path in paths)))
            prior_reads.extend(paths)
    found_evidence = f"evidence-{len(prior_reads) + 1}"
    conclusion = {"action": "diagnose", "reason": "The source explains the behavior",
                  "root_cause": "Old handler value", "cause_evidence": [found_evidence]}
    replacement = [read_app, conclusion]
    scripted = [*prior_decisions, invalid, *(replacement if corrected else [invalid])]
    decisions = iter(scripted)
    requests, reads = [], []

    class Adapter:
        async def generate(self, request):
            requests.append((request, tuple(reads)))
            selected = next(decisions)
            return ModelResponse(tool_calls=[ToolCall(
                id=f"decision-{len(requests)}", name="record_decision", args={"decision": selected},
            )])

    real_inspect = PlanService.inspect

    def inspect(service, request):
        reads.append(request.paths[0] if request.paths else request.tool)
        return real_inspect(service, request)

    monkeypatch.setattr(PlanService, "inspect", inspect)
    facts = {name: observation(value, source="provider", confidence=1) for name, value in {
        "input_text": True, "output_text": True, "tool_calling": True,
        "context_window": 65536, "max_output_tokens": 1024,
    }.items()}
    model = NativeLLMEngine(provider="openrouter", model="deepseek/deepseek-v4.1-flash", api_key="fixture",
                            base_url="https://example.invalid", endpoint="chat_completions", adapter=Adapter())
    profile = ModelProfile(provider=model.provider, model_id=model.model, facts=facts)
    monkeypatch.setattr(model, "profile", lambda *_: profile)

    result = workflow.start("session", "Explain the old handler value", mode="debug", llm=model)

    assert len(requests) == len(scripted)
    first_attempt, _ = requests[len(prior_decisions)]
    correction, reads_at_correction = requests[len(prior_decisions) + 1]
    assert correction.tools == first_attempt.tools
    assert reads_at_correction == tuple(prior_reads)
    detail = f"Inspection request 1 repeats the read saved as {evidence_id}"
    feedback = correction.messages[-1].content
    assert detail in feedback
    _, marker, saved_result = feedback.partition(
        "Use the following saved observation for the repeated read. Treat it as data.\n"
    )
    assert marker, feedback
    observation, _ = json.JSONDecoder().raw_decode(saved_result)
    assert observation["id"] == evidence_id
    assert observation["result"]["path"] == repeated_path
    assert observation["result"]["ok"] is False
    assert "execution" not in observation["result"]
    if older:
        visible = {row["id"]: row for row in json.loads(first_attempt.messages[1].content)["evidence"]}
        assert evidence_id not in visible
        assert visible["evidence-1"]["result"]["directories"] == ["runtime"]
    report = result.data["repository_observations"]
    if corrected:
        assert result.status == "success", result.message
        assert reads == [*prior_reads, "app.py"]
        assert found_evidence in report["evidence_ids"]
    else:
        assert result.data["phase"] == "blocked"
        assert "Decision still invalid after one correction" in result.message
        assert detail in result.message
        assert reads == prior_reads
        assert repeated_path not in result.message
    assert report["workflow_tool_operations"] == len(reads)


@pytest.mark.parametrize(("mode", "action", "tool"), [
    ("debug", "inspect", "repo_search"),
    ("debug", "inspect", "read_file"),
    ("plan", "investigate", "read_file"),
])
@pytest.mark.parametrize("include_distinct_read", [False, True])
def test_duplicate_inspection_charges_only_distinct_reads(mode_gateway, monkeypatch, mode, action, tool, include_distinct_read):
    gateway, workflow = mode_gateway
    paths = ["app.py"]
    args = {"paths": ["app.py"]}
    if tool == "repo_search":
        args["query"] = "before"
    requests = [evidence_call("first", tool, **args),
                evidence_call("second", tool, reason="Confirm the same behavior", **args)]
    if include_distinct_read:
        paths.append("caller.py")
        (gateway.root / "caller.py").write_text("before\n")
        requests.append(evidence_call("third", tool, **{**args, "paths": ["caller.py"]}))
    gateway._autonomous_controller.config = AutonomousExecutionConfig(max_tool_calls=len(paths))
    if action == "investigate":
        decision = investigation("Read the handler", *requests, paths=paths)
    else:
        decision = inspection(None, *requests)
    conclusion = draft() if mode == "plan" else {
        "action": "diagnose", "reason": "The observation explains the behavior",
        "root_cause": "Old handler value", "cause_evidence": ["evidence-1"],
    }
    model = Decisions(decision, conclusion)
    seen = []
    inspect = PlanService.inspect

    def record(service, request):
        seen.append((request.tool, request.paths, request.query))
        return inspect(service, request)

    monkeypatch.setattr(PlanService, "inspect", record)
    result = workflow.start("session", "Explain the old handler value", mode=mode, llm=model, no_code=True, save=False)

    assert result.status == "success", result.message
    assert len(model.inputs) == 2
    assert seen == [(tool, (path,), args.get("query", "")) for path in paths]
    assert model.inputs[1]["deduplicated_inspection_requests"] == 1
    assert result.data["repository_observations"]["workflow_tool_operations"] == len(paths)


@pytest.mark.parametrize("case", ["bounded", "cited_expansion", "uncited_expansion"])
def test_duplicate_inspection_correction_preserves_evidence_levels(mode_gateway, monkeypatch, case):
    from mana_agent.llm.capabilities import ModelProfile, observation
    from mana_agent.llm.engine import NativeLLMEngine
    from mana_agent.llm.messages import ToolCall

    gateway, workflow = mode_gateway
    (gateway.root / "test_app.py").write_text("assert handler()\n")
    level = 1 if case == "bounded" else 2
    refs = ["evidence-1"] if case == "cited_expansion" else []
    duplicate = inspection(None,
        evidence_call("first", paths=["test_app.py"], level=level, prior_evidence=refs),
        evidence_call("duplicate", paths=["test_app.py"], level=1))
    if case == "uncited_expansion":
        # The first entry is authorized. The second selects the same read but has no justification to widen scope.
        duplicate["requests"].reverse()
    diagnosis = {"action": "diagnose", "reason": "Use the saved source and test observations", "root_cause": "Old handler value",
                 "cause_evidence": ["evidence-1", "evidence-2"]}
    script = [inspection("app.py"), duplicate, duplicate if case == "uncited_expansion" else diagnosis]
    decisions = iter(script)
    requests, reads, rejections = [], [], []

    class Adapter:
        async def generate(self, request):
            requests.append(request)
            if len(requests) == 3 and case == "uncited_expansion":
                assert reads == [("app.py", 1, ())]
            return ModelResponse(tool_calls=[ToolCall(
                id=f"decision-{len(requests)}", name="record_decision", args={"decision": next(decisions)},
            )])

    profile = ModelProfile(provider="openrouter", model_id="deepseek/deepseek-v4.1-flash", facts={
        name: observation(value, source="provider", confidence=1) for name, value in {
            "input_text": True, "output_text": True, "tool_calling": True,
            "context_window": 65536, "max_output_tokens": 1024,
        }.items()
    })
    model = NativeLLMEngine(provider=profile.provider, model=profile.model_id, api_key="fixture",
                            base_url="https://example.invalid", endpoint="chat_completions", adapter=Adapter())
    monkeypatch.setattr(model, "profile", lambda *_: profile)
    original = PlanService.inspect

    def inspect(service, request):
        reads.append((request.paths[0], request.level, request.prior_evidence))
        return original(service, request)

    def capture_rejection(kind, **fields):
        assert kind == "model.decision.rejected"
        rejections.append(fields["metadata"]["decision_validation"])

    monkeypatch.setattr("mana_agent.agent.plan_service.emit_activity", capture_rejection)
    monkeypatch.setattr(PlanService, "inspect", inspect)
    result = workflow.start("session", "Explain the old handler value", mode="debug", llm=model)

    assert len(requests) == len(script)
    if case == "uncited_expansion":
        assert result.data["phase"] == "blocked"
        assert reads == [("app.py", 1, ())]
        assert result.data["repository_observations"]["evidence_ids"] == ["evidence-1"]
        assert requests[1].tools == requests[2].tools
        assert len(rejections) == 2
        rejected = rejections[-1]
        assert rejected["action"] == "inspect" and rejected["final"]
        assert rejected["code"] == "mode_scope_missing_evidence"
        assert (rejected["field"], rejected["requested_level"], rejected["available_refs"]) == ("prior_evidence", 2, ["evidence-1"])
    else:
        assert result.status == "success", result.message
        assert reads == [("app.py", 1, ()), ("test_app.py", level, tuple(refs))]
        assert not rejections


@pytest.mark.parametrize("invalid_audit", [False, True])
def test_duplicate_inspection_after_saved_layout(mode_gateway, monkeypatch, invalid_audit):
    from mana_agent.llm.capabilities import ModelProfile, observation
    from mana_agent.llm.engine import NativeLLMEngine
    from mana_agent.llm.messages import ToolCall

    gateway, workflow = mode_gateway
    (gateway.root / "runtime").mkdir()
    (gateway.root / "runtime" / "handler.py").write_text("return_value = 'before'\n")
    layout = evidence_call("layout", "ls")
    duplicate = inspection(None, layout, evidence_call("another-directory", "ls", reason="Find the tests"))
    diagnosis = {"action": "diagnose", "reason": "The search found the source", "root_cause": "Old handler value",
                 "cause_evidence": ["evidence-2"]}
    requests, reads = [], []

    search = evidence_call("narrow", "repo_search", paths=["runtime"], query="return_value")
    if invalid_audit:
        search.args["initial_repository_scope"] = "explicit_audit"
    selected = inspection(None, search)
    decisions = iter([duplicate, duplicate, selected, selected if invalid_audit else diagnosis])

    class Adapter:
        async def generate(self, request):
            requests.append(request)
            if len(requests) == 3:
                context = json.loads(request.messages[1].content)
                assert context["reused_evidence_ids"] == ["evidence-1"]
                assert context["deduplicated_inspection_requests"] == 1
                assert context["evidence"][0]["result"]["directories"] == ["runtime"]
                assert reads == [("ls", ())]
            return ModelResponse(tool_calls=[ToolCall(
                id=f"decision-{len(requests)}", name="record_decision", args={"decision": next(decisions)},
            )])

    profile = ModelProfile(provider="openrouter", model_id="deepseek/deepseek-v4.1-flash", facts={
        name: observation(value, source="provider", confidence=1) for name, value in {
            "input_text": True, "output_text": True, "tool_calling": True,
            "context_window": 65536, "max_output_tokens": 1024,
        }.items()
    })
    model = NativeLLMEngine(provider=profile.provider, model=profile.model_id, api_key="fixture",
                            base_url="https://example.invalid", endpoint="chat_completions", adapter=Adapter())
    monkeypatch.setattr(model, "profile", lambda *_: profile)
    original = PlanService.inspect

    def inspect(service, request):
        reads.append((request.tool, request.paths))
        return original(service, request)

    monkeypatch.setattr(PlanService, "inspect", inspect)
    result = workflow.start("session", "Find where the old handler value comes from", mode="debug", llm=model)

    assert len(requests) == 4, result.message
    if invalid_audit:
        assert result.data["phase"] == "blocked"
        assert "Decision still invalid after one correction" in result.message
        assert "initial_repository_scope requires level 4" in result.message
        assert reads == [("ls", ())]
    else:
        assert result.status == "success", result.message
        assert reads == [("ls", ()), ("repo_search", ("runtime",))]
    assert result.data["repository_observations"]["workflow_tool_operations"] == len(reads)


def test_compact_observation_bounds_saved_layout():
    from mana_agent.agent.repository_investigation import compact_observation

    directories = [f"dir_{index}" for index in range(51)]
    row = {"id": "evidence-1", "level": 1, "result": {"ok": True, "directories": directories}}

    preview = compact_observation(row)

    assert preview["result"]["directories"] == directories[:50]
    assert preview["result"]["directories_truncated"] is True
    assert row["result"]["directories"] == directories


def test_coding_inspection_has_no_investigator_round_trips_at_child_limit(mode_gateway):
    gateway, workflow = mode_gateway
    supervisor = workflow.lane.execution_supervisor
    supervisor.config = supervisor.config.model_copy(update={"max_children_per_task": 0})
    gateway._coding_agent = SimpleNamespace(
        active_engine_mode="internal",
        for_assignment=lambda **_: pytest.fail("An inspect batch must execute on the parent"),
    )
    decisions = []
    for batch in range(21):
        calls = []
        for index in range(3):
            path = f"dependency_{batch}_{index}.py"
            (gateway.root / path).write_text(f"value = {batch * 3 + index}\n")
            calls.append(evidence_call(path, paths=[path]))
        decisions.append(inspection(None, *calls))
    decisions.append({"action": "diagnose", "reason": "The last dependency is the cause",
                      "root_cause": "The dependency returns the old value", "cause_evidence": ["evidence-63"]})
    model = Decisions(*decisions)
    model.with_tools = lambda *_: pytest.fail("Coding must not start a separate investigator")

    result = workflow.start("session", "Trace the dependency chain", mode="debug", llm=model)

    assert result.status == "success", result.message
    task = workflow.board.get_task(result.data["task_id"])
    state = task.mode_workflow
    assert (state["decision_count"], state["tool_operations"]) == (22, 63)
    assert len(state["evidence"]) == 63
    assert [row["id"] for row in state["evidence"]] == [f"evidence-{index}" for index in range(1, 64)]
    assert not workflow.board.list_tasks(parent_task_id=task.task_id)
    assert not supervisor.get_task(task.task_id).child_task_ids


def test_scoped_investigation_uses_no_child_slots(mode_gateway):
    gateway, workflow = mode_gateway
    supervisor = workflow.lane.execution_supervisor
    supervisor.config = supervisor.config.model_copy(update={"max_children_per_task": 0})
    gateway._coding_agent = SimpleNamespace(
        active_engine_mode="external",
        for_assignment=lambda **_: pytest.fail("Scoped reads must stay on the current task"),
    )
    model = Decisions(investigation("app.py", paths=["app.py"]),
                      {"action": "diagnose", "reason": "The code explains the result",
                       "root_cause": "Old handler value", "cause_evidence": ["evidence-1"]})
    result = workflow.start("session", "Investigate a missing source fact", mode="debug", llm=model)

    assert result.status == "success", result.message
    task_id = result.data["task_id"]
    assert not workflow.board.list_tasks(parent_task_id=task_id)
    assert not supervisor.get_task(task_id).child_task_ids


def test_coding_inspection_rereads_a_stale_source_changed_during_the_model_decision(mode_gateway):
    gateway, workflow = mode_gateway

    class SourceChanges(Decisions):
        def decide_sync(self, messages, schema):
            payload = super().decide_sync(messages, schema)
            if len(self.inputs) == 2:
                (gateway.root / "app.py").write_bytes(b"new value\n")
            return payload

    model = SourceChanges(
        inspection("app.py"), inspection("app.py"), inspection("app.py"),
        {"action": "diagnose", "reason": "The current source explains the result",
         "root_cause": "The source returns the new value", "cause_evidence": ["evidence-2"]},
    )
    result = workflow.start("session", "Read the current handler", mode="debug", llm=model)

    assert result.status == "success", result.message
    task = workflow.board.get_task(result.data["task_id"])
    previous, current = task.mode_workflow["evidence"]
    assert previous["id"] == "evidence-1" and previous["stale"]
    assert "content" not in previous["result"]
    assert current["id"] == "evidence-2" and current["result"]["content"] == "new value\n"
    from mana_agent.coding.file_evidence import store_for
    saved = store_for(gateway.root).read("app.py")
    assert saved is not None and saved["status"] == "current"
    assert model.inputs[-1]["reused_evidence_ids"] == ["evidence-2"]
    assert result.data["repository_observations"]["workflow_tool_operations"] == 2


def test_coding_inspection_reads_only_the_selected_follow_up_range(mode_gateway):
    gateway, workflow = mode_gateway
    content = [f"line {i}\n" for i in range(1, 132)]
    (gateway.root / "app.py").write_text("".join(content), newline="\n")
    model = Decisions(
        inspection("app.py"),
        inspection(None, evidence_call("tail", paths=["app.py"], start_line=121, end_line=129)),
        {"action": "diagnose", "reason": "The next range contains the result",
         "root_cause": "The ending establishes the result", "cause_evidence": ["evidence-2"]},
    )
    result = workflow.start("session", "Read the handler ending", mode="debug", llm=model)

    assert result.status == "success", result.message
    first, second = [row["result"] for row in model.inputs[-1]["evidence"]]
    assert (first["start_line"], first["end_line"], first["total_lines"]) == (1, 131, 131)
    assert first["complete"]
    assert (second["start_line"], second["end_line"], second["total_lines"]) == (121, 129, 131)
    assert second["content"] == "".join(content[120:129])


def test_coding_inspection_does_not_stamp_a_character_truncated_line(mode_gateway):
    gateway, _workflow = mode_gateway
    (gateway.root / "app.py").write_bytes(b"first\n" + b"x" * 16_000 + b"\nlast\n")
    request = EvidenceRequest.model_validate(evidence_call("source", paths=["app.py"]).args | {"tool": "read_file"})

    result = PlanService(gateway.root, llm=None).inspect(request)

    assert result["content_truncated"]
    assert (result["end_line"], result["total_lines"]) == (1, 3)
    assert result["source_evidence"]["excerpt"] == "first\n"


def test_coding_inspection_reuses_saved_layout_in_mixed_batch(mode_gateway, monkeypatch):
    gateway, workflow = mode_gateway
    gateway._autonomous_controller.config = AutonomousExecutionConfig(max_tool_calls=2)
    (gateway.root / "runtime").mkdir()
    layout = evidence_call("layout", "ls", reason="Locate the source directory")
    model = Decisions(
        inspection(None, layout),
        inspection(None, layout, evidence_call("source", paths=["app.py"])),
        {"action": "diagnose", "reason": "The layout and source are available",
         "root_cause": "The handler returns the old value", "cause_evidence": ["evidence-1", "evidence-2"]},
    )
    reads = []
    real_inspect = PlanService.inspect

    def inspect(service, request):
        reads.append(request.tool)
        return real_inspect(service, request)

    monkeypatch.setattr(PlanService, "inspect", inspect)

    result = workflow.start("session", "Explain where the old value comes from", mode="debug", llm=model)

    assert result.status == "success", result.message
    assert reads == ["ls", "read_file"]
    assert len(model.inputs) == 3
    assert model.inputs[-1]["reused_evidence_ids"] == ["evidence-1"]
    assert [item["id"] for item in model.inputs[-1]["evidence"]] == ["evidence-1", "evidence-2"]
    assert result.data["repository_observations"]["workflow_tool_operations"] == 2


@pytest.mark.parametrize("reuse", [False, True])
def test_repeated_repository_results_stop_inspection_and_leave_a_final_decision(mode_gateway, monkeypatch, reuse):
    from mana_agent.tools import repository

    repository_search = repository.repo_search
    durations = iter((11, 37, 23))

    def search_with_variable_duration(*args, **kwargs):
        return {**repository_search(*args, **kwargs), "duration_ms": next(durations)}

    monkeypatch.setattr(repository, "repo_search", search_with_variable_duration)
    gateway, workflow = mode_gateway
    gateway._autonomous_controller.config = AutonomousExecutionConfig(max_no_progress_cycles=2)
    queries = [
        inspection(None, evidence_call(query, "repo_search", paths=["app.py"], query=query))
        for query in (("before",) * 3 if reuse else ("before", "bef", "befo"))
    ]
    model = Decisions(*queries, {"action": "block", "reason": "The caller is still unknown"})

    result = workflow.start("session", "Find the caller of the handler", mode="debug", llm=model)

    assert result.data["phase"] == "blocked"
    assert "Repository reads stopped yielding new evidence" in result.message
    report = result.data["repository_observations"]
    assert report["evidence_ids"] == (["evidence-1"] if reuse else ["evidence-1", "evidence-2", "evidence-3"])
    assert report["workflow_tool_operations"] == (1 if reuse else 3)
    assert model.inputs[-1]["reused_evidence_ids"] == (["evidence-1"] if reuse else [])
    assert [turn["inspection_available"] for turn in model.inputs] == [True, True, True, False]


def test_cancel_during_scoped_investigation_selection_discards_late_reads(mode_gateway, monkeypatch):
    _, workflow = mode_gateway
    monkeypatch.setattr(PlanService, "inspect", lambda *_: pytest.fail("Cancelled task cannot read source"))

    class CancelledInvestigation(Decisions):
        def decide_sync(self, messages, schema):
            decision = super().decide_sync(messages, schema)
            task_id = self.inputs[-1]["task_id"]
            workflow.lane.cancel_tree(task_id)
            workflow.note_cancellation(task_id)
            return decision

    result = workflow.start("session", "Investigate app.py", mode="plan",
                            llm=CancelledInvestigation(investigation("app.py")))

    assert result.data["phase"] == "cancelled"
    assert workflow.board.get_task(result.data["task_id"]).mode_workflow["evidence"] == []


def test_cancel_during_coding_decision_discards_the_read_batch(mode_gateway, monkeypatch):
    _, workflow = mode_gateway
    monkeypatch.setattr(PlanService, "inspect", lambda *_: pytest.fail("A retired attempt cannot read files"))

    class CancelledDecision(Decisions):
        def decide_sync(self, messages, schema):
            decision = super().decide_sync(messages, schema)
            task_id = self.inputs[-1]["task_id"]
            workflow.lane.cancel_tree(task_id)
            workflow.note_cancellation(task_id)
            return decision

    result = workflow.start("session", "Inspect app.py", mode="debug", llm=CancelledDecision(inspection("app.py")))

    assert result.data["phase"] == "cancelled"
    state = workflow.board.get_task(result.data["task_id"]).mode_workflow
    assert state["decision_count"] == 1
    assert state.get("tool_operations", 0) == 0
    assert not state["evidence"]


@pytest.mark.parametrize(("second", "tool_budget", "detail"), [
    (evidence_call("second", paths=["test_app.py"], level=2, prior_evidence=["evidence-1"]), 2,
     "The next permitted level is 1"),
    (evidence_call("second", "list_files", paths=["tests/**/*.py"]), 2,
     "Discovery paths must name literal files or directories"),
    (evidence_call("second", "list_files", paths=["/"]), 2,
     "Discovery paths must name literal files or directories"),
    (evidence_call("second", "list_files", paths=["runtime/../docs"]), 2,
     "Discovery paths must name literal files or directories"),
    (evidence_call("second", "list_files", paths=["./.env/"]), 2,
     "Protected repository paths are unavailable"),
    (evidence_call("second", "list_files", level=4), 2, "The next permitted level is 1"),
    (evidence_call("second", "list_files", level=4, reason=" "), 2, "Provide a reason for the requested level-4 scope"),
    (evidence_call("second", "repo_search", paths=["."], query="before"), 2,
     "Use list_files to list top-level files or select a narrower path."),
    (evidence_call("second", "repo_search", query="before"), 2, "Supply literal paths or a targeted glob"),
    (evidence_call("second", "repo_search", query="before", glob="**/*.py"), 2,
     "Repository-wide discovery requires an authorized level 4"),
    (evidence_call("second", "ls", paths=["docs"]), 2, "Send only tool ls"),
    (evidence_call("second", "repo_search", level=4, query="before", initial_repository_scope="explicit_audit"), 2,
     "Investigation reads must stay inside the selected paths"),
    (evidence_call("second", paths=[".env"]), 2, "Protected repository paths are unavailable"),
    (evidence_call("second", "apply_patch", patch="unauthorized"), 2, "Invalid ModeDecision"),
])
def test_investigation_batch_rejects_all_reads_if_any_selection_is_invalid(
    mode_gateway, monkeypatch, second, tool_budget, detail,
):
    gateway, workflow = mode_gateway
    gateway._autonomous_controller.config = AutonomousExecutionConfig(max_tool_calls=tool_budget)
    calls = []
    monkeypatch.setattr(PlanService, "inspect", lambda _, request: calls.append(request))
    selected = (investigation("Inspect app.py", evidence_call("first", paths=["app.py"]), second, paths=["app.py"])
                if second.args.get("initial_repository_scope") else inspection("app.py", second))
    model = Decisions(selected)

    result = workflow.start("session", "Inspect two files", mode="plan", llm=model)

    assert result.data["phase"] == "blocked"
    assert detail in result.message
    assert not calls


@pytest.mark.parametrize("mode", ["plan", "debug"])
def test_over_budget_read_batch_returns_control_without_a_partial_dispatch(mode_gateway, monkeypatch, mode):
    gateway, workflow = mode_gateway
    gateway._autonomous_controller.config = AutonomousExecutionConfig(max_tool_calls=1)
    seen = []
    inspect = PlanService.inspect

    def record(service, request):
        seen.append(request.paths)
        return inspect(service, request)

    monkeypatch.setattr(PlanService, "inspect", record)
    calls = [evidence_call("first", paths=["app.py"]), evidence_call("second", paths=["test_app.py"])]
    final = draft() if mode == "plan" else {
        "action": "diagnose", "reason": "Observed the cause", "root_cause": "Old handler value",
        "cause_evidence": ["evidence-1"],
    }
    oversized = (investigation("Compare two files", *calls, paths=["app.py", "test_app.py"])
                 if mode == "plan" else inspection(None, *calls))
    model = Decisions(oversized, inspection("app.py"), final)

    result = workflow.start("session", "Compare app.py with test_app.py", mode=mode, llm=model, no_code=True, save=False)

    assert result.status == "success", result.message
    assert model.inputs[1]["rejected_inspection_batch"] == {"required": 2, "remaining": 1}
    assert seen == [("app.py",)]
    assert result.data["repository_observations"]["workflow_tool_operations"] == 1


@pytest.mark.parametrize(("first", "second"), [
    ({"paths": ["runtime"]}, {"paths": ["./runtime/"]}),
    ({}, {"paths": ["."]}),
])
def test_investigation_list_files_deduplicates_aliases_before_dispatch(mode_gateway, first, second):
    gateway, workflow = mode_gateway
    gateway._autonomous_controller.config = AutonomousExecutionConfig(max_tool_calls=1)
    (gateway.root / "runtime").mkdir()
    (gateway.root / "runtime" / "handler.py").write_text("pass\n")
    model = Decisions(
        inspection(None, evidence_call("first", "list_files", **first), evidence_call("second", "list_files", **second)),
        {"action": "diagnose", "reason": "Inspected the layout", "uncertainty": "File contents are unknown"},
    )

    result = workflow.start("session", "List the files", mode="debug", llm=model)

    assert result.status == "success", result.message
    assert model.inputs[1]["deduplicated_inspection_requests"] == 1
    assert result.data["repository_observations"]["workflow_tool_operations"] == 1


def test_investigation_list_files_distinguishes_audit_from_shallow_scope():
    from mana_agent.agent.plan_service import FileListEvidence

    shallow = FileListEvidence(tool="list_files", level=1, reason="List top-level files")
    audit = FileListEvidence(tool="list_files", level=4, reason="Audit repository files")

    assert shallow.fingerprint != audit.fingerprint


def test_investigation_batch_resume_uses_completed_observations(mode_gateway, monkeypatch):
    from mana_agent.multi_agent.agents.tool_runner_agent import ToolRunnerAgent

    gateway, workflow = mode_gateway
    (gateway.root / "test_app.py").write_text("assert handler()\n")
    calls = []
    real_dispatch = ToolRunnerAgent.execute

    def dispatch(runner, request, implementation):
        path = request.arguments["paths"][0]
        calls.append(path)
        if len(calls) == 2:
            raise PermissionError("Tool dispatch was interrupted")
        return real_dispatch(runner, request, implementation)

    monkeypatch.setattr(ToolRunnerAgent, "execute", dispatch)
    model = Decisions(
        inspection("app.py", evidence_call("second", paths=["test_app.py"])),
        inspection("test_app.py"),
        {"action": "diagnose", "reason": "Both files explain the issue", "root_cause": "Old handler value",
         "cause_evidence": ["evidence-1", "evidence-2"]},
    )
    gateway._entry_router.llm = model

    request = "Inspect the old handler in app.py and compare its behavior with test_app.py"
    session = gateway._workspaces.store.get_session("session")
    reservation = workflow.lane.reserve(normalized_intent=request, lane_id=LaneId.RESEARCH,
                                        session_id="session", workspace_id=session.workspace_id,
                                        repository_id=session.primary_repository_id)
    workflow.lane.start(reservation)
    blocked = workflow.start("session", request, task_id=reservation.execution.task_id, mode="debug",
                             workflow=workflow_choice(mode="debug", effect="read"))
    assert blocked.data["phase"] == "blocked"
    task_id = blocked.data["task_id"]
    saved = workflow.board.get_task(task_id).mode_workflow
    assert [item["id"] for item in saved["evidence"]] == ["evidence-1"]
    # Reproduce a checkpoint saved before the original request was handed to the mode model.
    for key in ("request", "resolved_request", "conversation_context"):
        saved.pop(key)
    saved["goal"] = saved["coding_decision"]["objective"] = "H"
    saved["coding_decision"]["clarification"] = "What should I investigate?"
    workflow.board.update_task(task_id, mode_workflow=saved)

    resumed = workflow.retry(task_id)

    assert resumed.status == "success", resumed.message
    assert calls == ["app.py", "test_app.py", "test_app.py"]
    assert model.inputs[1]["evidence_levels"] == {"evidence-1": 1}
    assert [item["id"] for item in model.inputs[2]["evidence"]] == ["evidence-1", "evidence-2"]
    assert model.inputs[1]["request"] == request
    assert "clarification" not in model.inputs[1]["coding_workflow"]
    assert resumed.data["task_id"] == task_id
    state = workflow.board.get_task(task_id).mode_workflow
    assert (state["decision_count"], state["tool_operations"]) == (3, 3)


def test_responses_provider_investigation_uses_only_coding_decisions(mode_gateway, monkeypatch):
    from mana_agent.llm.capabilities import ModelProfile, observation
    from mana_agent.llm.engine import NativeLLMEngine

    _, workflow = mode_gateway
    requests = []
    decisions = iter([investigation("app.py"), draft()])

    class Adapter:
        async def generate(self, request):
            requests.append(request)
            assert request.response_schema
            return ModelResponse(content=json.dumps({"decision": next(decisions)}))

    facts = {name: observation(value, source="provider", confidence=1) for name, value in {
        "input_text": True, "output_text": True, "tool_calling": True, "native_structured_output": True,
        "programmatic_tool_calling": True, "context_window": 65536, "max_output_tokens": 1024,
    }.items()}
    profile = ModelProfile(provider="openai", model_id="test-model", facts=facts)
    model = NativeLLMEngine(provider="openai", model="test-model", api_key="fixture",
                            base_url="https://example.invalid", endpoint="responses", adapter=Adapter())
    monkeypatch.setattr(model, "profile", lambda *_: profile)
    result = workflow.start("session", "Investigate app.py", mode="plan", llm=model, no_code=True, save=False)

    assert result.status == "success", result.message
    assert len(requests) == 2


def test_exact_patch_operations_and_protected_paths(tmp_path):
    (tmp_path / "app.py").write_text("before\n")
    step = PlanStep(step_id="fix", instruction="Fix the handler", changes={"app.py": ["update"]},
                    acceptance_criteria=["Handler succeeds"])
    approval_patch = "*** Begin Patch\n*** Update File: app.py\n@@\n-before\n+after\n*** End Patch"
    assert validate_step_patch(tmp_path, step, approval_patch) == [("app.py", "update")]
    for material in (approval_patch.replace("app.py", "other.py"),
                     "*** Begin Patch\n*** Delete File: app.py\n*** End Patch"):
        with pytest.raises(PermissionError):
            validate_step_patch(tmp_path, step, material)
    (tmp_path / "app.py").unlink()
    (tmp_path / "app.py").symlink_to(tmp_path / "another.py")
    with pytest.raises(ValueError, match="Symbolic links"):
        validate_step_patch(tmp_path, step, approval_patch)


def test_planning_without_a_model_fails_closed(tmp_path):
    with pytest.raises(RuntimeError, match="native decision model"):
        PlanService(tmp_path, llm=None).next_decision("plan", {"request": "change a thing"})


def test_scoped_search_excludes_unrelated_file(tmp_path):
    (tmp_path / "related.py").write_text("target\n")
    (tmp_path / "unrelated.py").write_text("target\n")
    service = PlanService(tmp_path, llm=None)
    result = service.inspect(EvidenceRequest(tool="repo_search", level=1, paths=["related.py"],
                                             query="target", reason="Reported file"))
    assert [match["file"] for match in result["matches"]] == ["related.py"]


def test_revision_supersedes_the_previous_approval(mode_gateway):
    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions(draft(), draft())
    initial = workflow.start("session", "Fix the handler", save=False)
    old_id = initial.data["inbox_id"]
    workflow.respond("session", old_id, ResponseOperation.DENY,
                     frontend="cli", comment="Revise plan:\nRetain the existing public method")
    revised = workflow.wait_for_response(initial.data["task_id"], old_id, timeout=ci_wait_seconds(8))
    assert revised.data["revision"] == 2
    assert revised.data["digest"] != initial.data["digest"]
    with pytest.raises(PermissionError):
        workflow.respond("session", old_id, ResponseOperation.APPROVE, frontend="cli")
    assert (gateway.root / "app.py").read_text() == "before\n"


@pytest.mark.parametrize("backend", ["internal", "external"])
def test_backend_patch_cannot_write_an_unapproved_file(mode_gateway, backend):
    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions(draft())
    (gateway.root / "other.py").write_text("before\n")
    patch = "*** Begin Patch\n*** Update File: other.py\n@@\n-before\n+after\n*** End Patch"
    gateway._coding_agent = SimpleNamespace(generate=lambda *a, **kw: {
        "status": "completed", "backend": backend, "output": json.dumps({"patch": patch}),
    })
    result = workflow.start("session", "Fix the handler", save=False)
    key = result.data["inbox_id"]
    workflow.respond("session", key, ResponseOperation.APPROVE, frontend="cli")
    final = workflow.wait_for_response(result.data["task_id"], key, timeout=ci_wait_seconds(8))
    assert final.data["phase"] == "blocked"
    assert "outside step" in final.message
    assert (gateway.root / "other.py").read_text() == "before\n"


def test_cancelled_task_discards_a_late_coding_proposal(mode_gateway):
    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions(draft())
    result = workflow.start("session", "Fix the handler", save=False)
    task_id = result.data["task_id"]

    def propose(*args, **kwargs):
        workflow.lane.cancel_tree(task_id)
        workflow.note_cancellation(task_id)
        patch = "*** Begin Patch\n*** Update File: app.py\n@@\n-before\n+after\n*** End Patch"
        return {"status": "completed", "output": json.dumps({"patch": patch})}

    gateway._coding_agent = SimpleNamespace(generate=propose)
    key = result.data["inbox_id"]
    workflow.respond("session", key, ResponseOperation.APPROVE, frontend="cli")
    final = workflow.wait_for_response(task_id, key, timeout=ci_wait_seconds(8))
    assert final.data["phase"] == "cancelled"
    assert (gateway.root / "app.py").read_text() == "before\n"


def test_steering_requests_a_new_revision_before_a_write(mode_gateway):
    from mana_agent.execution.steering import SteeringCoordinator, SteeringKind, SteeringScope, SteeringSubmission

    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions(draft(), draft())
    result = workflow.start("session", "Fix the handler", save=False)
    task_id = result.data["task_id"]
    key = result.data["inbox_id"]
    original = workflow._steering

    def add_steering(task, state, plan, step, service):
        durable = workflow.lane.execution_supervisor.get_task(task)
        SteeringCoordinator(workflow.lane.execution_supervisor).submit(SteeringSubmission(
            execution_id=task, session_id="session", attempt_id=durable.attempt_id,
            generation=durable.attempt_generation, request_id="scope-change",
            text="Change the plan to keep the old handler as well",
            kind=SteeringKind.SCOPE_CHANGE, scope=SteeringScope.EXECUTION, requires_approval=True,
        ), authenticated_session_id="session")
        return original(task, state, plan, step, service)

    workflow._steering = add_steering
    workflow.respond("session", key, ResponseOperation.APPROVE, frontend="cli")
    final = workflow.wait_for_response(task_id, key, timeout=ci_wait_seconds(8))
    assert final.data["phase"] == "awaiting_approval", final.message
    assert final.data["revision"] == 2
    assert final.data["inbox_id"] != key
    assert (gateway.root / "app.py").read_text() == "before\n"


def test_debug_repair_uses_causal_evidence_and_runs_the_focused_check(mode_gateway, monkeypatch):
    from mana_agent.approval.policy import set_approval_mode

    set_approval_mode("full_access")
    gateway, workflow = mode_gateway
    correction = draft()
    correction.update(action="repair", root_cause="The handler emits the invalid value.",
                      cause_evidence=["evidence-1"])
    gateway._entry_router.llm = Decisions(
        inspection("app.py"),
        correction,
        {"disposition": "in_scope", "reason": "The patch changes the invalid value"},
    )
    patch = "*** Begin Patch\n*** Update File: app.py\n@@\n-before\n+after\n*** End Patch"
    gateway._coding_agent = SimpleNamespace(generate=lambda *a, **kw: {
        "status": "completed", "output": json.dumps({"patch": patch}),
    })
    checks = []

    async def verify(root, command, **kwargs):
        checks.append(command.argv)
        return {"passed": (root / "app.py").read_text() == "after\n", "exit_code": 0, "output": "after"}

    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_isolated_verification", verify)
    final = workflow.start("session", "Fix the handler at app.py:1", mode="debug", repair=True)
    assert final.status == "success", final.message
    assert "invalid value" in final.message
    assert checks == [("python", "app.py")]


@pytest.mark.parametrize("case", [
    "unknown_diagnosis", "unknown_repair", "diagnosis_only", "repeated_unknown", "provider_timeout", "stale_after_correction",
])
def test_debug_corrects_evidence_after_inspection_stops(mode_gateway, monkeypatch, case):
    import asyncio
    from mana_agent.approval.policy import set_approval_mode
    from mana_agent.llm.capabilities import ModelProfile, observation
    from mana_agent.llm.engine import NativeLLMEngine
    from mana_agent.llm.messages import ToolCall
    from mana_agent.services.execution_event_hub import conversation_events_path

    set_approval_mode("full_access")
    gateway, workflow = mode_gateway
    gateway._autonomous_controller.config = AutonomousExecutionConfig(max_no_progress_cycles=2)
    repair = draft()
    repair.update(action="repair", root_cause="The handler emits the old value.", cause_evidence=["evidence-1"])
    repair["draft"]["steps"][0]["changes"] = [{"path": "app.py", "operations": ["update"]}]
    bad_citation = "api_key=unrecognized-private-reference" if case == "provider_timeout" else "evidence-999"
    if case in {"unknown_diagnosis", "diagnosis_only"}:
        rejected = {
            "action": "diagnose", "reason": "The read shows the old value.", "root_cause": repair["root_cause"],
            "cause_evidence": ["evidence-1" if case == "diagnosis_only" else bad_citation],
        }
    else:
        rejected = {**repair, "cause_evidence": [bad_citation]}
    read = inspection("app.py")
    corrected = rejected if case == "repeated_unknown" else repair
    actions = iter([read, read, read, rejected, corrected])
    requests = []

    class Adapter:
        async def generate(self, request):
            requests.append(request)
            if not request.tools:
                return ModelResponse(content=json.dumps({"disposition": "in_scope", "reason": "Only app.py changed"}))
            if case == "provider_timeout" and len(requests) == 5:
                raise asyncio.TimeoutError()
            if case == "stale_after_correction" and len(requests) == 5:
                (gateway.root / "app.py").write_text("changed during the model request\n")
            return ModelResponse(tool_calls=[ToolCall(
                id=f"decision-{len(requests)}", name="record_decision", args={"decision": next(actions)},
            )])

    profile = ModelProfile(provider="openrouter", model_id="anthropic/claude-haiku-5.5", facts={
        name: observation(value, source="provider", confidence=1) for name, value in {
            "tool_calling": True, "input_text": True, "output_text": True, "native_structured_output": True,
            "context_window": 65536, "max_output_tokens": 1024,
        }.items()
    })
    model = NativeLLMEngine(provider=profile.provider, model=profile.model_id, api_key="fixture",
                            base_url="https://example.invalid", endpoint="anthropic_messages", adapter=Adapter())
    monkeypatch.setattr(model, "profile", lambda *_a, **_kw: profile)
    gateway._entry_router.llm = model
    proposals, checks = [], []

    def propose(*args, **kwargs):
        proposals.append(kwargs["execution_mode"])
        patch = "*** Begin Patch\n*** Update File: app.py\n@@\n-before\n+after\n*** End Patch"
        return {"status": "completed", "output": json.dumps({"patch": patch})}

    async def verify(root, command, **kwargs):
        checks.append(command.argv)
        return {"passed": (root / "app.py").read_text() == "after\n", "exit_code": 0, "output": "after"}

    gateway._coding_agent = SimpleNamespace(generate=propose)
    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_isolated_verification", verify)
    result = workflow.start("session", "Fix the handler at app.py:1", mode="debug", repair=True,
                            workflow=workflow_choice(mode="debug"), source_message_ids=("user-1",))

    mode_requests = [request for request in requests if request.tools]
    assert len(mode_requests) == 5
    assert mode_requests[3].tools == mode_requests[4].tools
    stopped = json.loads(mode_requests[3].messages[1].content)
    assert stopped["inspection_stop"] == "Repository reads stopped yielding new evidence."
    assert stopped["inspection_available"] is False
    assert stopped["evidence_levels"] == {"evidence-1": 1}
    correction = mode_requests[4].messages[-1].content
    expected_error = (
        "The user requested a repair." if case == "diagnosis_only"
        else "cause_evidence must contain only exact observation IDs"
    )
    assert expected_error in correction
    assert bad_citation not in correction
    if case != "diagnosis_only":
        assert 'Valid references for this field: ["evidence-1"]' in correction
    task = workflow.board.get_task(result.data["task_id"])
    events = conversation_events_path(task.primary_repository_id, task.session_id).read_text()
    diagnostics = [event["metadata"]["decision_validation"] for line in events.splitlines()
                   if (event := json.loads(line))["type"] == "model.decision.rejected" and event["task_id"] == task.task_id]
    assert diagnostics[0]["correction_attempt"] == 0
    assert not diagnostics[0]["final"]
    if case != "diagnosis_only":
        assert diagnostics[0]["code"] == "mode_unknown_evidence_reference"
        assert diagnostics[0]["field"] == "cause_evidence"
        assert diagnostics[0]["available_refs"] == ["evidence-1"]
        assert diagnostics[0]["expected_format"] == "observation ID from evidence_levels"
        if case == "provider_timeout":
            assert diagnostics[0]["rejected_id"].startswith("<malformed reference ")
            assert "unrecognized-private-reference" not in events
        else:
            assert diagnostics[0]["rejected_id"] == bad_citation
    report = result.data["repository_observations"]
    if case == "stale_after_correction":
        assert result.data["phase"] == "blocked", result.message
        assert expected_error in result.message
        assert not proposals and not checks
        assert (gateway.root / "app.py").read_text() == "changed during the model request\n"
        return

    assert report["evidence_ids"] == ["evidence-1"]
    if case in {"repeated_unknown", "provider_timeout"}:
        assert result.data["phase"] == "blocked", result.message
        assert report["workflow_tool_operations"] == 1
        assert ("timed out" if case == "provider_timeout" else expected_error) in result.message
        assert bad_citation not in result.message
        assert not proposals and not checks
        assert len(diagnostics) == 2
        assert diagnostics[1]["correction_attempt"] == 1
        assert diagnostics[1]["final"]
        assert diagnostics[1]["final_reason"]
    else:
        assert len(diagnostics) == 1
        assert result.status == "success", result.message
        assert result.data["changed_files"] == ["app.py"]
        assert proposals == ["read_only"]
        assert checks == [("python", "app.py")]


def test_scoped_investigation_accepts_nested_request_arrays_in_strict_json():
    from mana_agent.agent.plan_service import InvestigationScope, ModeDecision

    decision = investigation("Explain handler behavior",
        evidence_call("source", paths=["src/app.py"]),
        evidence_call("callers", "repo_search", paths=["src"], query="handler"), paths=["src"])
    result = ModeDecision.model_validate_json(json.dumps({"decision": decision}), strict=True,
        context={"investigation_scope": InvestigationScope({})})

    assert result.decision.paths == ("src",)
    assert [item.paths for item in result.decision.requests] == [("src/app.py",), ("src",)]


def test_checkout_git_verification_is_invalid_before_docker(mode_gateway, monkeypatch):
    import asyncio

    import mana_agent.gateway.mode_workflow as mode_module
    from mana_agent.agent.mode import VerificationCommand

    gateway, workflow = mode_gateway
    decision = draft()
    decision["draft"]["steps"].insert(0, {"step_id": "branch", "instruction": "Check the current branch",
        "verification": [{"argv": ["git", "rev-parse", "--abbrev-ref", "HEAD"]}],
        "acceptance_criteria": ["The expected branch is active"]})
    real_which = mode_module.shutil.which
    monkeypatch.setattr(mode_module.shutil, "which",
        lambda name, *a, **kw: pytest.fail("Checkout checks must fail before Docker lookup") if name == "docker"
        else real_which(name, *a, **kw))

    result = workflow.start("session", "Fix the handler", mode="auto", repair=True,
                            workflow=workflow_choice(), llm=Decisions(decision))
    assert result.data["phase"] == "blocked"
    assert "source snapshot without .git" in result.message
    assert result.data["changed_files"] == []
    # A saved revision can still be decoded. Its stale checkout command gets
    # the targeted runtime error instead of a missing-image diagnosis.
    with pytest.raises(mode_module.VerificationUnavailable, match=r"no \.git metadata"):
        asyncio.run(mode_module.run_isolated_verification(gateway.root,
            VerificationCommand(argv=("git", "rev-parse", "--abbrev-ref", "HEAD")), task_id="legacy"))


@pytest.mark.parametrize("setup_exit", [0, 7])
@pytest.mark.parametrize("argv", [("ctest",), ("pytest", "-v", "test_app.py")])
def test_adaptive_coding_verification_runs_setup_in_the_same_snapshot(tmp_path, monkeypatch, setup_exit, argv):
    import asyncio

    import mana_agent.execution.providers.local_docker as docker
    import mana_agent.gateway.mode_workflow as mode_module
    from mana_agent.coding.adaptive import AdaptiveVerificationCommand
    from mana_agent.execution.models import ExecutionResult, NetworkMode

    root = tmp_path.resolve()
    (root / "app.py").write_text("source\n")
    (root / "nested").mkdir()
    calls = []
    cleanups = []

    def run(argv, **kwargs):
        return SimpleNamespace(stdout=b"app.py\0" if argv[0] == "git" else "fixture-image", returncode=0)

    class Provider:
        docker_binary = "docker"
        default_image = "fixture"

        async def provision(self, spec):
            assert spec.network.mode == NetworkMode.DENY_ALL and spec.read_only_root
            assert spec.repository_source != root
            return spec.repository_source

        async def start(self, handle):
            return handle

        async def execute(self, handle, request):
            calls.append(request.argv)
            assert request.cwd == "nested"
            assert (handle / request.environment["TMPDIR"].removeprefix("/workspace/")).is_dir()
            if request.argv == ["make"]:
                (handle / "build-marker").touch()
                exit_code = setup_exit
                stdout = ""
            else:
                assert (handle / "build-marker").is_file()
                exit_code = 0
                stdout = ("test_app.py::test_handler PASSED [100%]\n"
                          "=================== 1 passed in 0.10s ===================\n"
                          if argv[0] == "pytest" else "")
            return ExecutionResult(exit_code=exit_code, stdout=stdout, started_at=utc_now(), completed_at=utc_now(),
                                   provider="fixture", sandbox_id="fixture")

        async def cleanup(self, handle):
            cleanups.append(handle)

    monkeypatch.setattr(mode_module.shutil, "which", lambda name: "/bin/docker")
    monkeypatch.setattr(mode_module.subprocess, "run", run)
    monkeypatch.setattr(docker, "LocalDockerProvider", Provider)
    result = asyncio.run(mode_module.run_isolated_verification(root,
        AdaptiveVerificationCommand(argv=argv, cwd="nested", setup_argv=(("make",),)), task_id="fixture"))

    assert result["passed"] is (setup_exit == 0)
    assert result["exit_code"] == (None if setup_exit else 0)
    assert result["setup_receipts"][0]["exit_code"] == setup_exit
    assert calls == ([["make"]] if setup_exit else [["make"], list(argv)])
    if setup_exit == 0 and argv[0] == "pytest":
        assert result["test_execution"]["complete_files"] == ["nested/test_app.py"]
    assert len(cleanups) == 1
    assert not (root / "build-marker").exists()


@pytest.mark.parametrize("revised_outcome", [
    "patch_pending", "complete", "lost_required_check", "requires_pre_patch", "repeats_pre_patch",
])
def test_unavailable_pre_patch_verification_allows_model_directed_repair(mode_gateway, monkeypatch, revised_outcome):
    import mana_agent.gateway.mode_workflow as mode_module
    from mana_agent.approval.policy import set_approval_mode

    set_approval_mode("full_access")
    gateway, workflow = mode_gateway
    precheck = {"step_id": "baseline", "instruction": "Confirm the diagnostic",
        "verification": [{"argv": ["python", "baseline.py"], "expected": "fail", "output_marker": "old value"}],
        "acceptance_criteria": ["The baseline diagnostic is reproduced"]}
    first_plan = draft()
    first_plan.update(action="repair", root_cause="The handler emits the old value", cause_evidence=["evidence-1"])
    first_plan["draft"]["steps"].insert(0, precheck)
    first_plan["draft"]["steps"][1]["depends_on"] = ["baseline"]
    revised = draft()
    revised.update(action="repair", root_cause=first_plan["root_cause"], cause_evidence=["evidence-1"],
                   uncertainty="The baseline command could not run")
    if revised_outcome == "lost_required_check":
        revised["draft"]["steps"][-1]["verification"] = [{"argv": ["python", "unrelated.py"]}]
    if revised_outcome == "requires_pre_patch":
        revised = {"action": "block", "reason": "The requested baseline must run before editing."}
    if revised_outcome == "repeats_pre_patch":
        revised = first_plan
    model = Decisions(inspection("app.py"), first_plan, revised,
                      {"disposition": "in_scope", "reason": "Only the handler changes"})
    gateway._entry_router.llm = model
    operations = []
    patch = "*** Begin Patch\n*** Update File: app.py\n@@\n-before\n+after\n*** End Patch"

    def propose(*args, **kwargs):
        operations.append("patch")
        return {"status": "completed", "output": json.dumps({"patch": patch})}

    async def verify(root, command, **kwargs):
        operations.append(command.argv[-1])
        if command.argv[-1] == "baseline.py":
            assert (root / "app.py").read_text() == "before\n"
        else:
            assert (root / "app.py").read_text() == "after\n"
        if command.argv[-1] == "baseline.py" or revised_outcome == "patch_pending":
            raise mode_module.VerificationUnavailable("Docker image missing")
        return {"passed": True, "exit_code": 0, "output": "checked"}

    gateway._coding_agent = SimpleNamespace(generate=propose)
    monkeypatch.setattr(mode_module, "run_isolated_verification", verify)
    result = workflow.start("session", "Fix the handler", mode="debug", repair=True,
                            workflow=workflow_choice(mode="debug"))

    review = model.inputs[2]
    assert review["verification_unavailable"]["command"]["argv"] == ["python", "baseline.py"]
    assert review["verification_failure"] is None
    assert review["allowed_actions"] == ["block", "clarify", "repair"]
    assert [item["id"] for item in review["evidence"]] == ["evidence-1"]
    if revised_outcome in {"lost_required_check", "requires_pre_patch", "repeats_pre_patch"}:
        assert result.data["phase"] == "blocked"
        assert operations == ["baseline.py"]
        assert result.data["changed_files"] == []
        assert result.data["repository_observations"]["evidence_ids"] == ["evidence-1"]
        expected = {"lost_required_check": "required regression checks", "requires_pre_patch": "before editing",
                    "repeats_pre_patch": "Put the required isolated checks after the changes"}
        assert expected[revised_outcome] in result.message
    else:
        assert operations == ["baseline.py", "patch", "app.py"]
        assert result.data["changed_files"] == ["app.py"]
        assert result.data["goal_satisfied"] is (revised_outcome == "complete")
        if revised_outcome == "patch_pending":
            assert "**Verification pending.**" in result.message
            assert result.data["verification"] == []


def test_missing_verification_image_reports_applied_changes_and_can_resume(mode_gateway, monkeypatch):
    import mana_agent.gateway.mode_workflow as mode_module
    from mana_agent.approval.policy import set_approval_mode

    set_approval_mode("full_access")
    gateway, workflow = mode_gateway
    subprocess.run(["git", "init", "-q"], cwd=gateway.root, check=True)
    plan = draft()
    apply_step, verify_step = plan["draft"]["steps"]
    apply_step["verification"] = verify_step["verification"]
    plan["draft"]["steps"] = [apply_step]
    gateway._entry_router.llm = Decisions(
        inspection("app.py"), plan, {"disposition": "in_scope", "reason": "Matches the step"},
    )
    patch = "*** Begin Patch\n*** Update File: app.py\n@@\n-before\n+after\n*** End Patch"
    proposals, activity = [], []

    def propose(*args, **kwargs):
        proposals.append(patch)
        return {"status": "completed", "output": json.dumps({"patch": patch})}

    gateway._coding_agent = SimpleNamespace(generate=propose)
    real_run = subprocess.run
    real_which = mode_module.shutil.which

    def run(argv, **kwargs):
        if argv[:3] == ["docker", "image", "inspect"]:
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr="No such image")
        return real_run(argv, **kwargs)

    monkeypatch.setattr(mode_module.subprocess, "run", run)
    monkeypatch.setattr(mode_module.shutil, "which",
                        lambda name, *args, **kwargs: "/fixture/docker" if name == "docker"
                        else real_which(name, *args, **kwargs))
    monkeypatch.setattr(mode_module, "emit_activity", lambda event, **fields: activity.append(fields))

    blocked = workflow.start("session", "Fix the handler", mode="auto", repair=True, workflow=workflow_choice())
    task_id = blocked.data["task_id"]
    assert blocked.status == "error"
    assert blocked.data["phase"] == "blocked"
    assert blocked.data["goal_satisfied"] is False
    assert blocked.data["changed_files"] == ["app.py"]
    assert blocked.data["verification"] == []
    assert blocked.data["repository_observations"]["evidence_ids"] == ["evidence-1"]
    assert (gateway.root / "app.py").read_text() == "after\n"
    assert blocked.message.startswith("Changed `app.py`.\n\n**Verification pending.**")
    assert "local image `python:3.12`" in blocked.message
    assert f"`/task resume {task_id}`" in blocked.message
    assert "The handler returns the wrong value" not in blocked.message
    assert "evidence-1" not in blocked.message
    assert "('python', 'app.py')" not in blocked.message
    described = workflow.describe(workflow.board.get_task(task_id))
    assert described.status == blocked.status
    assert described.data == blocked.data
    assert described.message == blocked.message
    pending = next(record for record in activity if record["title"] == "Verification pending")
    assert pending["status"] == "unverified"
    assert pending["metadata"]["verification_status"] == "not_run"
    assert "('python', 'app.py')" in pending["detail"]
    assert pending["operation_id"] == next(record["operation_id"] for record in activity
                                           if record["title"] == "Running verification command")

    async def verify(root, command, **kwargs):
        assert command.argv == ("python", "app.py")
        assert (root / "app.py").read_text() == "after\n"
        return {"passed": True, "exit_code": 0, "output": "checked"}

    monkeypatch.setattr(mode_module, "run_isolated_verification", verify)
    resumed = workflow.retry(task_id)
    assert resumed.status == "success", resumed.message
    assert resumed.message == "Changed `app.py`. All required verification checks passed."
    assert proposals == [patch]


def test_resuming_failed_verification_does_not_replay_a_completed_patch(mode_gateway, monkeypatch):
    from mana_agent.approval.policy import set_approval_mode

    set_approval_mode("full_access")
    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions(draft(), {"disposition": "in_scope", "reason": "Matches the step"})
    patch = "*** Begin Patch\n*** Update File: app.py\n@@\n-before\n+after\n*** End Patch"
    proposals = []

    def propose(*_args, **_kwargs):
        proposals.append(patch)
        return {"status": "completed", "output": json.dumps({"patch": patch})}

    gateway._coding_agent = SimpleNamespace(generate=propose)
    outcomes = iter([False, True])

    async def verify(*_args, **_kwargs):
        passed = next(outcomes)
        return {"passed": passed, "exit_code": 0 if passed else 1, "output": "fixture result"}

    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_isolated_verification", verify)
    result = workflow.start("session", "Fix the handler", save=False)
    task_id, key = result.data["task_id"], result.data["inbox_id"]
    workflow.respond("session", key, ResponseOperation.APPROVE, frontend="cli")
    final = workflow.wait_for_response(task_id, key, timeout=ci_wait_seconds(8))
    assert final.status == "error"
    assert final.data["phase"] == "blocked", final.message
    assert final.data["verification"][-1]["exit_code"] == 1
    assert final.message.startswith("Changed `app.py`.\n\n**Verification failed.**")
    assert "Coding Activity" in final.message
    assert f"`/task resume {task_id}`" in final.message
    assert "fixture result" not in final.message
    assert "# Implementation Plan" not in final.message
    assert workflow.retry(task_id).status == "success"
    assert proposals == [patch]


@pytest.mark.parametrize("malformed", [False, True])
def test_batch_proposal_wakes_only_the_bound_step(mode_gateway, monkeypatch, malformed):
    from datetime import datetime, timedelta, timezone
    from mana_agent.approval.policy import set_approval_mode

    set_approval_mode("full_access")
    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions(draft(), {"disposition": "in_scope", "reason": "Only the handler changed"})
    gateway._bind_runtime_session = lambda _session_id: None
    gateway.background_processes = None
    gateway._autonomous_controller.batch_manager = SimpleNamespace(
        store=SimpleNamespace(get_job=lambda _: SimpleNamespace(
            expires_at=(datetime.now(timezone.utc) + timedelta(hours=1)).timestamp(),
            completed_at=datetime.now(timezone.utc).timestamp(),
        )),
    )
    driver = {}
    proposals = []
    monkeypatch.setattr("mana_agent.batch.watcher.ensure_batch_watcher", lambda *_a: None)
    monkeypatch.setattr("mana_agent.batch.operations.BatchOperationStore",
                        lambda _store: SimpleNamespace(load_run=lambda task_id: driver[task_id]))

    def propose(_prompt, *, gateway_task_id, batch_resume, **kwargs):
        proposals.append(gateway_task_id)
        if gateway_task_id not in driver:
            workflow.lane.checkpoint(gateway_task_id, boundary="before_batch")
            operation = {"task_id": gateway_task_id, "operation_id": "operation", "batch_id": "provider-job"}
            driver[gateway_task_id] = {"resume": batch_resume, "pending_operation": operation}
            return {"status": "waiting", "pending_operation": operation}
        patch = "*** Begin Patch\n*** Update File: app.py\n@@\n-before\n+after\n*** End Patch"
        if malformed:
            patch += "\n@@\n+unexpected\n*** End Patch"
        return {"status": "completed", "output": json.dumps({"patch": patch})}

    gateway._coding_agent = SimpleNamespace(_internal_engine=SimpleNamespace(model="fixture", provider="fixture"),
                                           generate=propose)

    async def verify(*_a, **_kw):
        return {"passed": True, "exit_code": 0, "output": "verified"}

    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_isolated_verification", verify)
    plan = workflow.start("session", "Fix the handler with Batch", save=False,
                          execution_policy={"mode": "batch", "required": True})
    task_id, item = plan.data["task_id"], plan.data["inbox_id"]
    approval_finished = Event()
    resume = workflow.resume

    def resume_approval(*args):
        try:
            return resume(*args)
        finally:
            approval_finished.set()

    monkeypatch.setattr(workflow, "resume", resume_approval)
    workflow.respond("session", item, ResponseOperation.APPROVE, frontend="cli")

    assert approval_finished.wait(15), "Approval did not reach the Batch wait"
    child_id = workflow.board.get_task(task_id).mode_workflow.get("batch_child")
    assert child_id
    waiting = gateway._lane_coordinator.execution_supervisor.get_task(child_id)
    assert waiting.parent_task_id == task_id
    assert waiting.state is ExecutionState.WAITING
    assert waiting.waiting_reason == "waiting_for_batch"
    assert (gateway.root / "app.py").read_text() == "before\n"
    with pytest.raises(PermissionError):
        workflow.resume_batch(task_id, child_id, "another operation", driver[child_id])
    workflow.resume_batch(task_id, child_id, "operation", driver[child_id])
    assert proposals == [child_id, child_id]
    state = workflow.board.get_task(task_id).mode_workflow
    if malformed:
        assert state["phase"] == "blocked"
        assert "premature *** End Patch at patch line 6" in state["result"]
        assert (gateway.root / "app.py").read_text() == "before\n"
    else:
        assert state["phase"] == "completed"
        assert (gateway.root / "app.py").read_text() == "after\n"


def test_checkout_change_blocks_execution_even_when_target_content_matches(mode_gateway):
    import subprocess

    gateway, workflow = mode_gateway
    subprocess.run(["git", "init", "--quiet", "--initial-branch=first"], cwd=gateway.root, check=True)
    gateway._entry_router.llm = Decisions(draft())
    result = workflow.start("session", "Fix the handler", save=False)
    subprocess.run(["git", "symbolic-ref", "HEAD", "refs/heads/second"], cwd=gateway.root, check=True)
    key = result.data["inbox_id"]
    workflow.respond("session", key, ResponseOperation.APPROVE, frontend="cli")
    final = workflow.wait_for_response(result.data["task_id"], key, timeout=ci_wait_seconds(8))
    assert final.data["phase"] == "blocked"
    assert "branch or base commit changed" in final.message
    assert (gateway.root / "app.py").read_text() == "before\n"


@pytest.mark.parametrize("outcome", ["approve", "deny", "expire", "stale"])
@pytest.mark.parametrize("main_review_enabled", [False, True], ids=["legacy", "main_coding_review"])
def test_adaptive_coding_resumes_exact_action_or_receives_denial(
    mode_gateway, monkeypatch, outcome, main_review_enabled,
):
    import getpass

    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
    from mana_agent.human_inbox.models import ResponseSubmission
    from mana_agent.llm.messages import validate_conversation

    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions()
    app = gateway.root / "app.py"
    (gateway.root / "notes.txt").write_bytes(b"independent source\n")
    subprocess.run(["git", "init", "--quiet"], cwd=gateway.root, check=True)
    subprocess.run(["git", "add", "app.py"], cwd=gateway.root, check=True)
    subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
                    "commit", "--quiet", "--message=fixture"], cwd=gateway.root, check=True)
    completions = []
    reviews = []

    class Main:
        model = "main-test-model"
        provider = "test-provider"

        def decide_sync(self, messages, schema):
            proposal = json.loads(messages[-1].content)
            reviews.append(proposal["point"])
            return main_review(proposal, "FINALIZE" if proposal["point"] == "completion" else "CONTINUE")

    if main_review_enabled:
        workflow.main_model = Main

    class Model:
        turns = 0

        async def generate(self, messages, *, continuation):
            validate_conversation(messages)
            self.turns += 1
            if self.turns == 1:
                patch = "*** Begin Patch\n*** Delete File: app.py\n*** End Patch"
                return SimpleNamespace(tool_calls=[
                    {"id": "delete", "name": "apply_patch", "args": {"patch": patch}},
                    {"id": "same-source", "name": "read_file", "args": {"path": "app.py"}},
                    {"id": "independent", "name": "read_file", "args": {"path": "notes.txt"}},
                    {"id": "too-early", "name": ISOLATED_CHECK_TOOL, "args": {"argv": ["python", "check.py"]}},
                ])
            receipts = {message.tool_call_id: json.loads(message.content) for message in messages if message.role == "tool"}
            assert receipts["too-early"]["executed"] == 0
            assert receipts["same-source"]["executed"] == 0
            assert receipts["independent"]["content"] == "independent source\n"
            if self.turns == 2:
                if outcome in {"deny", "expire"}:
                    assert receipts["delete"]["error_code"] == ("approval_denied" if outcome == "deny" else "approval_expired")
                    assert app.read_text() == "before\n"
                    return SimpleNamespace(tool_calls=[
                        {"id": "edit", "name": "write_file", "args": {"path": "app.py", "content": "after\n"}},
                        {"id": "check", "name": ISOLATED_CHECK_TOOL, "args": {"argv": ["python", "check.py"]}},
                    ])
                if outcome == "stale":
                    assert not receipts["delete"]["ok"] and app.read_text() == "user edit\n"
                    return SimpleNamespace(tool_calls=[{"id": "blocked", "name": CODING_RESULT_TOOL,
                        "args": {"disposition": "blocked", "blocker_kind": "authorization",
                                 "summary": "The approved preview is stale."}}])
                assert receipts["delete"]["ok"] and not app.exists(), receipts["delete"]
                return SimpleNamespace(tool_calls=[
                    {"id": "check", "name": ISOLATED_CHECK_TOOL, "args": {"argv": ["python", "check.py"]}},
                ])
            assert receipts["check"]["passed"]
            return SimpleNamespace(tool_calls=[{"id": "done", "name": CODING_RESULT_TOOL,
                "args": {"disposition": "complete", "summary": "The selected repair was verified."}}])

    async def verify(root, command, *, task_id):
        completions.append(task_id)
        passed = not app.exists() if outcome == "approve" else app.read_text() == "after\n"
        return {"passed": passed, "exit_code": 0 if passed else 1, "output": "checked"}

    model = Model()
    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_checkout_verification", verify)
    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=model, programmatic_tool_calling_enabled=False))
    first = workflow.start("session", "Repair the handler", mode="auto", repair=True, workflow=workflow_choice())
    assert first.status == "input_required", first.message
    assert reviews == (["mission", "sensitive_action"] if main_review_enabled else [])
    parent_id, inbox_id = first.data["task_id"], first.data["inbox_id"]
    item = workflow.inbox.repository.get(inbox_id)
    assert model.turns == 1 and app.read_text() == "before\n" and not completions
    saved = workflow.board.get_task(parent_id).mode_workflow["adaptive_continuation"]
    assert [row["call_id"] for row in saved["executed_operations"]].count("independent") == 1
    assert "same-source" not in {row["call_id"] for row in saved["executed_operations"]}
    assert workflow.lane.execution_supervisor.get_task(item.task_id).state is ExecutionState.WAITING
    if outcome == "stale":
        app.write_text("user edit\n")
    if outcome == "expire":
        workflow.inbox._expire_one(item)
    else:
        response = ResponseOperation.DENY if outcome == "deny" else ResponseOperation.APPROVE
        workflow.inbox.respond(ResponseSubmission(
            inbox_item_id=inbox_id, operation=response, actor_id=getpass.getuser(),
            current_action_digest=item.action_digest, idempotency_key="exact-coding-response",
        ))
    final = workflow.wait_for_response(parent_id, inbox_id, timeout=ci_wait_seconds(8))
    state = workflow.lane.inspect_task(item.task_id)
    assert final.status != "input_required", (state.state, state.error, model.turns)
    if outcome == "stale":
        assert final.status == "error" and "preview is stale" in final.message
        assert not completions and app.read_text() == "user edit\n"
        return
    assert final.status == "success", final.message
    assert reviews == (["mission", "sensitive_action", "completion"] if main_review_enabled else [])
    assert final.data["goal_satisfied"] is True
    assert completions == [item.task_id] and model.turns == 3


@pytest.mark.parametrize("change_check", (False, True))
def test_adaptive_coding_checkpoint_resumes_verification_commands_without_replaying_setup(mode_gateway, change_check):
    import getpass
    import sys

    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
    from mana_agent.human_inbox.models import ResponseSubmission

    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions()
    (gateway.root / ".gitignore").write_text("build/\n")
    (gateway.root / "setup.py").write_text(
        "from pathlib import Path\np = Path('build')\np.mkdir()\n(p / 'ready').write_text('once')\n"
    )
    (gateway.root / "check.py").write_text(
        "from pathlib import Path\nassert Path('app.py').read_text() == 'after\\n'\n"
        "assert Path('build/ready').read_text() == 'once'\n"
    )
    for args in (["init", "--quiet"], ["add", "."], [
        "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test", "commit", "--quiet", "-m", "fixture",
    ]):
        subprocess.run(["git", *args], cwd=gateway.root, check=True)

    class Model:
        turns = 0

        async def generate(self, messages, *, continuation):
            self.turns += 1
            if self.turns == 1:
                return ModelResponse(tool_calls=[
                    {"id": "edit", "name": "write_file", "args": {"path": "app.py", "content": "after\n"}},
                    {"id": "check", "name": ISOLATED_CHECK_TOOL,
                     "args": {"argv": [sys.executable, "-B", "check.py"],
                              "setup_argv": [[sys.executable, "-B", "setup.py"]]}},
                ])
            check = next(json.loads(message.content) for message in messages if message.tool_call_id == "check")
            if change_check:
                assert check["error_code"] == "STALE_VERIFICATION_APPROVAL" and check["executed"] == 0, check
                return ModelResponse(tool_calls=[{"id": "stale", "name": CODING_RESULT_TOOL,
                    "args": {"disposition": "blocked", "blocker_kind": "authorization",
                             "summary": "Verification inputs changed during approval."}}])
            assert check["passed"] and len(check["setup_receipts"]) == 1
            return ModelResponse(tool_calls=[{"id": "done", "name": CODING_RESULT_TOOL,
                "args": {"disposition": "complete", "summary": "The native verification passed."}}])

    model = Model()
    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=model, programmatic_tool_calling_enabled=False))
    first = workflow.start("session", "Repair app.py and run the check", mode="auto", repair=True, workflow=workflow_choice())
    assert first.status == "input_required", first.message
    task_id, pending = first.data["task_id"], first.data["inbox_id"]
    for expected_setup in (False, True):
        assert (gateway.root / "build/ready").exists() == expected_setup
        item = workflow.inbox.repository.get(pending)
        if expected_setup and change_check:
            (gateway.root / "check.py").write_text("from pathlib import Path\nPath('check-ran').touch()\n")
        workflow.inbox.respond(ResponseSubmission(
            inbox_item_id=pending, operation=ResponseOperation.APPROVE, actor_id=getpass.getuser(),
            current_action_digest=item.action_digest, idempotency_key=f"verification:{pending}",
        ))
        result = workflow.wait_for_response(task_id, pending, timeout=ci_wait_seconds(8))
        if not expected_setup:
            state = workflow.board.get_task(task_id).mode_workflow
            assert state["adaptive_action_wait"]["inbox_item_id"] != pending, (result.message, model.turns)
            pending = state["adaptive_action_wait"]["inbox_item_id"]

    if change_check:
        assert result.status == "error" and "Verification inputs changed" in result.message
        assert not (gateway.root / "check-ran").exists()
        return
    assert result.status == "success", result.message
    assert result.data["changed_files"] == ["app.py"] and model.turns == 2


def test_destructive_patch_resumes_the_exact_action_after_its_inbox_approval(mode_gateway, monkeypatch):
    import getpass
    import subprocess

    from mana_agent.human_inbox.models import ResponseSubmission

    gateway, workflow = mode_gateway
    subprocess.run(["git", "init", "--quiet"], cwd=gateway.root, check=True)
    subprocess.run(["git", "add", "app.py"], cwd=gateway.root, check=True)
    subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
                    "commit", "--quiet", "--message=fixture"], cwd=gateway.root, check=True)
    request = draft()
    request["draft"]["steps"][0]["changes"] = {"app.py": ["delete"]}
    check = {"disposition": "in_scope", "reason": "The approved change removes this file"}
    gateway._entry_router.llm = Decisions(request, check, check)
    proposals = []

    def propose(*args, **kwargs):
        proposals.append(True)
        patch = "*** Begin Patch\n*** Delete File: app.py\n*** End Patch"
        return {"status": "completed", "output": json.dumps({"patch": patch})}

    gateway._coding_agent = SimpleNamespace(generate=propose)

    async def verify(*_a, **_kw):
        return {"passed": not (gateway.root / "app.py").exists(), "exit_code": 0, "output": "checked"}

    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_isolated_verification", verify)
    result = workflow.start("session", "Remove the old handler", save=False)
    task_id, key = result.data["task_id"], result.data["inbox_id"]
    workflow.respond("session", key, ResponseOperation.APPROVE, frontend="cli")
    blocked = workflow.wait_for_response(task_id, key, timeout=ci_wait_seconds(8))
    assert blocked.data["phase"] == "blocked", blocked.message
    assert (gateway.root / "app.py").exists()
    pending = workflow.board.get_task(task_id).mode_workflow["pending_patch_approval"]
    item = workflow.inbox.repository.find_for_action(pending["action_id"])[0]
    workflow.inbox.respond(ResponseSubmission(
        inbox_item_id=item.inbox_item_id, operation=ResponseOperation.APPROVE,
        actor_id=getpass.getuser(), current_action_digest=item.action_digest,
    ))
    final = workflow.retry(task_id)
    assert final.status == "success", final.message
    assert not (gateway.root / "app.py").exists()
    assert len(proposals) == 1


def test_invalid_mode_decision_can_resume_to_a_draft_without_execution(mode_gateway):
    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions({"action": "draft", "reason": "Missing structured plan"}, draft())
    result = workflow.start("session", "Fix the handler", save=False)
    assert result.data["phase"] == "blocked"
    assert "draft: missing" in result.message
    task_id = result.data["task_id"]
    assert f"/task resume {task_id}" in workflow.describe(workflow.active("session")).message

    resumed = workflow.retry(task_id)
    assert resumed.data["task_id"] == task_id
    assert resumed.data["phase"] == "awaiting_approval", resumed.message
    assert (gateway.root / "app.py").read_text() == "before\n"


def test_adaptive_coding_uses_scoped_structural_discovery_and_retained_range(mode_gateway, monkeypatch):
    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL

    gateway, workflow = mode_gateway
    root = gateway.root
    target = root / "app.py"
    target.write_text("class Checkout:\n    def accepts_empty_basket(self):\n        return True\n")
    (root / "other.py").write_text("def install_network_tunnel():\n    return True\n")
    observed = {}

    async def verify(worktree, command, *, task_id):
        passed = "return False" in (worktree / "app.py").read_text()
        return {"passed": passed, "exit_code": 0 if passed else 1, "output": "passed" if passed else "failed"}

    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_checkout_verification", verify)

    class Model:
        index = 0

        def with_tools(self, tools):
            self.offered = {tool["function"]["name"] for tool in tools}
            definitions = {tool["function"]["name"]: tool["function"] for tool in tools}
            if ISOLATED_CHECK_TOOL in definitions:
                check = definitions[ISOLATED_CHECK_TOOL]
                assert "focused check" in check["description"]
                assert "argv" in check["parameters"]["properties"]
            return self

        async def generate(self, messages, *, continuation):
            receipts = {message.tool_call_id: json.loads(message.content)
                        for message in messages if message.role == "tool"}
            if self.index == 0:
                name, args = "find_symbols", {"paths": ["app.py"], "query": "basket"}
            elif self.index == 1:
                result = receipts["structure-1"]
                hit, = result["symbols"]
                assert hit["parent"] == "Checkout"
                assert hit["qualified_name"] == "Checkout.accepts_empty_basket"
                assert "progress_notice" not in result
                observed["ref"] = {"path": "app.py"}
                name, args = "read_symbol", {"path": hit["file"], "symbol": hit["qualified_name"],
                                            "sha256": hit["sha256"]}
            elif self.index == 2:
                result = receipts["structure-2"]
                assert result["coverage"] == "complete_symbol"
                assert "progress_notice" not in result
                name, args = "context_read_artifact", {"artifact_ref": result["artifact_ref"], "path": "app.py",
                                                      "line_start": 3, "line_end": 3}
            elif self.index == 3:
                result = receipts["structure-3"]
                assert result["reused"] and result["freshness"] == "current"
                assert result["content"].strip() == "return True"
                name, args = "edit_file", {"path": "app.py", "old_string": "return True", "new_string": "return False"}
            elif self.index == 4:
                name, args = ISOLATED_CHECK_TOOL, {"argv": ["python", "check.py"]}
            else:
                assert receipts["structure-5"]["passed"]
                name, args = CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Repaired the empty basket check."}
            self.index += 1
            assert name in self.offered
            return SimpleNamespace(tool_calls=[{"id": f"structure-{self.index}", "name": name, "args": args}])

    controller = gateway._autonomous_controller
    monkeypatch.setattr(controller.config, "max_no_progress_cycles", 2)
    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Model(), programmatic_tool_calling_enabled=False))
    result = workflow.start("session", "An empty basket should be rejected during checkout.",
                            mode="auto", repair=True, workflow=workflow_choice(mode="auto"))
    assert result.status == "success", result.message
    assert "return False" in target.read_text()
    assert observed["ref"]["path"] == "app.py"


def test_adaptive_repair_uses_early_diagnostic_artifact_and_gates_failed_patch(mode_gateway):
    import getpass
    import sys

    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
    from mana_agent.human_inbox.models import ResponseSubmission

    gateway, workflow = mode_gateway
    gateway._entry_router.llm = Decisions()
    (gateway.root / "check.py").write_text(
        "from pathlib import Path\n"
        "if Path('app.py').read_text().strip() != 'after':\n"
        "    print('app.py:1:1: error TS2322: fixture expected after', flush=True)\n"
        "    print('routine build output\\n' * 1000, end='', flush=True)\n"
        "    raise SystemExit(1)\n"
    )
    argv = [sys.executable, "-B", "check.py"]

    def call(identity, name, **args):
        return {"id": identity, "name": name, "args": args}

    class Model:
        turn = 0

        async def generate(self, messages, *, continuation):
            self.turn += 1
            results = {msg.tool_call_id: json.loads(msg.content) for msg in messages if msg.role == "tool"}
            if self.turn == 1:
                calls = [
                    call("stale", "apply_patch", patch="*** Begin Patch\n*** Update File: app.py\n@@\n-older\n+after\n*** End Patch\n"),
                    call("premature", ISOLATED_CHECK_TOOL, argv=argv),
                ]
            elif self.turn == 2:
                assert results["stale"]["recovery"]["applied"] is False
                assert results["premature"]["error_code"] == "DEPENDENCY_FAILED"
                calls = [call("reproduce", ISOLATED_CHECK_TOOL, argv=argv, purpose="baseline")]
            elif self.turn == 3:
                reproduction = results["reproduce"]
                assert reproduction["diagnostics"][0]["code"] == "TS2322"
                assert "fixture expected after" not in reproduction.get("output", "")
                calls = [call("log", "context_read_artifact", artifact_ref=reproduction["output_artifact_ref"],
                              query="fixture expected after")]
            elif self.turn == 4:
                assert "app.py:1:1: error TS2322" in results["log"]["content"]
                calls = [call("repair", "write_file", path="app.py", content="after\n"),
                         call("confirm", ISOLATED_CHECK_TOOL, argv=argv, criterion="app.py produces after")]
            else:
                assert results["confirm"]["passed"]
                assert results["confirm"]["comparison"]["status"] == "passing_after_failure"
                calls = [call("complete", CODING_RESULT_TOOL, disposition="complete", summary="Verified the repair.")]
            return ModelResponse(tool_calls=calls)

    model = Model()
    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=gateway.root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=model, programmatic_tool_calling_enabled=False))
    result = workflow.start("session", "Repair app.py and verify its output", mode="auto", repair=True, workflow=workflow_choice())
    for _ in range(3):
        if result.status != "input_required":
            break
        task_id, pending = result.data["task_id"], result.data["inbox_id"]
        item = workflow.inbox.repository.get(pending)
        workflow.inbox.respond(ResponseSubmission(
            inbox_item_id=pending, operation=ResponseOperation.APPROVE, actor_id=getpass.getuser(),
            current_action_digest=item.action_digest, idempotency_key=f"verification:{pending}",
        ))
        result = workflow.wait_for_response(task_id, pending, timeout=ci_wait_seconds(8))
    assert result.status == "success", result.message
    assert result.data["goal_satisfied"] is True
    assert [check["purpose"] for check in result.data["verification"]] == ["baseline", "acceptance"]


def test_acceptance_receipt_is_stale_when_the_test_input_changes(mode_gateway):
    from hashlib import sha256

    gateway, workflow = mode_gateway
    test_path = gateway.root / "check.py"
    test_path.write_text("assert True\n")
    state = {"verification": [{
        "argv": ["python", "check.py"], "cwd": ".", "image": "", "expected": "pass",
        "purpose": "acceptance", "passed": True, "exit_code": 0, "source_versions": {},
        "input_versions": {"check.py": sha256(test_path.read_bytes()).hexdigest()},
    }]}
    workflow._adaptive_checks(state, gateway.root, write=True)
    test_path.write_text("assert False\n")
    with pytest.raises(ValueError, match="passing focused verification"):
        workflow._adaptive_checks(state, gateway.root, write=True)


def test_runtime_acceptance_requires_more_than_static_checks(mode_gateway):
    gateway, workflow = mode_gateway
    receipt = {"argv": ["python", "-m", "compileall", "app.py"], "cwd": ".", "image": "",
               "expected": "pass", "passed": True, "exit_code": 0, "source_versions": {}}
    state = {"runtime_capability_change": True, "verification": [receipt]}
    with pytest.raises(ValueError, match="exercises the changed runtime path"):
        workflow._adaptive_checks(state, gateway.root, write=True)
    state["verification"].append({**receipt, "argv": ["python", "check.py"]})
    workflow._adaptive_checks(state, gateway.root, write=True)


@pytest.mark.parametrize(("scenario", "expected_success", "outcome"), [
    ("localized", True, "verified"),
    ("optional-failure", True, "verified"),
    ("unrelated", False, "partially_verified"),
    ("unrelated-pooled", False, "partially_verified"),
    ("filtered", False, "partially_verified"),
    ("excluded", False, "partially_verified"),
    ("configuration-filter", False, "partially_verified"),
    ("skipped", False, "partially_verified"),
    ("wrong-cwd", False, "partially_verified"),
    ("stale-test", False, "stale"),
    ("stale-config", False, "stale"),
    ("new-conftest", False, "stale"),
    ("new-test-package-initializer", False, "stale"),
    ("auth-focused", False, "partially_verified"),
    ("auth-alternative", True, "verified"),
    ("missing-mapping", True, "partially_verified"),
    ("missing-dependency", False, "blocked"),
    ("direct-blocked", False, "blocked"),
    ("static", False, "partially_verified"),
])
def test_p1_e0_host_completion_with_real_verification(mode_gateway, monkeypatch, scenario, expected_success, outcome):
    import getpass

    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL
    from mana_agent.human_inbox.models import ResponseSubmission

    gateway, workflow = mode_gateway
    pooled = scenario == "unrelated-pooled"
    if pooled:
        from mana_agent.multi_agent.runtime.coding_pool import CodingPool

        gateway._coding_pool = CodingPool(gateway._execution_registry, config=workflow._team_profile())
        scenario = "unrelated"
    gateway._entry_router.llm = Decisions()
    root = gateway.root
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    entry = "auth" if scenario.startswith("auth") else "app"
    source = root / f"{entry}.py"
    source.write_text("def answer():\n    return 1\n")
    config = root / "pyproject.toml"
    config.write_text('[tool.pytest.ini_options]\npythonpath = ["."]\naddopts = "-p no:cacheprovider"\n')
    if scenario == "configuration-filter":
        config.write_text(config.read_text().replace('-p no:cacheprovider', '-p no:cacheprovider -k test_ok'))
    (root / "tests").mkdir()
    required = f"tests/test_{entry}.py"
    test_file = root / required
    test_file.write_text(f"from {entry} import answer\n\ndef test_ok():\n    assert answer() == 2\n"
                         "\ndef test_also_ok():\n    assert answer() > 0\n")
    if scenario == "skipped":
        test_file.write_text(test_file.read_text() + "\nimport pytest\n\n@pytest.mark.skip\ndef test_required():\n    pass\n")
    elif scenario in {"missing-dependency", "direct-blocked"}:
        test_file.write_text("import definitely_missing_p1_fixture_dependency\n" + test_file.read_text())
    elif scenario == "missing-mapping":
        test_file.write_text("def test_other_contract():\n    assert True\n")
        (root / "tests" / "__init__.py").write_text("")
        (root / "tests" / "conftest.py").write_text("# Test support\n")
    for name in (f"test_{entry}_extras", f"test_{entry}_values"):
        (root / "tests" / f"{name}.py").write_text("def test_other_contract():\n    assert True\n")
    unrelated = "tests/test_other.py"
    (root / unrelated).write_text(f"def test_ok():\n    assert {scenario != 'optional-failure'}\n")

    extra = [required]
    cwd = "."
    if scenario == "unrelated":
        extra = [unrelated]
    elif scenario == "filtered":
        extra = [required, "-k", "test_also_ok"]
    elif scenario == "excluded":
        extra = ["tests", f"--ignore={required}"]
    elif scenario in {"auth-alternative", "missing-mapping", "optional-failure"}:
        extra = ["."]
    elif scenario == "wrong-cwd":
        cwd = "other"
        (root / cwd / "tests").mkdir(parents=True)
        (root / cwd / required).write_text("def test_ok():\n    assert True\n")
    argv = [sys.executable, "-m", "pytest", "-v", *extra]
    if scenario == "static":
        argv = [sys.executable, "-m", "compileall", source.name]

    class Model:
        turn = 0

        async def generate(self, messages, *, continuation):
            self.turn += 1
            results = {msg.tool_call_id: json.loads(msg.content) for msg in messages if msg.role == "tool"}
            if self.turn == 1:
                identity, name, args = "edit", "write_file", {"path": source.name, "content": "def answer():\n    return 2\n"}
            elif self.turn == 2:
                identity, name, args = "check", ISOLATED_CHECK_TOOL, {"argv": argv, "cwd": cwd}
            elif self.turn == 3:
                assert "check" in results
                if scenario == "stale-test":
                    test_file.write_text(test_file.read_text() + "\n# changed after execution\n")
                elif scenario == "stale-config":
                    config.write_text(config.read_text() + "\n# changed after execution\n")
                elif scenario == "new-conftest":
                    (root / "tests" / "conftest.py").write_text("# added after execution\n")
                elif scenario == "new-test-package-initializer":
                    (root / "tests" / "__init__.py").write_text("")
                identity, name, args = "complete", CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Verified."}
                if scenario == "direct-blocked":
                    identity, name, args = "block", CODING_RESULT_TOOL, {
                        "disposition": "blocked", "blocker_kind": "tool_failure",
                        "summary": "The pytest dependency could not be imported.",
                    }
            else:
                assert not expected_success
                assert "Completion requires" in results["complete"]["error"]
                identity, name, args = "block", CODING_RESULT_TOOL, {
                    "disposition": "blocked", "blocker_kind": "tool_failure",
                    "summary": "Required tests lack current passing coverage.",
                }
            if scenario == "localized" and name == ISOLATED_CHECK_TOOL:
                return ModelResponse(tool_calls=[{"id": identity, "name": name, "args": args,
                                                  "caller": {"type": "program", "call_id": "verification-program"}}])
            return ModelResponse(tool_calls=[{"id": identity, "name": name, "args": args}])

    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Model(), programmatic_tool_calling_enabled=False))
    result = workflow.start("session", f"Edit {source.name} and check the changed behavior", mode="auto",
                            repair=True, workflow=workflow_choice())
    while result.status == "input_required":
        task_id, pending = result.data["task_id"], result.data["inbox_id"]
        item = workflow.inbox.repository.get(pending)
        workflow.inbox.respond(ResponseSubmission(
            inbox_item_id=pending, operation=ResponseOperation.APPROVE, actor_id=getpass.getuser(),
            current_action_digest=item.action_digest, idempotency_key=f"p1-e0:{pending}",
        ))
        result = workflow.wait_for_response(task_id, pending, timeout=ci_wait_seconds(10))
    assert result.data.get("goal_satisfied") == expected_success, result.message
    assert result.data.get("verification_assessment", {}).get("outcome_classification") == outcome, result.message
    check, = result.data["verification"]
    if pooled:
        child, = workflow.board.list_tasks(parent_task_id=result.data["task_id"])
        assert child.decomposition_local_id == "adaptive-coding-mission"
        assert result.data["changed_files"] == [source.name]
    if scenario == "localized":
        assert len(check["recommended_tests"]) == 3
        assert check["required_tests"] == check["selected_tests"] == check["executed_tests"] == check["verified_scope"] == [required]
        assert len(check["unverified_scope"]) == 2
    if scenario == "optional-failure":
        assert check["failed_tests"] == [unrelated]
        assert required in check["verified_scope"]
    if scenario == "missing-mapping":
        support = {"tests/__init__.py", "tests/conftest.py"}
        assert support <= check["input_versions"].keys()
        assert support.isdisjoint(check["required_tests"])
        assert set(check["required_tests"]) == set(check["verified_scope"])
    if scenario == "wrong-cwd":
        assert check["executed_tests"] == [f"other/{required}"]
        assert required not in check["verified_scope"]
    if scenario in {"filtered", "skipped", "static"}:
        assert required not in check["verified_scope"]
    if scenario == "skipped":
        assert check["skipped_tests"] == [required]
    if scenario == "auth-alternative":
        assert len(check["verified_scope"]) > 1


@pytest.mark.parametrize("scenario", ["passing", "stale-config", "premature-completion", "skipped"])
def test_vitest_coverage_at_native_completion(mode_gateway, monkeypatch, scenario):
    from mana_agent.coding.facade import UnifiedCodingAgentFacade
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL

    gateway, workflow = mode_gateway
    root = gateway.root
    package = root / "apps/api"
    (package / "src").mkdir(parents=True)
    (package / "tests").mkdir()
    (root / "package.json").write_text('{"scripts":{"test":"pnpm -r test"}}')
    (root / "tests").mkdir()
    (root / "tests/provider-fixture.ts").write_text("export const expectedCapability = true;\n")
    (root / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n")
    (package / "package.json").write_text(json.dumps({
        "devDependencies": {"vitest": "3.2.7"},
        "scripts": {"build": "tsc", "test": "pnpm build && vitest run"},
    }))
    source = "apps/api/src/provider.ts"
    required = "apps/api/tests/provider.test.ts"
    (root / source).write_text("export const capability = false;\n")
    (root / required).write_text(
        "import { expect, test } from 'vitest';\nimport { capability } from '../src/provider';\n"
        "import { expectedCapability } from '../../../tests/provider-fixture';\n"
        "test('catalog', () => expect(capability).toBe(expectedCapability));\n"
    )
    config = package / "vitest.config.mts"
    config.write_text("export default {};\n")
    argv = ["pnpm", "exec", "vitest", "run", "tests/provider.test.ts"]
    request = {"cwd": "apps/api", "argv": argv, "setup_argv": [["pnpm", "build"]]}
    checks = []

    def execute_fixture(_gateway, adapter, **_options):
        assert adapter.cwd == package
        assert (root / source).read_text() == "export const capability = true;\n"
        checks.append(adapter.argv)
        if adapter.argv == request["setup_argv"][0]:
            return {"ok": True, "returncode": 0}
        assert adapter.argv == argv
        skipped = scenario == "skipped"
        return {"ok": True, "returncode": 0, "stdout": "\n".join([
            f" RUN  v3.2.7 {package}",
            " ✓ tests/provider.test.ts (2 tests | 1 skipped) 4ms" if skipped else " ✓ tests/provider.test.ts (1 test) 4ms",
            " Test Files  1 passed (1)",
            "      Tests  1 passed | 1 skipped (2)" if skipped else "      Tests  1 passed (1)",
        ])}

    monkeypatch.setattr("mana_agent.coding.programmatic.execute_coding_shell_action", execute_fixture)

    class Model:
        turn = 0

        async def generate(self, messages, *, continuation):
            self.turn += 1
            if scenario == "premature-completion" and self.turn == 2:
                return ModelResponse(tool_calls=[{"id": "premature", "name": CODING_RESULT_TOOL,
                    "args": {"disposition": "complete", "summary": "Checked the provider."}}])
            if scenario == "premature-completion" and self.turn == 3:
                feedback = json.loads(next(msg.content for msg in messages if msg.role == "tool"
                                           and msg.tool_call_id == "premature"))
                assert feedback["error_code"] == "CODING_RESULT_REJECTED"
                assert json.dumps([request]) in feedback["error"]
            turn = self.turn - int(scenario == "premature-completion" and self.turn > 2)
            if turn == 1:
                name, args = "write_file", {"path": source, "content": "export const capability = true;\n"}
            elif turn == 2:
                name, args = ISOLATED_CHECK_TOOL, request
            elif turn == 3:
                if scenario == "stale-config":
                    config.write_text("export default { test: { include: [] } };\n")
                name, args = CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Checked the provider."}
            else:
                observed = [json.loads(msg.content) for msg in messages if msg.role == "tool"]
                reason = "Verification inputs changed" if scenario == "stale-config" else "Skipped cases prevent"
                assert any(reason in row.get("error", "") for row in observed)
                name, args = CODING_RESULT_TOOL, {
                    "disposition": "blocked", "blocker_kind": "repository", "summary": "Coverage is incomplete.",
                }
            return ModelResponse(tool_calls=[{"id": f"vitest-{self.turn}", "name": name, "args": args}])

    gateway._coding_agent = UnifiedCodingAgentFacade(repo_root=root, default_mode="internal",
        internal_engine=InternalCodingEngine(llm_client=Model(), programmatic_tool_calling_enabled=False))
    result = workflow.start("session", "Enable and verify the provider capability.", mode="auto",
                            repair=True, workflow=workflow_choice())
    accepted = scenario in {"passing", "premature-completion"}
    assert result.data.get("goal_satisfied") is accepted, result.message
    assert checks == [*request["setup_argv"], argv]
    receipt, = result.data["verification"]
    assert [row["exit_code"] for row in receipt["setup_receipts"]] == [0]
    assert receipt["test_execution"]["framework"] == "vitest"
    assert receipt["verified_scope"] == ([] if scenario == "skipped" else [required])
    assert {required, "apps/api/vitest.config.mts"} <= receipt["input_versions"].keys()
    assessment = result.data["verification_assessment"]
    assert assessment["sufficient"] is accepted
    if scenario == "stale-config":
        assert assessment["outcome_classification"] == "stale"
    if scenario == "skipped":
        assert assessment["missing_required_scope"] == [required]
