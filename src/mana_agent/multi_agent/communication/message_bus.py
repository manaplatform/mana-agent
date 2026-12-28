from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mana_agent.multi_agent.core.ids import new_message_id
from mana_agent.multi_agent.core.types import AgentMessage, MessageType, to_jsonable
from mana_agent.multi_agent.taskboard.store import message_from_dict
from mana_agent.persistence.workspace_db import get_workspace_db
from mana_agent.persistence.workspace_repository import WorkspaceRepository
from mana_agent.workspaces.paths import workspace_dir
from mana_agent.workspaces.service import WorkspaceService

MACHINE_KINDS = frozenset({"machine", "progress", "receipt", "invalidation", "control"})


class MessageBus:
    def __init__(self, root: str | Path = ".", *, max_messages_per_task: int = 24) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        service = WorkspaceService()
        repo = service.register_repository(self.root)
        workspace = service.workspace_for_repository(repo.repository_id)
        self.workspace_id = workspace.workspace_id
        self.db = get_workspace_db(self.workspace_id)
        self.repository = WorkspaceRepository(self.workspace_id, db=self.db)
        self.path = workspace_dir(workspace.workspace_id) / "taskboard" / "messages.jsonl"
        self.messages: dict[str, AgentMessage] = {}
        self.max_messages_per_task = max(1, int(max_messages_per_task))
        self._load()

    def send(
        self,
        *,
        task_id: str,
        from_agent_id: str,
        to_agent_id: str | None,
        message_type: MessageType,
        content: str,
        discussion_id: str | None = None,
        root_task_id: str = "",
        evidence_references: list[str] | None = None,
        confidence: float = 0.0,
        requested_action: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> AgentMessage:
        if not str(task_id).strip() or not str(from_agent_id).strip():
            raise ValueError("task_id and from_agent_id are required")
        if not 0.0 <= float(confidence) <= 1.0:
            raise ValueError("confidence must be between 0 and 1")
        meta = dict(metadata or {})
        machine = str(meta.get("kind") or meta.get("traffic") or "") in MACHINE_KINDS
        if not machine:
            task_messages = sum(
                1 for item in self.messages.values()
                if item.task_id == task_id and str((item.metadata or {}).get("kind") or "") not in MACHINE_KINDS
            )
            if task_messages >= self.max_messages_per_task:
                raise RuntimeError(f"agent communication budget exhausted for task {task_id}")
        message = AgentMessage(
            message_id=new_message_id(),
            discussion_id=discussion_id,
            from_agent_id=from_agent_id,
            to_agent_id=to_agent_id,
            task_id=task_id,
            message_type=message_type,
            content=content.strip(),
            root_task_id=str(root_task_id or task_id).strip(),
            evidence_references=list(dict.fromkeys(str(item).strip() for item in (evidence_references or []) if str(item).strip())),
            confidence=float(confidence),
            requested_action=str(requested_action or "").strip(),
            metadata=meta,
        )
        self.messages[message.message_id] = message
        self.repository.save_message(message)
        self._publish_machine(message)
        return message

    def broadcast(self, task_id: str, from_agent_id: str, message_type: MessageType, content: str) -> AgentMessage:
        return self.send(task_id=task_id, from_agent_id=from_agent_id, to_agent_id=None, message_type=message_type, content=content)

    def inbox(self, agent_id: str, *, task_id: str | None = None, root_task_id: str | None = None) -> list[AgentMessage]:
        rows = []
        for item in self.messages.values():
            if task_id and item.task_id != task_id:
                continue
            if root_task_id and (item.root_task_id or item.task_id) != root_task_id:
                continue
            kind = str((item.metadata or {}).get("kind") or "")
            if item.to_agent_id == agent_id:
                rows.append(item)
            elif item.to_agent_id is None and kind not in MACHINE_KINDS:
                # Discussion broadcasts stay task-scoped; machine traffic uses BroadcastHub.
                if task_id or root_task_id:
                    rows.append(item)
        return rows

    def thread(self, discussion_id: str) -> list[AgentMessage]:
        return [item for item in self.messages.values() if item.discussion_id == discussion_id]

    def mark_read(self, message_id: str, agent_id: str) -> None:
        message = self.messages[message_id]
        read_by = list(message.metadata.get("read_by", []))
        if agent_id not in read_by:
            read_by.append(agent_id)
        message.metadata["read_by"] = read_by
        self.repository.save_message(message)

    def _publish_machine(self, message: AgentMessage) -> None:
        kind = str((message.metadata or {}).get("kind") or "")
        if kind not in MACHINE_KINDS:
            return
        try:
            from mana_agent.multi_agent.communication.broadcast import publish_board_change
            publish_board_change(
                root=self.root, producer=message.from_agent_id, topic=kind,
                event_type=message.message_type.value, task_id=message.task_id,
                root_task_id=message.root_task_id or message.task_id,
                payload={"message_id": message.message_id, "content": message.content[:500]},
            )
        except Exception:
            pass

    def _load(self) -> None:
        self.messages = {m.message_id: m for m in self.repository.list_all_messages()}
