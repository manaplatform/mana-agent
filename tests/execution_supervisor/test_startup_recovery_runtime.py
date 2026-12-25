from __future__ import annotations

import threading
from pathlib import Path

import pytest

from mana_agent.execution_supervisor.config import ExecutionSupervisorConfig
from mana_agent.execution_supervisor.recovery_runtime import (
    InitializationRecoveryState,
    initialization_recovery_state,
    initialization_recovery_stats,
    invalidate_initialization_recovery,
    run_initialization_recovery,
)
from mana_agent.execution_supervisor.supervisor import ExecutionSupervisor
from mana_agent.gateway.lane_coordinator import LaneCoordinator


def test_concurrent_initialization_callers_join_single_flight(tmp_path: Path) -> None:
    started = threading.Event()
    release = threading.Event()
    calls = {"count": 0}

    def operation() -> str:
        calls["count"] += 1
        started.set()
        release.wait(timeout=2)
        return "ok"

    results: list[str] = []

    def worker() -> None:
        results.append(run_initialization_recovery(tmp_path, operation))

    first = threading.Thread(target=worker)
    second = threading.Thread(target=worker)
    first.start()
    assert started.wait(timeout=2)
    second.start()
    release.set()
    first.join(timeout=2)
    second.join(timeout=2)
    assert calls["count"] == 1
    assert results == ["ok", "ok"]
    assert initialization_recovery_state(tmp_path) is InitializationRecoveryState.SUCCEEDED
    assert initialization_recovery_stats(tmp_path)["invocation_count"] == 1


def test_failed_initialization_recovery_propagates_and_allows_retry(tmp_path: Path) -> None:
    calls = {"count": 0}

    def boom() -> str:
        calls["count"] += 1
        raise RuntimeError("recovery failed")

    with pytest.raises(RuntimeError, match="recovery failed"):
        run_initialization_recovery(tmp_path, boom)
    assert initialization_recovery_state(tmp_path) is InitializationRecoveryState.FAILED
    with pytest.raises(RuntimeError, match="recovery failed"):
        run_initialization_recovery(tmp_path, boom)
    assert calls["count"] == 2

    def ok() -> str:
        calls["count"] += 1
        return "recovered"

    assert run_initialization_recovery(tmp_path, ok) == "recovered"
    assert initialization_recovery_state(tmp_path) is InitializationRecoveryState.SUCCEEDED


def test_independent_recovery_namespaces_do_not_share_state(tmp_path: Path) -> None:
    left = tmp_path / "left"
    right = tmp_path / "right"
    left.mkdir()
    right.mkdir()
    assert run_initialization_recovery(left, lambda: "left") == "left"
    assert run_initialization_recovery(right, lambda: "right") == "right"
    assert initialization_recovery_stats(left)["invocation_count"] == 1
    assert initialization_recovery_stats(right)["invocation_count"] == 1


def test_supervisor_startup_recovery_runs_once_per_store(tmp_path: Path) -> None:
    config = ExecutionSupervisorConfig(root=tmp_path / "execution")
    first = ExecutionSupervisor(config)
    second = ExecutionSupervisor(config)
    assert first.startup_recovery_summary is not None
    assert second.startup_recovery_summary is first.startup_recovery_summary
    assert initialization_recovery_stats(config.root)["invocation_count"] == 1


def test_explicit_runtime_recovery_still_runs_after_startup(tmp_path: Path) -> None:
    supervisor = ExecutionSupervisor(ExecutionSupervisorConfig(root=tmp_path / "execution"))
    summary = supervisor.recover()
    assert summary.scanned >= 0
    invalidate_initialization_recovery(supervisor.config.root)
    restarted = ExecutionSupervisor(supervisor.config)
    assert restarted.startup_recovery_summary is not None
    assert initialization_recovery_state(supervisor.config.root) is InitializationRecoveryState.SUCCEEDED


def test_lane_coordinator_does_not_repeat_startup_recovery(tmp_path: Path) -> None:
    coordinator = LaneCoordinator(tmp_path)
    stats_after_init = initialization_recovery_stats(coordinator.execution_supervisor.config.root)
    coordinator.recover(supervise=True, initialization=True)
    stats_after_second = initialization_recovery_stats(coordinator.execution_supervisor.config.root)
    assert stats_after_init["invocation_count"] == 1
    assert stats_after_second["invocation_count"] == 1
