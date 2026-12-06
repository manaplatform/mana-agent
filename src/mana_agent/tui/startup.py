"""Internal handoff from the terminal bootstrap to the chat gateway."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from mana_agent.gateway import AgentChatGateway


@dataclass(frozen=True)
class TuiRuntime:
    gateway: AgentChatGateway
    session_id: str
    close: Callable[[], None]
