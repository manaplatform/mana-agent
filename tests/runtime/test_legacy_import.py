from __future__ import annotations

import json
from pathlib import Path

from mana_agent.services.execution_event_hub import get_execution_event_hub
from mana_agent.sessions.migration import DashboardConversationMigration
from mana_agent.workspaces.paths import mana_home


def test_import_preserves_existing_session_and_is_repeatable(tmp_path, monkeypatch):
    monkeypatch.setenv("MANA_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    project.mkdir()
    legacy = mana_home() / "repositories/old/dashboard/conversations/conv_test"
    legacy.mkdir(parents=True)
    (legacy / "meta.json").write_text(json.dumps({"root": str(project), "conversation_id": "conv_test", "title": "Imported"}))
    (legacy / "notes.txt").write_text("repository notes")
    message = {"message_id": "old1", "role": "user", "content": "Read notes",
               "execution_id": "turn_old", "created_at": "2025-09-10T14:00:00+00:00",
               "attachments": [{"filename": "notes.txt", "storage_path": "notes.txt"},
                               {"filename": "outside.txt", "storage_path": str(tmp_path / "outside.txt")}]}
    (tmp_path / "outside.txt").write_text("blocked")
    (legacy / "messages.jsonl").write_text(json.dumps(message) + "\n")
    (legacy / "events.jsonl").write_text(json.dumps(
        {"event_id": "old_event", "type": "turn.started", "execution_id": "turn_old", "sequence": 44}
    ) + "\n")
    importer = DashboardConversationMigration()
    session, = importer.run()
    record = importer.workspaces.store.get_session(session)
    saved, = importer.history.list(session)
    assert saved.message_id == "old1"
    assert saved.created_at == message["created_at"]
    assert len(saved.attachments) == 1
    assert Path(saved.attachments[0]["storage_path"]).read_text() == "repository notes"
    assert importer.run() == []
    importer.history.append(session, role="assistant", content="new work", turn_id="turn_new")
    (legacy / ".migrated-to-session.json").unlink()
    assert importer.run() == [session]
    assert [item.content for item in importer.history.list(session)] == ["Read notes", "new work"]
    events = get_execution_event_hub().history(conversation_id=session, repository_id=record.primary_repository_id)
    assert [item["event_id"] for item in events] == ["old_event"]
    assert (legacy / "messages.jsonl").is_file()
