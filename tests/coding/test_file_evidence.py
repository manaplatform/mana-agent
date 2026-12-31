"""File-based coding evidence store, gather policy, and concurrency."""

import errno
import json
import multiprocessing
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace

import pytest

from mana_agent.coding.file_evidence import (
    AssignmentEvidence, EvidenceConflict, FileEvidenceStore, current_summaries, ensure_evidence,
    evidence_needed, gather_stats, record_agent_edit, source_digest,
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

    def unexpected(*args, **kwargs):
        pytest.fail("A current record must bypass extraction and evidence writes")

    monkeypatch.setattr("mana_agent.coding.file_evidence.gather_stats", unexpected)
    monkeypatch.setattr("mana_agent.coding.file_evidence.atomic_write_json", unexpected)
    assert evidence_needed(first, first["sha256"]) is False
    assert evidence_needed(None, first["sha256"]) is True
    for assignment in (AssignmentEvidence(), AssignmentEvidence(), None):
        assert ensure_evidence(store, "app.py", assignment=assignment) == first


def test_agent_edit_updates_current_record(store, monkeypatch):
    ensure_evidence(store, "app.py")
    (store.root / "app.py").write_text("def handler():\n    return 2\n")
    assignment = AssignmentEvidence()
    record = record_agent_edit(store, "app.py", assignment=assignment)
    assert record["status"] == "current"
    assert record["last_modified_by"] == "agent"
    assert record["sha256"] == source_digest(store.root, "app.py")
    calls = []
    original = gather_stats

    def wrapped(root, path, **kwargs):
        calls.append(path)
        return original(root, path, **kwargs)

    monkeypatch.setattr("mana_agent.coding.file_evidence.gather_stats", wrapped)
    again = ensure_evidence(store, "app.py", assignment=assignment)
    assert again["sha256"] == record["sha256"]
    assert calls == []
    (store.root / "app.py").write_text("def handler():\n    return 3\n")
    changed = ensure_evidence(store, "app.py", assignment=assignment)
    assert changed["sha256"] != record["sha256"]
    assert changed["last_modified_by"] == "external"
    assert ensure_evidence(store, "app.py", assignment=assignment) == changed
    assert calls == ["app.py"]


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


def test_only_relevant_authorized_current_summaries(store):
    ensure_evidence(store, "app.py")
    ensure_evidence(store, "src/cli_scan.c")
    assert current_summaries(store) == ""
    summary = current_summaries(store, ["app.py", "src/cli_scan.c"], scope=["src"])
    assert "src/cli_scan.c" in summary and "app.py" not in summary
    (store.root / "src/cli_scan.c").write_text("int changed(void) { return 0; }\n")
    assert current_summaries(store, ["src/cli_scan.c"]) == ""


def test_concurrent_same_path_refresh_publishes_once(store, monkeypatch):
    from mana_agent.coding import file_evidence

    created = ensure_evidence(store, "app.py")
    (store.root / "app.py").write_text("def handler():\n    return 200\n")
    new_digest = source_digest(store.root, "app.py")
    writes = []
    original = file_evidence.atomic_write_json

    def count(target, record, **kwargs):
        writes.append(target.name)
        return original(target, record, **kwargs)

    monkeypatch.setattr(file_evidence, "atomic_write_json", count)
    start = Barrier(16)

    def refresh(_):
        instance = FileEvidenceStore(store.root, store.repository_id)
        start.wait(timeout=10)
        return ensure_evidence(instance, "app.py")

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(refresh, range(16)))
    assert new_digest != created["sha256"]
    assert all(record["sha256"] == new_digest for record in results)
    assert writes == ["app.py.json", "index.json"]


def test_stale_observation_cannot_restore_deleted_evidence(store):
    from mana_agent.repository_evidence.observations import source_snapshot

    ensure_evidence(store, "app.py")
    observed = source_snapshot(store.root, "app.py")
    (store.root / "app.py").unlink()
    record_agent_edit(store, "app.py", deleted=True)
    assert ensure_evidence(store, "app.py", snapshot=observed) is None
    assert store.read("app.py") is None
    assert store.list() == []


def test_index_failure_restores_previous_record(store, monkeypatch):
    original = ensure_evidence(store, "app.py")
    (store.root / "app.py").write_text("new content\n")

    def fail(*args):
        raise OSError("index write failed")

    with monkeypatch.context() as patch:
        patch.setattr(store, "_write_index_entry", fail)
        with pytest.raises(OSError, match="index write failed"):
            ensure_evidence(store, "app.py")
    assert store.read("app.py") == original
    assert store.list()[0]["sha256"] == original["sha256"]
    assert ensure_evidence(store, "app.py")["sha256"] == source_digest(store.root, "app.py")


def test_index_unlock_failure_preserves_committed_record(store, monkeypatch):
    """Included in the realtime Broadcast full-runtime acceptance gate."""
    from contextlib import contextmanager
    from mana_agent.coding import file_evidence

    ensure_evidence(store, "app.py")
    (store.root / "app.py").write_text("new content\n")
    file_lock = file_evidence._file_lock

    @contextmanager
    def fail_after_index_commit(path, **kwargs):
        with file_lock(path, **kwargs):
            yield
        if path == store._index_lock():
            raise OSError("index unlock failed")

    with monkeypatch.context() as patch:
        patch.setattr(file_evidence, "_file_lock", fail_after_index_commit)
        with pytest.raises(OSError, match="index unlock failed"):
            ensure_evidence(store, "app.py")
    assert store.read("app.py")["sha256"] == store.list()[0]["sha256"] == source_digest(store.root, "app.py")


def test_fifteen_concurrent_file_operations(store, monkeypatch):
    paths = [f"file_{index:02d}.py" for index in range(16)]
    for path in paths:
        (store.root / path).write_text(f"def item_{path[5:7]}():\n    return 1\n")

    writers = Barrier(len(paths))
    index_lock = FileEvidenceStore._index_lock
    barrier_timeout = 40 if os.name == "nt" else 10

    def contended_index_lock(instance):
        writers.wait(timeout=barrier_timeout)
        return index_lock(instance)

    def create(path):
        return ensure_evidence(FileEvidenceStore(store.root, store.repository_id), path)

    with monkeypatch.context() as patch:
        patch.setattr(FileEvidenceStore, "_index_lock", contended_index_lock)
        with ThreadPoolExecutor(max_workers=len(paths)) as pool:
            created = list(pool.map(create, paths))
    assert all(record["status"] == "current" for record in created)
    assert [row["path"] for row in store.list()] == paths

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
    index = json.loads(store.index_path.read_text(encoding="utf-8"))["paths"]
    assert set(index) == {"file_15.py"}
    assert index["file_15.py"]["sha256"] == source_digest(store.root, "file_15.py")


def _hold_evidence_record(path, channel):
    from mana_agent.coding.file_evidence import _file_lock

    with channel, _file_lock(Path(path)):
        channel.send("locked")
        if not channel.poll(20) or channel.recv() != "release":
            raise RuntimeError("Parent did not release the subprocess evidence lock")


def test_file_lock_excludes_spawned_store_and_reacquires(store, monkeypatch):
    """Run on Windows, macOS and Linux via the full-runtime acceptance gate."""
    from mana_agent.coding.file_evidence import _file_lock

    context = multiprocessing.get_context("spawn")
    parent, child = context.Pipe()
    path = store._path_lock("app.py")
    process = context.Process(target=_hold_evidence_record, args=(str(path), child))
    process.start()
    child.close()
    try:
        assert parent.poll(15) and parent.recv() == "locked"
        if os.name == "nt":
            with monkeypatch.context() as patch:
                patch.setattr("mana_agent.coding.file_evidence._LOCK_TIMEOUT", 0.1)
                with pytest.raises(TimeoutError, match="evidence lock"):
                    ensure_evidence(store, "app.py")
        else:
            import fcntl

            with path.open("r+b") as competing:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(competing.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert ensure_evidence(store, "src/cli_scan.c")["status"] == "current"
        parent.send("release")
        process.join(timeout=15)
        assert process.exitcode == 0
        with _file_lock(path):
            second = FileEvidenceStore(store.root, store.repository_id)
            assert ensure_evidence(second, "app.py")["status"] == "current"
            assert second.read("app.py")["sha256"] == source_digest(store.root, "app.py")
        with _file_lock(path, exclusive=False):
            with pytest.raises(RuntimeError, match="Cannot upgrade"):
                with _file_lock(path):
                    pytest.fail("Shared lock was upgraded")
        assert {row["path"] for row in store.list()} == {"app.py", "src/cli_scan.c"}
    finally:
        parent.close()
        if process.is_alive():
            process.terminate()
        process.join(timeout=5)


@pytest.mark.skipif(os.name != "nt", reason="Windows byte-range lock compatibility")
def test_windows_index_lock_blocks_legacy_handle_and_releases_on_error(store):
    import msvcrt

    from mana_agent.coding.file_evidence import _file_lock

    lock_path = store._index_lock()
    lock_path.parent.mkdir(parents=True)
    with lock_path.open("w+b") as legacy:
        with pytest.raises(RuntimeError, match="index update failed"):
            with _file_lock(lock_path):
                with pytest.raises(OSError) as conflict:
                    msvcrt.locking(legacy.fileno(), msvcrt.LK_NBLCK, 1)
                assert conflict.value.errno == errno.EACCES
                raise RuntimeError("index update failed")

        legacy.seek(0)
        msvcrt.locking(legacy.fileno(), msvcrt.LK_NBLCK, 1)
        msvcrt.locking(legacy.fileno(), msvcrt.LK_UNLCK, 1)


def test_mixed_concurrent_operations_leave_records_and_index_aligned(store):
    paths = [f"mixed_{index:02d}.py" for index in range(16)]
    for index, path in enumerate(paths):
        (store.root / path).write_text(f"value = {index}\n")
        if index % 4:
            ensure_evidence(store, path)

    def run(item):
        index, path = item
        if index % 4 == 0:
            return ensure_evidence(store, path)
        if index % 4 == 1:
            record = store.read(path)
            return store.update(path, {"notes": ["confirmed"]}, expected_sha256=record["sha256"])
        if index % 4 == 2:
            return store.read(path)
        return store.delete(path)

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(run, enumerate(paths)))
    assert all(results)
    indexed = {row["path"]: row["sha256"] for row in store.list()}
    for index, path in enumerate(paths):
        record = store.read(path)
        if index % 4 == 3:
            assert path not in indexed and record is None
        else:
            assert indexed[path] == record["sha256"] == source_digest(store.root, path)


def test_batch_ingest_uses_the_observed_snapshots_once(store, monkeypatch):
    from mana_agent.coding import file_evidence
    from mana_agent.repository_evidence.observations import source_snapshot

    snapshots = {path: source_snapshot(store.root, path) for path in ("app.py", "src/cli_scan.c")}
    ensure_evidence(store, "app.py", snapshot=snapshots["app.py"])
    authority = SimpleNamespace(activity=SimpleNamespace(attempt_id="attempt", repository_id="repo-test"),
                                workspace=SimpleNamespace(worktree_path=store.root))
    rows = [{"ok": True, "path": snapshot.path, "sha256": snapshot.digest} for snapshot in snapshots.values()]
    extraction = []
    original = gather_stats

    def gather(root, path, *, snapshot):
        extraction.append(path)
        return original(root, path, snapshot=snapshot)

    def unexpected_read(*args, **kwargs):
        pytest.fail("Ingestion should reuse the authorized snapshot")

    monkeypatch.setattr(file_evidence, "gather_stats", gather)
    monkeypatch.setattr(file_evidence, "source_snapshot", unexpected_read)
    result = SimpleNamespace(tool_name="batch_read_files", task_id="batch", operation_id="batch-read",
                             mutations=[], status="success", result={"files": [*rows, rows[1]]})
    ingest_operation(authority, result, snapshots=snapshots)
    assert extraction == ["src/cli_scan.c"]
    assert [record["path"] for record in result.result["file_evidence"]] == ["src/cli_scan.c"]
    ingest_operation(authority, result, snapshots=snapshots)
    assert extraction == ["src/cli_scan.c"]
    assert result.result["file_evidence"] == []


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
