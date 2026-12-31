from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from mana_agent.execution_supervisor.errors import EscrowIndexError
from mana_agent.execution_supervisor.models import CheckpointRecord, EscrowIndexStatus, EscrowResult, TaskRecord
from mana_agent.execution_supervisor.store import LocalExecutionStore


def _result(result_id: str, task_id: str, **kwargs) -> EscrowResult:
    return EscrowResult(result_id=result_id, task_id=task_id, execution_id=kwargs.pop("execution_id", task_id), **kwargs)


def test_nested_store_instances_share_the_os_lock_until_outer_exit(tmp_path, monkeypatch):
    from mana_agent.execution_supervisor import store as store_module

    first = LocalExecutionStore(tmp_path)
    acquire = store_module._acquire_file_lock
    release = store_module._release_file_lock
    acquisitions = []
    held = []

    def acquire_once(handle):
        # Fail immediately if the regression would block on the real OS lock.
        assert not held, "Same-thread reentry opened a second store lock"
        acquire(handle)
        acquisitions.append(handle)
        held.append(handle)

    def release_once(handle):
        assert held == [handle]
        release(handle)
        held.clear()

    monkeypatch.setattr(store_module, "_acquire_file_lock", acquire_once)
    monkeypatch.setattr(store_module, "_release_file_lock", release_once)
    with first.locked():
        second = LocalExecutionStore(tmp_path)
        with pytest.raises(RuntimeError, match="inner operation failed"):
            with second.locked():
                second.save_result(_result("nested_result", "task_1"))
                raise RuntimeError("inner operation failed")
        assert held == acquisitions
        assert len(acquisitions) == 1

    assert not held and acquisitions[0].closed
    assert first.lookup_results_for_task("task_1").results[0].result_id == "nested_result"
    assert len(acquisitions) == 2 and acquisitions[1].closed


def test_indexed_task_and_execution_lookup(tmp_path: Path) -> None:
    store = LocalExecutionStore(tmp_path)
    store.save_result(_result("result_1", "task_1", attempt_id="attempt_1"))
    lookup = store.lookup_results_for_task("task_1")
    assert lookup.status is EscrowIndexStatus.HIT
    assert [row.result_id for row in lookup.results] == ["result_1"]
    assert store.get_result_by_execution_id("task_1").result_id == "result_1"
    assert store.lookup_results_for_attempt("attempt_1").results[0].result_id == "result_1"


def test_authoritative_missing_task_lookup_does_not_inspect_payloads(tmp_path: Path, monkeypatch) -> None:
    store = LocalExecutionStore(tmp_path)
    store.save_result(_result("result_other", "task_other"))
    loads: list[str] = []
    original = store.get_result

    def track(result_id: str):
        loads.append(result_id)
        return original(result_id)

    monkeypatch.setattr(store, "get_result", track)
    lookup = store.lookup_results_for_task("task_missing")
    assert lookup.status is EscrowIndexStatus.CONFIRMED_ABSENCE
    assert lookup.results == []
    assert loads == []


def test_warm_hits_reuse_inventory_and_a_second_writer_invalidates_coverage(tmp_path, monkeypatch):
    store = LocalExecutionStore(tmp_path)
    store.save_result(_result("result_1", "task_1"))
    counts = []
    count = store._json_count

    def tracked(path):
        counts.append(path.name)
        return count(path)

    monkeypatch.setattr(store, "_json_count", tracked)
    assert store.lookup_results_for_task("task_1").status is EscrowIndexStatus.HIT
    assert counts
    counts.clear()
    assert store.lookup_results_for_task("task_1").status is EscrowIndexStatus.HIT
    assert counts == []
    second = LocalExecutionStore(tmp_path)
    second.save_result(_result("result_2", "task_2"))
    assert store.lookup_results_for_task("task_2").status is EscrowIndexStatus.HIT
    assert counts
    counts.clear()
    assert store.lookup_results_for_task("absent").status is EscrowIndexStatus.CONFIRMED_ABSENCE
    assert counts


def test_recovery_checkpoint_inventory_refreshes_after_a_second_writer(tmp_path, monkeypatch):
    store = LocalExecutionStore(tmp_path)
    checkpoint = CheckpointRecord(task_id="task_1", attempt_id="attempt_1", state_version=1)
    store.save_checkpoint(checkpoint)
    latest = store.recovery_checkpoints({"task_1", "task_2"})
    assert latest("task_1") == (checkpoint, 1)
    assert latest("task_2") == (None, 0)
    second = LocalExecutionStore(tmp_path)
    later = CheckpointRecord(task_id="task_1", attempt_id="attempt_2", state_version=2)
    second.save_checkpoint(later)
    assert latest("task_1") == (later, 2)


def test_multiple_attempts_are_indexed_separately(tmp_path: Path) -> None:
    store = LocalExecutionStore(tmp_path)
    store.save_result(_result("result_a", "task_retry", attempt_id="attempt_a"))
    store.save_result(_result("result_b", "task_retry_2", execution_id="task_retry_2", attempt_id="attempt_b"))
    assert [row.result_id for row in store.results_for_task("task_retry")] == ["result_a"]
    assert store.lookup_results_for_attempt("attempt_b").results[0].result_id == "result_b"


def test_legacy_result_migration_builds_indexes(tmp_path: Path) -> None:
    results = tmp_path / "results"
    results.mkdir()
    payload = _result("result_legacy", "task_legacy").model_dump(mode="json")
    (results / "result_legacy.json").write_text(json.dumps(payload), encoding="utf-8")
    store = LocalExecutionStore(tmp_path)
    lookup = store.lookup_results_for_task("task_legacy")
    assert lookup.status is EscrowIndexStatus.HIT
    assert lookup.results[0].result_id == "result_legacy"
    meta = json.loads((tmp_path / "results_index_meta.json").read_text(encoding="utf-8"))
    assert meta["coverage"] == "complete"
    assert meta["indexed_count"] == 1


def test_interrupted_index_update_is_repaired(tmp_path: Path) -> None:
    store = LocalExecutionStore(tmp_path)
    store.save_result(_result("result_live", "task_live"))
    (tmp_path / "results_by_task" / "task_live.json").unlink()
    lookup = store.lookup_results_for_task("task_live")
    assert lookup.status is EscrowIndexStatus.HIT
    assert lookup.results[0].result_id == "result_live"


def test_missing_referenced_result_fails_closed(tmp_path: Path) -> None:
    store = LocalExecutionStore(tmp_path)
    store.save_result(_result("result_gone", "task_gone"))
    (tmp_path / "results" / "result_gone.json").unlink()
    with pytest.raises(EscrowIndexError):
        store.lookup_results_for_task("task_gone")


def test_corrupt_index_is_repaired_from_authoritative_results(tmp_path: Path) -> None:
    store = LocalExecutionStore(tmp_path)
    store.save_result(_result("result_ok", "task_ok"))
    (tmp_path / "results_by_task" / "task_ok.json").write_text("{", encoding="utf-8")
    lookup = store.lookup_results_for_task("task_ok")
    assert lookup.status is EscrowIndexStatus.HIT
    assert lookup.results[0].result_id == "result_ok"


def test_empty_warm_index_entry_is_repaired_instead_of_confirming_absence(tmp_path: Path) -> None:
    store = LocalExecutionStore(tmp_path)
    store.save_result(_result("result_saved", "task_saved", attempt_id="attempt_saved"))
    assert store.lookup_results_for_attempt("attempt_saved").status is EscrowIndexStatus.HIT
    # An in-place replacement can leave the directory stamp unchanged.
    (tmp_path / "results_by_attempt" / "attempt_saved.json").write_text('{"result_ids": []}', encoding="utf-8")
    repaired = store.lookup_results_for_attempt("attempt_saved")
    assert repaired.status is EscrowIndexStatus.HIT
    assert [row.result_id for row in repaired.results] == ["result_saved"]


def test_concurrent_writes_and_lookups(tmp_path: Path) -> None:
    store = LocalExecutionStore(tmp_path)

    def write(index: int) -> None:
        store.save_result(_result(f"result_{index}", f"task_{index}"))

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(write, range(20)))
        lookups = list(pool.map(lambda index: store.lookup_results_for_task(f"task_{index}"), range(20)))
    assert all(item.status is EscrowIndexStatus.HIT for item in lookups)


def test_workspace_isolation_filters_foreign_results(tmp_path: Path) -> None:
    store = LocalExecutionStore(tmp_path)
    store.create_task(TaskRecord(task_id="task_ws", workspace_id="workspace_a"))
    store.save_result(_result("result_ws", "task_ws"))
    isolated = store.lookup_results_for_task("task_ws", workspace_id="workspace_b")
    assert isolated.status is EscrowIndexStatus.CONFIRMED_ABSENCE
    owned = store.lookup_results_for_task("task_ws", workspace_id="workspace_a")
    assert owned.status is EscrowIndexStatus.HIT


def test_large_historical_store_miss_does_not_load_unrelated_payloads(tmp_path: Path, monkeypatch) -> None:
    store = LocalExecutionStore(tmp_path)
    for index in range(40):
        store.save_result(_result(f"result_{index}", f"task_{index}"))
    loads: list[str] = []
    original = store.get_result

    def track(result_id: str):
        loads.append(result_id)
        return original(result_id)

    monkeypatch.setattr(store, "get_result", track)
    lookup = store.lookup_results_for_task("task_missing")
    assert lookup.status is EscrowIndexStatus.CONFIRMED_ABSENCE
    assert loads == []
