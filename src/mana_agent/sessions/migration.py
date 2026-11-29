from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path

from mana_agent.chat.attachments import AttachmentStore, DEFAULT_MAX_FILE_SIZE_BYTES
from mana_agent.runtime.ownership import WorkspaceBusyError, workspace_writer
from mana_agent.services.chat_session_history import ChatSessionHistory
from mana_agent.services.execution_event_hub import conversation_events_path, get_execution_event_hub
from mana_agent.workspaces.paths import mana_home
from mana_agent.workspaces.service import WorkspaceService
from mana_agent.workspaces.store import atomic_write_json

SCHEMA_VERSION = 2


def _object(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _rows(path: Path) -> Iterator[tuple[int, dict]]:
    if not path.is_file() or path.is_symlink():
        return
    with path.open(encoding="utf-8", errors="replace") as source:
        for index, line in enumerate(source):
            try:
                value = json.loads(line)
            except ValueError:
                continue
            if isinstance(value, dict):
                yield index, value


def _stable_id(prefix: str, session: str, index: int) -> str:
    return prefix + hashlib.sha256(f"{session}:{index}".encode()).hexdigest()[:24]


def legacy_conversation_session_id(conversation_id: str) -> str:
    return "session_" + hashlib.sha256(f"dashboard:{conversation_id}".encode()).hexdigest()[:20]


class LegacyConversationMigration:
    """Resume a one-way import into canonical workspace sessions."""

    def __init__(self, workspaces: WorkspaceService | None = None, history: ChatSessionHistory | None = None) -> None:
        self.workspaces = workspaces or WorkspaceService()
        self.history = history or ChatSessionHistory()

    def run(self) -> list[str]:
        migrated: list[str] = []
        for meta_path in sorted(mana_home().glob("repositories/*/dashboard/conversations/*/meta.json")):
            source = meta_path.parent
            marker = source / ".migrated-to-session.json"
            if source.is_symlink() or marker.is_symlink() or not source.resolve().is_relative_to(mana_home()):
                continue
            receipt = _object(marker)
            if receipt.get("schema_version") == SCHEMA_VERSION:
                continue
            payload = _object(meta_path)
            raw_root = payload.get("root")
            if not isinstance(raw_root, str) or not raw_root or meta_path.is_symlink():
                continue
            root = Path(raw_root).expanduser().resolve()
            if not root.is_dir():
                continue
            conversation_id = str(payload.get("conversation_id") or source.name)
            sid = legacy_conversation_session_id(conversation_id)
            try:
                with workspace_writer(root):
                    if _object(marker).get("schema_version") == SCHEMA_VERSION:
                        continue
                    self._import(source, payload, root, sid, conversation_id)
                    atomic_write_json(marker, {"session_id": sid, "schema_version": SCHEMA_VERSION})
                    migrated.append(sid)
            except WorkspaceBusyError:
                # The owning client can finish first. The old source remains
                # available and can be retried the next time a frontend opens.
                continue
        return migrated

    def _import(self, source: Path, payload: dict, root: Path, sid: str, old_id: str) -> None:
        try:
            record = self.workspaces.store.get_session(sid)
        except FileNotFoundError:
            record = self.workspaces.create_session(root, session_id=sid)
            record.title = str(payload.get("title") or "New chat")[:120]
            record.created_at = str(payload.get("created_at") or record.created_at)
            record.opened_at = record.created_at
            record.updated_at = str(payload.get("updated_at") or record.updated_at)
            self.workspaces.store.save_session(record)
        else:
            if Path(record.cwd).resolve() != root:
                raise ValueError("Legacy conversation maps to a session in another workspace.")
        seen = set()
        existing_keys = set()
        for _, row in _rows(self.history.path(sid)):
            seen.add(row.get("message_id"))
            existing_keys.add((row.get("role"), row.get("turn_id"), row.get("created_at")))
        for index, item in _rows(source / "messages.jsonl"):
            role = str(item.get("role") or "system")
            turn = str(item.get("execution_id") or f"migration-{index}")
            stamp = str(item.get("created_at") or record.created_at)
            message = str(item.get("message_id") or _stable_id("msg_import_", sid, index))
            if message in seen or (not item.get("message_id") and (role, turn, stamp) in existing_keys):
                continue
            metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
            attachments = item.get("attachments") or metadata.get("attachments")
            self.history.append(
                sid, role=role, content=str(item.get("content") or ""), turn_id=turn,
                message_id=message, created_at=stamp,
                metadata={key: value for key, value in metadata.items() if key != "attachments"},
                attachments=self._attachments(source, sid, index, attachments),
            )
            seen.add(message)
        hub = get_execution_event_hub()
        journal = conversation_events_path(record.primary_repository_id, sid)
        recorded = {event.get("event_id") for _, event in _rows(journal)}
        for index, item in _rows(source / "events.jsonl"):
            event_id = str(item.get("event_id") or item.get("id") or _stable_id("evt_import_", sid, index))
            if event_id in recorded:
                continue
            recorded.add(event_id)
            item.pop("sequence", None)
            item.setdefault("timestamp", record.created_at)
            item.setdefault("started_at", item["timestamp"])
            if item.get("session_id") == old_id:
                item["session_id"] = sid
            hub.publish({**item, "event_id": event_id}, conversation_id=sid,
                        repository_id=record.primary_repository_id, authoritative=True)

    @staticmethod
    def _attachments(source: Path, sid: str, index: int, items) -> list[dict]:
        results = []
        if not isinstance(items, list):
            return results
        source = source.resolve()
        for offset, item in enumerate(items[:10]):
            if not isinstance(item, dict):
                continue
            filename = item.get("filename")
            old_path = item.get("storage_path")
            if not isinstance(filename, str) or not isinstance(old_path, str):
                continue
            target = (source / old_path).resolve()
            if not target.is_relative_to(source) or not target.is_file():
                continue
            with target.open("rb") as handle:
                content = handle.read(DEFAULT_MAX_FILE_SIZE_BYTES + 1)
            try:
                result = AttachmentStore.save(
                    session_id=sid, filename=filename, content=content,
                    attachment_id=_stable_id("att_import_", sid, index * 10 + offset),
                )
            except ValueError:
                continue
            results.append(result.to_dict())
        return results


DashboardConversationMigration = LegacyConversationMigration
