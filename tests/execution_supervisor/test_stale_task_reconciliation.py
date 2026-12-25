from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from mana_agent.execution_supervisor.config import ExecutionSupervisorConfig
from mana_agent.execution_supervisor.models import EscrowResult, EscrowStatus, ExecutionState, TaskRecord, VerificationStatus
from mana_agent.execution_supervisor.recovery_runtime import invalidate_initialization_recovery
from mana_agent.execution_supervisor.store import LocalExecutionStore
from mana_agent.execution_supervisor.supervisor import ExecutionSupervisor
from types import SimpleNamespace


def _supervisor(tmp_path: Path) -> ExecutionSupervisor:
    return ExecutionSupervisor(
        ExecutionSupervisorConfig(root=tmp_path / "execution", startup_recovery=False),
        startup_recovery=False,
    )


def test_historical_completed_execution_repairs_nonterminal_task(tmp_path: Path) -> None:
    supervisor = _supervisor(tmp_path)
    store = supervisor.store
    task = TaskRecord(task_id="task_done", state=ExecutionState.RUNNING)
    store.create_task(task)
    store.save_result(
        EscrowResult(
            result_id="result_done",
            task_id="task_done",
            execution_id="task_done",
            status=EscrowStatus.AVAILABLE,
            supervisor_state=ExecutionState.COMPLETED.value,
            verification_status=VerificationStatus.PASSED,
        )
    )
    summary = supervisor.recover()
    assert store.get_task("task_done").state is ExecutionState.COMPLETED
    assert "task_done" in summary.recovered


def test_historical_failed_execution_repairs_task(tmp_path: Path) -> None:
    supervisor = _supervisor(tmp_path)
    store = supervisor.store
    store.create_task(TaskRecord(task_id="task_failed", state=ExecutionState.RUNNING))
    store.save_result(
        EscrowResult(
            result_id="result_failed",
            task_id="task_failed",
            execution_id="task_failed",
            status=EscrowStatus.STORED,
            supervisor_state=ExecutionState.FAILED.value,
            verification_status=VerificationStatus.PENDING,
        )
    )
    supervisor.recover()
    assert store.get_task("task_failed").state is ExecutionState.FAILED


def test_legitimate_waiting_task_is_preserved(tmp_path: Path) -> None:
    supervisor = _supervisor(tmp_path)
    store = supervisor.store
    store.create_task(
        TaskRecord(
            task_id="task_wait",
            state=ExecutionState.WAITING,
            waiting_inbox_item_id="inbox_live",
            waiting_reason="waiting_for_approval",
        )
    )
    summary = supervisor.recover()
    assert store.get_task("task_wait").state is ExecutionState.WAITING
    assert "task_wait" in summary.unchanged


def test_legitimate_scheduled_retry_is_preserved(tmp_path: Path) -> None:
    supervisor = _supervisor(tmp_path)
    store = supervisor.store
    store.create_task(
        TaskRecord(
            task_id="task_retry",
            state=ExecutionState.RETRY_SCHEDULED,
            retry_not_before=datetime.now(timezone.utc) + timedelta(hours=1),
        )
    )
    summary = supervisor.recover()
    assert store.get_task("task_retry").state is ExecutionState.RETRY_SCHEDULED
    assert "task_retry" in summary.unchanged


def test_missing_execution_result_does_not_invent_success(tmp_path: Path) -> None:
    supervisor = _supervisor(tmp_path)
    store = supervisor.store
    store.create_task(TaskRecord(task_id="task_missing", state=ExecutionState.RETRY_SCHEDULED))
    supervisor.recover()
    assert store.get_task("task_missing").state is ExecutionState.RETRY_SCHEDULED


def test_expired_remain_blocked_wait_is_preserved(tmp_path: Path) -> None:
    supervisor = _supervisor(tmp_path)
    store = supervisor.store
    store.create_task(
        TaskRecord(
            task_id="task_blocked",
            state=ExecutionState.WAITING,
            waiting_inbox_item_id="inbox_blocked",
            checkpoint_id="checkpoint_blocked",
        )
    )
    supervisor._inbox_item = lambda _item_id: SimpleNamespace(
        inbox_item_id="inbox_blocked",
        status=SimpleNamespace(value="expired"),
        escalation_policy=SimpleNamespace(expiry_behavior=SimpleNamespace(value="remain_blocked")),
        minimal_context={},
        resume_completed_at=None,
        resume_claim_id="",
        checkpoint_id="checkpoint_blocked",
    )
    supervisor.recover()
    assert store.get_task("task_blocked").state is ExecutionState.WAITING


def test_expired_lease_without_result_stays_recoverable(tmp_path: Path) -> None:
    supervisor = _supervisor(tmp_path)
    store = supervisor.store
    store.create_task(
        TaskRecord(
            task_id="task_lease",
            state=ExecutionState.RUNNING,
            lease_owner="worker_old",
            lease_expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
        )
    )
    summary = supervisor.recover()
    recovered = store.get_task("task_lease")
    assert recovered.state is not ExecutionState.COMPLETED
    assert "task_lease" in summary.recovered or "task_lease" in summary.retry_scheduled or "task_lease" in summary.intervention_required


def test_repeated_startup_without_changed_evidence_keeps_retry_scheduled(tmp_path: Path) -> None:
    supervisor = _supervisor(tmp_path)
    store = supervisor.store
    store.create_task(TaskRecord(task_id="task_repeat", state=ExecutionState.RETRY_SCHEDULED))
    first = supervisor.recover()
    second = supervisor.recover()
    assert store.get_task("task_repeat").state is ExecutionState.RETRY_SCHEDULED
    assert "task_repeat" in first.unchanged
    assert "task_repeat" in second.unchanged
    fingerprint = store.get_recovery_fingerprint("task_repeat")
    assert fingerprint is not None
    assert fingerprint["state"] == "retry_scheduled"
    assert second.result_records_inspected == 0
    assert second.index_misses >= 1
