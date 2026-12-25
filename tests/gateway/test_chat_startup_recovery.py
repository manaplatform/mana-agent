from __future__ import annotations

from pathlib import Path

from mana_agent.execution_supervisor.recovery_runtime import initialization_recovery_stats
from mana_agent.gateway.chat_gateway import AgentChatGateway


def test_chat_gateway_shares_one_supervisor_and_recovers_once(tmp_path: Path) -> None:
    gateway = AgentChatGateway(tmp_path, coding_agent=False, agent_tools=False)
    assert gateway.fleet_service.execution_supervisor is gateway._lane_coordinator.execution_supervisor
    stats = initialization_recovery_stats(gateway._lane_coordinator.execution_supervisor.config.root)
    assert stats["invocation_count"] == 1
    gateway._lane_coordinator.recover(supervise=True, initialization=True)
    stats_after = initialization_recovery_stats(gateway._lane_coordinator.execution_supervisor.config.root)
    assert stats_after["invocation_count"] == 1
