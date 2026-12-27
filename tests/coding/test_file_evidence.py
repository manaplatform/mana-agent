"""File-based coding evidence store, gather policy, and concurrency."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

from mana_agent.coding.file_evidence import (
    AssignmentEvidence, EvidenceConflict, FileEvidenceStore, ensure_evidence, gather_stats,
    investigation_needed, record_agent_edit, source_digest,
)
from mana_agent.multi_agent.tools.tool_result import FileMutationEvidence, ToolOperationResult
from mana_agent.repository_evidence.observations import ingest_operation


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("MANA_HOME", str(tmp_path / "mana-home"))
    root = tmp_path / "repo"
    root.mkdir()
    (root / "app.py").write_text("def handler():\n    return 1\n")
    (root / "src").mkdir()
    (root / "src" / "cli_scan.c").write_text("int recon_subcommand(void) { return 0; }\n")
    return FileEvidenceStore(root, "repo-test")


def test_unknown_status_is_never_written(store):
    with pytest.raises(ValueError, match="current or stale"):
        store.create("app.py", {"status": "unknown", "summary": "nope"})
    assert store.read("app.py") is None
    assert not (store.directory / "app.py.json").exists()


def test_missing_or_unhashable_source_creates_no_file(store):
    with pytest.raises(ValueError, match="verified source hash"):
        store.create("missing.py", {"summary": "absent"})
    assert store.read("missing.py") is None
    assert gather_stats(store.root, "missing.py") is None


def test_hash_match_skips_regather(store, monkeypatch):
    first = ensure_evidence(store, "app.py")
    assert first["status"] == "current"
    calls = []
    original = gather_stats

    def wrapped(root, path):
        calls.append(path)
        return original(root, path)

    monkeypatch.setattr("mana_agent.coding.file_evidence.gather_stats", wrapped)
    second = ensure_evidence(store, "app.py")
    assert second["sha256"] == first["sha256"]
    assert calls == []


def test_agent_edit_updates_current_record(store, monkeypatch):
    ensure_evidence(store, "app.py")
    (store.root / "app.py").write_text("def handler():\n    return 2\n")
    assignment = AssignmentEvidence()
    record = record_agent_edit(store, "app.py", assignment=assignment)
    assert record["status"] == "current"
    assert record["last_modified_by"] == "agent"
    assert record["sha256"] == source_digest(store.root, "app.py")
    assert assignment.was_modified("app.py")
    calls = []
    original = gather_stats

    def wrapped(root, path):
        calls.append(path)
        return original(root, path)

    monkeypatch.setattr("mana_agent.coding.file_evidence.gather_stats", wrapped)
    again = ensure_evidence(store, "app.py", assignment=assignment)
    assert again["sha256"] == record["sha256"]
    assert calls == []


def test_same_file_hash_conflict_fails(store):
    record = ensure_evidence(store, "app.py")
    with pytest.raises(EvidenceConflict, match="reload"):
        store.update("app.py", {"summary": "changed"}, expected_sha256="0" * 64)
    with pytest.raises(EvidenceConflict, match="stored sha256"):
        store.update("app.py", {"summary": "changed"})
    assert store.read("app.py")["sha256"] == record["sha256"]


def test_index_query_and_nested_path(store):
    ensure_evidence(store, "src/cli_scan.c")
    listed = store.list()
    assert listed[0]["path"] == "src/cli_scan.c"
    assert store.query(symbols=["recon_subcommand"])[0]["path"] == "src/cli_scan.c"
    assert (store.directory / "src" / "cli_scan.c.json").is_file()
    assert (store.directory / "index.json").is_file()


def test_investigation_is_rare_for_known_files(store):
    ensure_evidence(store, "app.py")
    assert investigation_needed(store, ["app.py"]) is False
    assert investigation_needed(store, ["src"]) is True


def test_fifteen_concurrent_file_operations(store):
    paths = [f"file_{index:02d}.py" for index in range(16)]
    for path in paths:
        (store.root / path).write_text(f"def item_{path[5:7]}():\n    return 1\n")

    def create(path):
        return ensure_evidence(store, path)

    with ThreadPoolExecutor(max_workers=16) as pool:
        created = list(pool.map(create, paths))
    assert all(record["status"] == "current" for record in created)
    assert len(store.list()) == 16

    def read(path):
        return store.read(path)

    with ThreadPoolExecutor(max_workers=16) as pool:
        reads = list(pool.map(read, paths))
    assert all(record and record["status"] == "current" for record in reads)

    def update(path):
        current = store.read(path)
        return store.update(path, {"notes": [f"seen {path}"]}, expected_sha256=current["sha256"])

    with ThreadPoolExecutor(max_workers=16) as pool:
        updated = list(pool.map(update, paths))
    assert all(record["notes"] == [f"seen {record['path']}"] for record in updated)

    def delete(path):
        return store.delete(path)

    with ThreadPoolExecutor(max_workers=16) as pool:
        deleted = list(pool.map(delete, paths[:15]))
    assert all(deleted)
    remaining = store.list()
    assert [row["path"] for row in remaining] == ["file_15.py"]
    index = (store.directory / "index.json").read_text()
    assert "file_00.py" not in index
    assert "file_15.py" in index


def test_ingest_records_file_evidence_and_writes_no_board_rows(store, tmp_path):
    from mana_agent.persistence.workspace_db import WorkspaceDatabase
    from mana_agent.repository_evidence.service import RepositoryEvidenceBoard

    db = WorkspaceDatabase("file-evidence", db_path=tmp_path / "workspace.db")
    board = RepositoryEvidenceBoard(db=db, repository_id="repo-test", root=store.root)
    task = SimpleNamespace(evidence_refs=[])
    authority = SimpleNamespace(
        activity=SimpleNamespace(attempt_id="attempt-1", repository_id="repo-test"),
        taskboard=SimpleNamespace(evidence_board=lambda **_: board, get_task=lambda _: task,
                                  update_task=lambda *_args, **_fields: None),
        workspace=SimpleNamespace(worktree_path=store.root),
    )
    digest = source_digest(store.root, "app.py")
    result = ToolOperationResult(
        tool_call_id="read", operation_id="read", operation_attempt_id="read-1", task_id="task-1",
        attempt_id="attempt-1", attempt_generation=1, decision_id="decision-1", agent_id="worker",
        status="success", tool_name="read_file",
        result={"ok": True, "path": "app.py", "content": "def handler():\n    return 1\n", "sha256": digest},
    )
    ingest_operation(authority, result)
    record = store.read("app.py")
    assert record["status"] == "current"
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM repository_evidence").fetchone()[0] == 0

    (store.root / "app.py").write_text("def handler():\n    return 3\n")
    after = source_digest(store.root, "app.py")
    edit = ToolOperationResult(
        tool_call_id="edit", operation_id="edit", operation_attempt_id="edit-1", task_id="task-1",
        attempt_id="attempt-1", attempt_generation=1, decision_id="decision-1", agent_id="worker",
        status="success", tool_name="write_file", result={"ok": True},
        mutations=[FileMutationEvidence(path="app.py", operation="edit", before_sha256=digest, after_sha256=after)],
    )
    ingest_operation(authority, edit)
    updated = store.read("app.py")
    assert updated["status"] == "current"
    assert updated["last_modified_by"] == "agent"
    assert updated["sha256"] == after
    db.close()
