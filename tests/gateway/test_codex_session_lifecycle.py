"""Tests for gateway session lifecycle, /new hard conversation boundaries, and session-generation fencing."""

from __future__ import annotations

import asyncio
import json
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from repository_investigation_fixture import (
    codex_inspection_report, offline_coding_review, validate_offline_decision,
)
from mana_agent.coding.models import AgentEvent, CodingTask, CodingTaskResult, WorkspaceContext
from mana_agent.gateway.chat_gateway import AgentChatGateway
from mana_agent.integrations.codex.backend import CodexCodingBackend
from mana_agent.integrations.codex.client import AsyncCodexAppServer, CodexCancellationOutcome
from mana_agent.integrations.codex.coding_agent_shim import CodexCodingAgentShim
from mana_agent.integrations.codex.config import CodexSettings
from mana_agent.integrations.codex.exceptions import CodexTimeoutError
from mana_agent.integrations.codex.runtime_environment import get_codex_session_home
from mana_agent.integrations.codex.session_store import load_codex_session_thread
from mana_agent.multi_agent.routing.agent_decision import AgentDecision


class _DummyAskService:
    """Minimal stand-in so gateway construction tests do not require real LLM credentials."""

    class _EntryModel:
        provider = "offline-fixture"
        model = "codex-lifecycle"

        def decide_sync(self, messages, schema, **kwargs):
            review = offline_coding_review(messages)
            if review is not None:
                return validate_offline_decision(review, schema)
            return validate_offline_decision(self.generate_sync(messages, **kwargs), schema)

        def generate_sync(self, messages, **_kwargs):
            review = offline_coding_review(messages)
            if review is not None:
                return SimpleNamespace(content=json.dumps(review))
            payload = json.loads(messages[-1].content) if messages and messages[-1].content.startswith("{") else {}
            if "recovery_candidates" in payload or (messages and "You decide whether a new user request may resume" in str(messages[0].content)):
                return SimpleNamespace(
                    content=json.dumps(
                        {
                            "action": "start_fresh",
                            "task_id": "",
                            "checkpoint_id": "",
                            "same_work": False,
                            "fresh_data_required": False,
                            "checkpoint_still_valid": False,
                            "side_effects_safe_to_repeat": False,
                            "safe_to_continue": True,
                            "reason": "the test model selected a fresh execution",
                        }
                    )
                )
            if "candidates" in payload or (messages and "Classify this newly received chat turn" in str(messages[0].content)):
                return SimpleNamespace(
                    content=json.dumps(
                        {
                            "action": "classify",
                            "category": "new_task",
                            "related_task_id": "",
                            "safe_to_continue": True,
                            "reason": "independent task",
                        }
                    )
                )
            return SimpleNamespace(
                content=json.dumps(
                    {
                        "route": "coding",
                        "confidence": 0.95,
                        "reason": "coding route",
                        "required_sources": ["repository"],
                        "target_urls": [],
                        "requires_live_data": False,
                        "reason_code": "TEST_ROUTE",
                        "error_code": "",
                        "reuse_active_route": False,
                        "runtime_capability_change": False,
                    }
                )
            )

    entry_router = SimpleNamespace(llm=_EntryModel())
    ask_agent = SimpleNamespace(llm=None, update_model=lambda m: None, model="dummy")
    qna_chain = SimpleNamespace(
        llm=None,
        chat=lambda question, **kwargs: "(dummy conversational response)",
    )

    def ask(self, *args, **kwargs):
        return "(dummy conversational response)"


def _init_git_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", str(path)], check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Tester"], cwd=path, check=True, capture_output=True)
    readme = path / "README.md"
    readme.write_text("# Test Repo\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "Initial commit"], cwd=path, check=True, capture_output=True)
    return path


@pytest.fixture(autouse=True)
def _setup_test_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "mock-openai-key")
    monkeypatch.setattr(
        "mana_agent.commands.cli_internal.build_ask_service",
        lambda *a, **k: _DummyAskService(),
    )
    _init_git_repo(tmp_path)


def _settings(**updates: object) -> CodexSettings:
    values = {
        "enabled": True,
        "provider": "openai",
        "provider_display_name": "OpenAI",
        "api_key": "mana-secret-key",
        "base_url": "https://api.example.test/v1/responses/",
        "model": "gpt-5-codex",
        "supports_responses_api": True,
    }
    values.update(updates)
    return CodexSettings(**values)


def _edit_decision() -> AgentDecision:
    return AgentDecision(
        intent="edit",
        code_editing_needed=True,
        selected_tools=["apply_patch"],
        tool_inputs={},
        flow_action="none",
        reasoning_summary="edit is required",
        confidence=0.99,
        verifier_passed=True,
    )


def test_new_conversation_during_hanging_codex_interrupt_bounds_latency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Latency regression test: /new must complete within a small bounded deadline (<3.5s) instead of 30s."""
    closed = False

    class HangingInterruptClient:
        running = True

        async def start(self) -> None:
            return None

        async def request(self, method: str, params: dict[str, Any], *, timeout_seconds: float | None = None) -> dict[str, Any]:
            if method == "turn/interrupt":
                # Simulate stuck Codex app-server that never responds to turn/interrupt
                await asyncio.sleep(60.0)
            return {}

        async def notifications(self, thread_id: str):
            # Hang forever streaming
            await asyncio.sleep(60.0)
            yield {}

        async def close(self, *, wait_timeout: float = 1.0) -> None:
            nonlocal closed
            closed = True
            self.running = False

    monkeypatch.setattr("mana_agent.gateway.turn_engine.decide_chat_route", lambda **kwargs: _edit_decision())
    monkeypatch.setattr("mana_agent.gateway.turn_engine.handle_small_direct_edit", lambda *args, **kwargs: SimpleNamespace(handled=False))

    gateway = AgentChatGateway(tmp_path, coding_agent=True, auto_execute_plan=True, agent_tools=False)
    session_id = gateway.create_session(frontend="cli")

    # Wire coding agent shim with hanging backend
    shim = CodexCodingAgentShim(
        repo_root=tmp_path,
        codex_settings=_settings(),
        backend_factory=lambda: CodexCodingBackend(_settings(), client_factory=lambda cmd: HangingInterruptClient()),
    )
    gateway._coding_agent = shim

    # Start a turn in background or mark as running
    gateway._active.add(session_id)
    gateway._coding_agent._active_backend = ("task-hang", shim._backend_factory())
    gateway._coding_agent._active_backend[1]._client = HangingInterruptClient()
    gateway._coding_agent._active_backend[1]._active["task-hang"] = ("th-1", "tu-1")

    start_time = time.monotonic()
    new_session_id = gateway.start_new_conversation(session_id, frontend="cli")
    elapsed = time.monotonic() - start_time

    assert new_session_id != session_id
    assert elapsed < 3.5, f"/new took {elapsed:.2f}s, exceeding bounded cancellation threshold"
    assert session_id in gateway._fenced_sessions


def _scoped_codex_workflow(gateway, monkeypatch):
    from repository_investigation_fixture import FileInvestigator, inspection
    from mana_agent.agent.plan_service import DraftDecision, InspectDecision, PlanService, ScopeReview
    from mana_agent.approval.models import ApprovalMode
    from mana_agent.approval.policy import set_approval_mode
    from mana_agent.gateway.entry_routing import EntryRoutingDecision

    class _EntryModel(FileInvestigator):
        investigation_path = "README.md"

    gateway._entry_router.llm = _EntryModel()

    def route(*, user_prompt, context):
        return EntryRoutingDecision(
            route="coding", confidence=0.99, reason="Scoped change", required_sources=("repository",),
            source_message_ids=(context.user_message_id,),
            coding_workflow={
                "mode": "auto", "requested_effect": "write", "objective": user_prompt,
                "reason": "Request needs a source update", "investigation_scope": "README.md",
                "expected_result": "README is updated", "risk_and_uncertainty": "Keep scope to the README",
                "verification_requirements": ["Verify the changed file"],
            },
        )

    def decide(_service, mode, state, **kwargs):
        if not state["evidence"]:
            return InspectDecision.model_validate(inspection("README.md"))
        return DraftDecision.model_validate({
            "action": "draft", "reason": "The requested update is scoped",
            "draft": {"objectives": ["Update the README"], "findings": "Read the existing file",
                      "scope": ["README.md"], "steps": [{
                          "step_id": "update", "instruction": "Update README.md", "changes": {"README.md": ["update"]},
                          "verification": [{"argv": ["node", "--version"]}], "acceptance_criteria": ["Updated file"],
                      }]},
        })

    async def verify(root, command, **kwargs):
        return {"passed": True, "exit_code": 0, "output": "verified"}

    set_approval_mode(ApprovalMode.FULL_ACCESS)
    monkeypatch.setattr(gateway._entry_router, "route", route)
    monkeypatch.setattr(PlanService, "next_decision", decide)
    monkeypatch.setattr(PlanService, "inspect", lambda *_: pytest.fail("Codex must own fresh repository inspection"))
    monkeypatch.setattr(PlanService, "review", lambda *args, **kwargs: ScopeReview(disposition="in_scope", reason="Only README.md"))
    monkeypatch.setattr("mana_agent.gateway.mode_workflow.run_isolated_verification", verify)


def _codex_inspection_turn(params):
    properties = (params.get("outputSchema") or {}).get("properties") or {}
    inspecting = "findings" in properties
    if inspecting or "sandboxPolicy" in params:
        assert params["approvalPolicy"] == "never"
        assert params["sandboxPolicy"] == {"type": "readOnly", "networkAccess": False}
        return inspecting
    assert params["sandbox"] in {"read-only", "workspace-write"}
    return False


def _codex_workflow_event(root, thread_id, *, inspecting):
    if inspecting:
        report = codex_inspection_report("README.md")
    else:
        before = (root / "README.md").read_text().splitlines()[0]
        patch = f"*** Begin Patch\n*** Update File: README.md\n@@\n-{before}\n+{before}!\n+    code example\n*** End Patch"
        report = {"patch": patch}
    return {"method": "item/completed", "params": {"threadId": thread_id,
            "item": {"id": "response-1", "type": "agentMessage", "text": json.dumps(report)}}}


def test_new_conversation_after_completed_codex_work_uses_thread_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    threads_started: list[str] = []
    threads_resumed: list[str] = []

    class MockAppServerClient:
        def __init__(self, command: tuple[str, ...]) -> None:
            self.running = True

        async def start(self) -> None:
            return None

        async def request(self, method: str, params: dict[str, Any], *, timeout_seconds: float | None = None) -> dict[str, Any]:
            if method == "thread/start":
                th_id = f"thread-{len(threads_started) + 1}"
                threads_started.append(th_id)
                return {"thread": {"id": th_id}}
            if method == "thread/resume":
                th_id = params.get("threadId", "unknown")
                threads_resumed.append(th_id)
                return {"thread": {"id": th_id}}
            if method == "turn/start":
                self.inspecting = _codex_inspection_turn(params)
                return {"turn": {"id": "turn-1"}}
            return {}

        async def notifications(self, thread_id: str):
            yield _codex_workflow_event(tmp_path, thread_id, inspecting=self.inspecting)
            yield {
                "method": "turn/completed",
                "params": {"threadId": thread_id, "turn": {"id": "turn-1"}},
            }

        async def close(self, *, wait_timeout: float = 1.0) -> None:
            self.running = False

    monkeypatch.setattr("mana_agent.gateway.turn_engine.decide_chat_route", lambda **kwargs: _edit_decision())
    monkeypatch.setattr("mana_agent.gateway.turn_engine.handle_small_direct_edit", lambda *args, **kwargs: SimpleNamespace(handled=False))

    gateway = AgentChatGateway(tmp_path, coding_agent=True, auto_execute_plan=True, agent_tools=False)
    session_1 = gateway.create_session(frontend="cli")

    settings = _settings(worktree_isolation=False)
    shim = CodexCodingAgentShim(
        repo_root=tmp_path,
        codex_settings=settings,
        backend_factory=lambda: CodexCodingBackend(settings, client_factory=lambda cmd: MockAppServerClient(cmd)),
    )
    gateway._coding_agent = shim
    gateway._stack.coding_agent = shim

    _scoped_codex_workflow(gateway, monkeypatch)

    # Turn 1 in session 1: starts thread-1 via thread/start + turn/start
    assert not gateway.process_turn(session_1, "First task").error
    assert (tmp_path / "README.md").read_text().splitlines()[1] == "    code example"
    assert threads_started == ["thread-1"]
    assert threads_resumed == []

    # Turn 2 in session 1: reuses live runtime and calls turn/start only (no thread/resume)
    assert not gateway.process_turn(session_1, "Second task in same session").error
    assert threads_started == ["thread-1"]
    assert threads_resumed == []

    # Turn 3 in session 1: reuses live runtime and calls turn/start only
    assert not gateway.process_turn(session_1, "Third task in same session").error
    assert threads_started == ["thread-1"]
    assert threads_resumed == []

    # Recreated client: reconstructs session with persisted thread ID
    recreated_backend = CodexCodingBackend(
        settings,
        client_factory=lambda cmd: MockAppServerClient(cmd),
        resume_thread_id=shim.resume_thread_id,
    )
    task = CodingTask(task_id="recreated-gw-task", goal="Recreated client task", requires_repository_write=False)
    ws = WorkspaceContext(
        repository_path=tmp_path,
        worktree_path=tmp_path,
        working_directory=tmp_path,
        sandbox="readOnly",
        approval_policy=settings.approval_policy,
    )
    res = asyncio.run(recreated_backend.execute(task, ws))
    assert res.status == "completed"
    assert "thread-1" in threads_resumed

    # Start new conversation via /new
    session_2 = gateway.start_new_conversation(session_1, frontend="cli")
    assert session_2 != session_1
    assert shim.resume_thread_id == ""

    # Turn 1 in session 2: MUST start fresh thread-2 via thread/start
    assert not gateway.process_turn(session_2, "First task in new session").error
    assert threads_started == ["thread-1", "thread-2"]


def test_codex_session_switch_reconstructs_backend_and_resumes_persisted_thread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression test 22: Switching away to session 2 and switching back to session 1
    reconstructs the Codex backend and resumes the original persisted thread.
    """
    threads_started: list[str] = []
    threads_resumed: list[str] = []
    requests: list[str] = []

    class SwitchClient:
        def __init__(self, command: tuple[str, ...]) -> None:
            self.running = True

        async def start(self) -> None:
            return None

        async def request(self, method: str, params: dict[str, Any], *, timeout_seconds: float | None = None) -> dict[str, Any]:
            requests.append(method)
            if method == "thread/start":
                th_id = f"thread-switch-{len(threads_started) + 1}"
                threads_started.append(th_id)
                return {"thread": {"id": th_id}}
            if method == "thread/resume":
                th_id = params.get("threadId", "unknown")
                threads_resumed.append(th_id)
                return {"thread": {"id": th_id}}
            if method == "turn/start":
                self.inspecting = _codex_inspection_turn(params)
                return {"turn": {"id": "turn-1"}}
            return {}

        async def notifications(self, thread_id: str):
            yield _codex_workflow_event(tmp_path, thread_id, inspecting=self.inspecting)
            yield {
                "method": "turn/completed",
                "params": {"threadId": thread_id, "turn": {"id": "turn-1"}},
            }

        async def close(self, *, wait_timeout: float = 1.0) -> None:
            self.running = False

    monkeypatch.setattr("mana_agent.gateway.turn_engine.decide_chat_route", lambda **kwargs: _edit_decision())
    monkeypatch.setattr("mana_agent.gateway.turn_engine.handle_small_direct_edit", lambda *args, **kwargs: SimpleNamespace(handled=False))

    gateway = AgentChatGateway(tmp_path, coding_agent=True, auto_execute_plan=True, agent_tools=False)
    session_1 = gateway.create_session(frontend="cli")

    settings = _settings(worktree_isolation=False)
    shim = CodexCodingAgentShim(
        repo_root=tmp_path,
        codex_settings=settings,
        session_id=session_1,
        repository_id="repo-switch-test",
        backend_factory=lambda: CodexCodingBackend(
            settings,
            session_id=shim.session_id,
            repository_id=shim.repository_id or "",
            resume_thread_id=shim.resume_thread_id,
            client_factory=lambda cmd: SwitchClient(cmd),
        ),
    )
    gateway._coding_agent = shim
    gateway._stack.coding_agent = shim

    _scoped_codex_workflow(gateway, monkeypatch)

    # Session 1: Turn 1 -> starts thread-switch-1
    assert not gateway.process_turn(session_1, "Turn 1 in session 1").error
    assert threads_started == ["thread-switch-1"]
    assert threads_resumed == []

    # Switch away to Session 2
    session_2 = gateway.create_new_session(frontend="cli")
    assert not gateway.process_turn(session_2, "Turn 1 in session 2").error
    assert threads_started == ["thread-switch-1", "thread-switch-2"]

    # Switch back to Session 1
    gateway.switch_session(session_1, frontend="cli")
    assert gateway._chat_session_id == session_1
    assert shim.session_id == session_1

    # Turn in Session 1: must resume thread-switch-1
    assert not gateway.process_turn(session_1, "Turn 2 in session 1 after switch").error
    assert "thread-switch-1" in threads_resumed


def test_codex_explicit_delete_session_cleans_durable_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression test 17: Explicit session deletion cleans up durable Codex state."""
    class DummyClient:
        def __init__(self, command: tuple[str, ...]) -> None:
            self.running = True

        async def start(self) -> None:
            return None

        async def request(self, method: str, params: dict[str, Any], *, timeout_seconds: float | None = None) -> dict[str, Any]:
            if method == "thread/start":
                return {"thread": {"id": "th-to-delete"}}
            if method == "turn/start":
                self.inspecting = _codex_inspection_turn(params)
                return {"turn": {"id": "tu-1"}}
            return {}

        async def notifications(self, thread_id: str):
            yield _codex_workflow_event(tmp_path, thread_id, inspecting=self.inspecting)
            yield {"method": "turn/completed", "params": {"threadId": thread_id, "turn": {"id": "tu-1"}}}

        async def close(self, *, wait_timeout: float = 1.0) -> None:
            self.running = False

    monkeypatch.setattr("mana_agent.gateway.turn_engine.decide_chat_route", lambda **kwargs: _edit_decision())
    monkeypatch.setattr("mana_agent.gateway.turn_engine.handle_small_direct_edit", lambda *args, **kwargs: SimpleNamespace(handled=False))

    gateway = AgentChatGateway(tmp_path, coding_agent=True, auto_execute_plan=True, agent_tools=False)
    session_1 = gateway.create_session(frontend="cli")
    settings = _settings(worktree_isolation=False)
    shim = CodexCodingAgentShim(
        repo_root=tmp_path,
        codex_settings=settings,
        session_id=session_1,
        repository_id="repo-delete-test",
        backend_factory=lambda: CodexCodingBackend(
            settings,
            session_id=shim.session_id,
            repository_id=shim.repository_id or "",
            resume_thread_id=shim.resume_thread_id,
            client_factory=lambda cmd: DummyClient(cmd),
        ),
    )
    gateway._coding_agent = shim
    gateway._stack.coding_agent = shim

    _scoped_codex_workflow(gateway, monkeypatch)

    assert not gateway.process_turn(session_1, "Turn in session 1").error
    assert load_codex_session_thread("repo-delete-test", session_1) == "th-to-delete"

    # Explicit deletion
    gateway.delete_session(session_1)
    assert load_codex_session_thread("repo-delete-test", session_1) == ""


def test_session_generation_fence_rejects_late_events(tmp_path: Path) -> None:
    gateway = AgentChatGateway(tmp_path, coding_agent=False, agent_tools=False)
    session_1 = gateway.create_session(frontend="cli")
    gateway.process_turn(session_1, "Hello from session 1")

    # Start new conversation
    session_2 = gateway.start_new_conversation(session_1, frontend="cli")

    # Attempt to append message to old fenced session
    msg = gateway._append_session_message(
        session_1,
        role="assistant",
        content="Late message",
        turn_id="turn-late",
    )
    assert msg is None
    assert gateway.session_messages(session_1) == []


def test_repeated_new_conversations_under_rapid_invocations(tmp_path: Path) -> None:
    gateway = AgentChatGateway(tmp_path, coding_agent=False, agent_tools=False)
    current = gateway.create_session(frontend="cli")
    created_sessions = [current]

    for _ in range(5):
        current = gateway.start_new_conversation(current, frontend="cli")
        created_sessions.append(current)

    # All session IDs must be distinct and non-empty
    assert len(set(created_sessions)) == 6
    for old_sid in created_sessions[:-1]:
        assert old_sid in gateway._fenced_sessions
    assert created_sessions[-1] not in gateway._fenced_sessions
