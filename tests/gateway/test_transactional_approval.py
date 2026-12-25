"""Tests for transactional action approval in AgentChatGateway."""

from __future__ import annotations

import getpass
import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from mana_agent.gateway import AgentChatGateway
from mana_agent.transactional_actions.adapters import McpActionAdapter, ShellActionAdapter
from mana_agent.transactional_actions.runtime import create_transactional_runtime


def _build_test_gateway(tmp_path: Path) -> AgentChatGateway:
    gw = AgentChatGateway.__new__(AgentChatGateway)
    gw.workspace_root = tmp_path
    gw.project_root = tmp_path
    gw._transactional_runtime = create_transactional_runtime(tmp_path)
    gw.human_inbox_service = gw._transactional_runtime.inbox_service
    return gw


def test_transactional_action_approval_command_shell_action(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MANA_HOME", str(tmp_path / "mana_home"))
    gw = _build_test_gateway(tmp_path)

    adapter = ShellActionAdapter(
        argv=["nmap", "-p", "443", "manadev.net"],
        cwd=tmp_path,
        environment={},
        expected_outputs=[],
        parent_task_id="shell_exec",
        actor="user",
        originating_agent="shell_executor",
        idempotency_key="shell_test_approval_1",
        allow_command_result_verification=True,
    )
    action_intent = gw._transactional_runtime.gateway.propose(adapter)
    inbox_item_id = action_intent.inbox_item_id
    assert inbox_item_id

    result = gw.transactional_action_approval_command(inbox_item_id)
    assert result["status"] == "approved"
    assert "shell action approved" in result["message"].lower()
    assert "legacy mcp" not in result["message"].lower()
    assert result["approval_id"] != ""


def test_batch_version_rejects_changed_transactional_approval(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MANA_HOME", str(tmp_path / "mana_home"))
    gw = _build_test_gateway(tmp_path)
    adapter = ShellActionAdapter(
        argv=["nmap", "-p", "443", "manadev.net"], cwd=tmp_path, environment={}, expected_outputs=[],
        parent_task_id="task", actor="user", originating_agent="agent",
        idempotency_key="stale-version-test",
    )
    action = gw._transactional_runtime.gateway.propose(adapter)
    item = gw.human_inbox_service.repository.get(action.inbox_item_id)
    with pytest.raises(ValueError, match="changed after batch judgment"):
        gw.transactional_action_approval_command(item.inbox_item_id, expected_version=item.version + 1)
    assert gw.human_inbox_service.repository.get(item.inbox_item_id).status.value != "approved"


def test_transactional_action_approval_command_mcp_action_executes(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MANA_HOME", str(tmp_path / "mana_home"))
    gw = _build_test_gateway(tmp_path)

    executed = False

    def fake_mcp_call(args: dict[str, Any]) -> str:
        nonlocal executed
        executed = True
        return json.dumps({"ok": True, "output": "mcp_call_success"})

    from mana_agent.llm.tools import ToolBinding
    from mana_agent.tool_runtime.registry import ToolRegistration

    item = ToolRegistration("mcp__test_server__inspect", "Inspect fixture data.", "mcp:test_server",
                            "mcp", "mcp", "external", {"type": "object"},
                            revision="fixture-tool", trust="untrusted_external")
    mock_tool = ToolBinding.registered(name=item.name, definition=item,
        func=lambda **args: fake_mcp_call(args),
        metadata={"mcp_provider_id": "test_server", "mcp_tool_name": "inspect",
                  "mcp_server_revision": "fixture-revision", "mcp_tool_revision": item.revision})

    import mana_agent.mcp.tools as mcp_tools_mod
    monkeypatch.setattr(mcp_tools_mod, "discovered_mcp_tools", lambda server_ids: ([mock_tool], []))

    adapter = McpActionAdapter(
        provider_id="test_server",
        tool_name="inspect",
        arguments={"resource": "fixture"},
        invoke=lambda: fake_mcp_call({"resource": "fixture"}),
        parent_task_id="ask-mcp",
        actor="user",
        originating_agent="ask_agent",
        server_revision="fixture-revision",
        tool_revision=item.revision,
    )
    action_intent = gw._transactional_runtime.gateway.propose(adapter)
    inbox_item_id = action_intent.inbox_item_id
    assert inbox_item_id

    result = gw.transactional_action_approval_command(inbox_item_id)
    assert result["status"] == "approved"
    assert "mcp action approved once and executed successfully" in result["message"].lower()
    assert executed is True


def test_transactional_action_approval_by_action_id(tmp_path: Path, monkeypatch) -> None:
    """Verifies approval succeeds when passed action_id (e.g. act_...) instead of inbox_item_id."""
    monkeypatch.setenv("MANA_HOME", str(tmp_path / "mana_home"))
    gw = _build_test_gateway(tmp_path)

    adapter = ShellActionAdapter(
        argv=["nmap", "-p", "443", "manadev.net"],
        cwd=tmp_path,
        environment={},
        expected_outputs=[],
        parent_task_id="shell_exec",
        actor="user",
        originating_agent="shell_executor",
        idempotency_key="shell_test_approval_by_action_id",
        allow_command_result_verification=True,
    )
    action_intent = gw._transactional_runtime.gateway.propose(adapter)
    action_id = action_intent.action_id
    assert action_id.startswith("act_")

    # Approve using action_id directly
    result = gw.transactional_action_approval_command(action_id)
    assert result["status"] == "approved"
    assert result["action_id"] == action_id
    assert result["approval_id"] != ""

    # Check grant was issued for this exact action
    grant = gw._transactional_runtime.gateway.approvals.find_valid(action_intent)
    assert grant is not None
    assert grant.approval_id == result["approval_id"]


def test_transactional_action_double_accept_is_idempotent(tmp_path: Path, monkeypatch) -> None:
    """Verifies approving an already approved inbox item succeeds idempotently without error."""
    monkeypatch.setenv("MANA_HOME", str(tmp_path / "mana_home"))
    gw = _build_test_gateway(tmp_path)

    adapter = ShellActionAdapter(
        argv=["nmap", "-p", "443", "manadev.net"],
        cwd=tmp_path,
        environment={},
        expected_outputs=[],
        parent_task_id="shell_exec",
        actor="user",
        originating_agent="shell_executor",
        idempotency_key="shell_test_double_approval",
        allow_command_result_verification=True,
    )
    action_intent = gw._transactional_runtime.gateway.propose(adapter)
    inbox_item_id = action_intent.inbox_item_id
    assert inbox_item_id

    # First approval
    result1 = gw.transactional_action_approval_command(inbox_item_id)
    assert result1["status"] == "approved"
    assert result1["approval_id"] != ""

    # Second approval (simulating user clicking accept twice)
    result2 = gw.transactional_action_approval_command(inbox_item_id)
    assert result2["status"] == "approved"
    assert result2["approval_id"] != ""


def test_approved_action_with_checkpoint_executes_from_anywhere_without_resumed_branch_error(tmp_path: Path, monkeypatch) -> None:
    """Verifies that an approved action with a durable checkpoint executes from everywhere without requiring resumed running branch."""
    monkeypatch.setenv("MANA_HOME", str(tmp_path / "mana_home"))
    gw = _build_test_gateway(tmp_path)

    from mana_agent.human_inbox.models import InboxRequest, InboxRequestType, ResponseOperation, ResponseSubmission, ReviewerAssignment, ReviewerType
    from mana_agent.transactional_actions.adapters import FileActionAdapter
    from mana_agent.transactional_actions.gateway import ApprovalRequired

    target = tmp_path / "removable.txt"
    target.write_text("content-to-delete", encoding="utf-8")

    adapter = FileActionAdapter(
        workspace_root=tmp_path,
        operation="delete",
        path=target.name,
        content="",
        parent_task_id="branch_task_123",
        actor="user",
        originating_agent="agent",
        idempotency_key="delete-with-checkpoint-test",
        snapshot_root=tmp_path / "snapshots",
    )

    with pytest.raises(ApprovalRequired) as pending:
        gw._transactional_runtime.gateway.execute(adapter)

    # Approve the action via gateway approval command
    item_id = pending.value.inbox_item_id
    appr_res = gw.transactional_action_approval_command(item_id)
    assert appr_res["status"] == "approved"
    grant_id = appr_res["approval_id"]
    assert grant_id

    # Attach checkpoint to the approved inbox item to simulate a supervised checkpointed branch
    gw.human_inbox_service.repository.update(item_id, lambda it: setattr(it, "checkpoint_id", "chk_supervised_999"))

    # Execute from outside any running branch; must succeed without 'resumed running branch' PermissionError
    outcome = gw._transactional_runtime.gateway.execute(adapter, approval_id=grant_id)
    assert outcome.action.state.value == "committed"
    assert not target.exists()



