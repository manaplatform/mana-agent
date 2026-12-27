from __future__ import annotations

import hashlib
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from mana_agent.execution_supervisor.config import ExecutionSupervisorConfig
from mana_agent.execution_supervisor.cli import _decision, _operator_retry_decision, tasks_app
from mana_agent.execution_supervisor.errors import (
    BudgetExceededError,
    ConcurrentUpdateError,
    InvalidTransitionError,
    LeaseConflictError,
    RetrySafetyError,
    StaleLeaseError,
    TaskNotFoundError,
    CompletionVerificationError,
)
from mana_agent.execution_supervisor.models import (
    ActionEffectScope,
    ActionRecord,
    ActionRequestState,
    BudgetOverrunAction,
    BudgetOverrunFinalizationDecision,
    CheckpointRecord,
    CompletionContract,
    CompletionContractType,
    ExecutionState,
    EscrowResult,
    HumanRecoveryDecisionAction,
    LostLeaseOutcome,
    ReconciliationOutcome,
    RecoveryAction,
    RecoveryDecision,
    RecoveryInterventionReason,
    RecoveryInterventionRecord,
    RetryCategory,
    SideEffectClassification,
    TaskRecord,
    VerificationStatus,
    WaitPolicy,
)
from mana_agent.execution_supervisor.store import LocalExecutionStore
from mana_agent.execution_supervisor.supervisor import ExecutionSupervisor
from mana_agent.integrations.codex.provider import (
    CodexExecutionMetadata,
    CodexExecutionMode,
    CodexExecutionState,
)


class FakeClock:
    def __init__(self) -> None:
        self.value = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.value

    def advance(self, seconds: int) -> None:
        self.value += timedelta(seconds=seconds)


@pytest.fixture
def runtime(tmp_path):
    clock = FakeClock()
    config = ExecutionSupervisorConfig(
        root=tmp_path / "execution",
        lease_seconds=10,
        heartbeat_seconds=2,
        base_backoff_seconds=1,
        max_backoff_seconds=60,
    )
    supervisor = ExecutionSupervisor(config, clock=clock)
    return supervisor, clock, tmp_path


def create(supervisor, tmp_path, **changes):
    options = {
        "routing_decision_id": "decision_test",
        "side_effect_classification": SideEffectClassification.READ_ONLY,
        "workspace_path": tmp_path,
    }
    options.update(changes)
    return supervisor.create_task(**options)


def running(supervisor, task):
    supervisor.queue(task.task_id)
    leased, token = supervisor.acquire_lease(task.task_id, owner="worker-a")
    supervisor.start(task.task_id, attempt_id=leased.attempt_id, lease_token=token)
    return leased.attempt_id, token


def test_codex_metadata_is_durable_in_task_checkpoint_and_result(runtime):
    supervisor, clock, tmp_path = runtime
    task = create(supervisor, tmp_path, runtime_provider="codex")
    attempt_id, token = running(supervisor, task)
    metadata = CodexExecutionMetadata(
        task.task_id,
        "codex",
        CodexExecutionMode.SUBSCRIPTION,
        CodexExecutionState.COMPLETED,
        "codex/subscription",
        accounting_reference=f"codex-accounting:{task.task_id}",
        routing_reason=("coding task", "quota healthy"),
        decision_id=f"codex-decision:{task.task_id}",
    )

    checkpoint = supervisor.checkpoint(
        task.task_id,
        attempt_id=attempt_id,
        lease_token=token,
        resume_payload={"cursor": 1},
        provider_metadata=metadata,
    )
    result_task = supervisor.submit_result(
        task.task_id,
        attempt_id=attempt_id,
        lease_token=token,
        payload={"answer": "ok"},
        provider_metadata=metadata,
    )

    from mana_agent.execution_supervisor.recovery_runtime import invalidate_initialization_recovery
    invalidate_initialization_recovery(supervisor.config.root)
    restarted = ExecutionSupervisor(supervisor.config, clock=clock)
    assert restarted.store.get_task(task.task_id).provider_metadata["selected_resource"] == "codex/subscription"
    assert restarted.store.get_checkpoint(checkpoint.checkpoint_id).provider_metadata["accounting_reference"] == f"codex-accounting:{task.task_id}"
    escrow = restarted.store.get_result(result_task.result_id)
    assert escrow.provider_metadata["decision_id"] == f"codex-decision:{task.task_id}"


def test_codex_auth_failure_is_durable_and_actionable(runtime):
    supervisor, _clock, tmp_path = runtime
    task = create(supervisor, tmp_path, runtime_provider="codex")
    metadata = {
        "execution_id": task.task_id,
        "provider": "codex",
        "mode": "subscription",
        "state": "AUTH_REQUIRED",
        "selected_resource": "codex/subscription",
        "failure_reason": "subscription expired",
    }
    supervisor.transition(task.task_id, ExecutionState.FAILED, reason="subscription expired")
    result = supervisor.record_terminal_result(
        task.task_id,
        state=ExecutionState.FAILED,
        reason="subscription expired",
        provider_metadata=metadata,
        error_metadata={"state": "AUTH_REQUIRED", "action": "reauthenticate"},
    )

    restarted = ExecutionSupervisor(supervisor.config, startup_recovery=False)
    restored = restarted.store.get_result(result.result_id)
    assert restored.provider_metadata["state"] == "AUTH_REQUIRED"
    assert restored.error_metadata["action"] == "reauthenticate"


def test_codex_failed_fallback_preserves_both_failures_in_escrow(runtime):
    supervisor, _clock, tmp_path = runtime
    task = create(supervisor, tmp_path, runtime_provider="codex")
    metadata = {
        "execution_id": task.task_id,
        "provider": "codex",
        "mode": "subscription",
        "state": "RESOURCE_UNAVAILABLE",
        "selected_resource": "codex/subscription",
        "failure_reason": "subscription quota exhausted",
        "fallback_failure_reason": "API resource unavailable",
        "fallback_path": [
            {"from": "subscription", "to": "api", "reason": "quota exhausted"},
            {"from": "api", "to": "", "reason": "API resource unavailable"},
        ],
        "accounting_reference": "codex-accounting:execution-1",
        "decision_id": "codex-decision:execution-1",
    }
    supervisor.persist_provider_metadata(task.task_id, metadata)
    supervisor.transition(task.task_id, ExecutionState.FAILED, reason="API resource unavailable")
    result = supervisor.record_terminal_result(
        task.task_id,
        state=ExecutionState.FAILED,
        reason="API resource unavailable",
    )

    restarted = ExecutionSupervisor(supervisor.config, startup_recovery=False)
    restored = restarted.store.get_result(result.result_id)
    assert restored.provider_metadata["failure_reason"] == "subscription quota exhausted"
    assert restored.provider_metadata["fallback_failure_reason"] == "API resource unavailable"
    assert len(restored.provider_metadata["fallback_path"]) == 2
    assert restored.provider_metadata["accounting_reference"] == "codex-accounting:execution-1"


def decision(task_id, **changes):
    options = {
        "decision_id": "decision_recovery",
        "task_id": task_id,
        "action": RecoveryAction.RETRY,
        "retry_category": RetryCategory.TOOL,
        "reason": "explicit test recovery",
        "safe_to_continue": True,
    }
    options.update(changes)
    return RecoveryDecision(**options)


def test_valid_and_invalid_state_transitions_are_recorded(runtime):
    supervisor, _clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    assert supervisor.queue(task.task_id).state == ExecutionState.QUEUED
    with pytest.raises(InvalidTransitionError):
        supervisor.transition(task.task_id, ExecutionState.COMPLETED)
    assert supervisor.store.events_for_task(task.task_id)[-1]["event_type"] == "invalid_transition"


def test_configuration_rejects_heartbeat_not_shorter_than_lease(tmp_path):
    with pytest.raises(ValidationError, match="heartbeat must be shorter"):
        ExecutionSupervisorConfig(
            root=tmp_path,
            lease_seconds=10,
            heartbeat_seconds=10,
        )


def test_atomic_compare_and_set_rejects_stale_writer(runtime):
    supervisor, _clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    first = supervisor.store.get_task(task.task_id)
    second = supervisor.store.get_task(task.task_id)
    first.assigned_agent = "one"
    supervisor.store.compare_and_set(first, 0)
    second.assigned_agent = "two"
    with pytest.raises(ConcurrentUpdateError):
        supervisor.store.compare_and_set(second, 0)


def test_concurrent_lease_acquisition_has_one_winner(runtime):
    supervisor, _clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    supervisor.queue(task.task_id)

    def claim(owner):
        try:
            return supervisor.acquire_lease(task.task_id, owner=owner)[0].lease_owner
        except LeaseConflictError:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(claim, ["one", "two"]))
    assert rows.count("conflict") == 1


def test_waiting_investigations_free_capacity_for_follow_up(runtime):
    supervisor, _clock, tmp_path = runtime
    parent = create(supervisor, tmp_path)
    waiting_children = []
    for _ in range(supervisor.config.max_concurrent_children):
        child = create(supervisor, tmp_path, parent_task_id=parent.task_id)
        attempt_id, token = running(supervisor, child)
        checkpoint = supervisor.checkpoint(
            child.task_id, attempt_id=attempt_id, lease_token=token, resume_payload={"reads_complete": True},
        )
        supervisor.transition(child.task_id, ExecutionState.WAITING, reason="Evidence requirements remain unsatisfied")
        waiting_children.append((child.task_id, attempt_id, checkpoint.checkpoint_id))

    follow_up = create(supervisor, tmp_path, parent_task_id=parent.task_id)
    attempt_id, _ = running(supervisor, follow_up)
    assert supervisor.get_task(follow_up.task_id).attempt_id == attempt_id
    for task_id, attempt_id, checkpoint_id in waiting_children:
        child = supervisor.get_task(task_id)
        assert child.state is ExecutionState.WAITING
        assert child.attempt_id == attempt_id
        assert child.checkpoint_id == checkpoint_id


@pytest.mark.parametrize("resume_method", ["resume_running", "start", "transition"])
def test_waiting_child_must_reacquire_capacity(runtime, resume_method):
    supervisor, _clock, tmp_path = runtime
    parent = create(supervisor, tmp_path)
    waiting = create(supervisor, tmp_path, parent_task_id=parent.task_id)
    attempt_id, token = running(supervisor, waiting)
    supervisor.transition(waiting.task_id, ExecutionState.WAITING, reason="Waiting for evidence")

    active = [create(supervisor, tmp_path, parent_task_id=parent.task_id)
              for _ in range(supervisor.config.max_concurrent_children)]
    for child in active:
        running(supervisor, child)

    def resume():
        if resume_method == "transition":
            return supervisor.transition(waiting.task_id, ExecutionState.RUNNING, attempt_id=attempt_id)
        return getattr(supervisor, resume_method)(waiting.task_id, attempt_id=attempt_id, lease_token=token)

    overflow = create(supervisor, tmp_path, parent_task_id=parent.task_id)
    supervisor.queue(overflow.task_id)
    with pytest.raises(LeaseConflictError, match="maximum concurrent supervised children reached"):
        supervisor.acquire_lease(overflow.task_id, owner="worker-b")
    with pytest.raises(LeaseConflictError, match="maximum concurrent supervised children reached"):
        resume()
    assert supervisor.get_task(waiting.task_id).state is ExecutionState.WAITING
    assert supervisor.get_task(overflow.task_id).state is ExecutionState.QUEUED

    supervisor.transition(active[0].task_id, ExecutionState.WAITING, reason="Waiting for evidence")
    resumed = resume()
    assert resumed.state is ExecutionState.RUNNING
    assert resumed.attempt_id == attempt_id
    with pytest.raises(LeaseConflictError, match="maximum concurrent supervised children reached"):
        supervisor.acquire_lease(overflow.task_id, owner="worker-b")


def test_heartbeat_renews_lease_and_stale_token_is_rejected(runtime):
    supervisor, clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    attempt_id, token = running(supervisor, task)
    original = supervisor.store.get_task(task.task_id).lease_expires_at
    clock.advance(3)
    renewed = supervisor.heartbeat(task.task_id, attempt_id=attempt_id, lease_token=token)
    assert renewed.lease_expires_at > original
    with pytest.raises(StaleLeaseError):
        supervisor.heartbeat(task.task_id, attempt_id=attempt_id, lease_token="stale")


def test_lease_renewal_surfaces_ownership_loss_after_operation(runtime, monkeypatch):
    supervisor, _clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    attempt_id, token = running(supervisor, task)

    def lose_ownership(*_args, **_kwargs):
        raise StaleLeaseError("lease ownership lost")

    monkeypatch.setattr(supervisor, "heartbeat", lose_ownership)
    with pytest.raises(StaleLeaseError, match="lease ownership lost"):
        with supervisor.lease_renewal(
            task.task_id,
            attempt_id=attempt_id,
            lease_token=token,
        ):
            time.sleep(2.2)


def test_unstarted_lease_can_be_released_without_reusing_attempt(runtime):
    supervisor, _clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    supervisor.queue(task.task_id)
    leased, token = supervisor.acquire_lease(task.task_id, owner="worker-a")
    released = supervisor.release_lease(
        task.task_id,
        attempt_id=leased.attempt_id,
        lease_token=token,
        reason="worker declined before execution",
    )
    assert released.state == ExecutionState.QUEUED
    replacement, _replacement_token = supervisor.acquire_lease(task.task_id, owner="worker-b")
    assert replacement.attempt_id != leased.attempt_id


def test_expired_read_only_lease_recovers_once_and_rejects_old_result(runtime):
    supervisor, clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    attempt_id, token = running(supervisor, task)
    clock.advance(11)
    first = supervisor.recover()
    second = supervisor.recover()
    assert task.task_id in first.retry_scheduled
    assert task.task_id in second.unchanged
    clock.advance(2)
    supervisor.release_retry(task.task_id)
    with pytest.raises(StaleLeaseError):
        supervisor.submit_result(task.task_id, attempt_id=attempt_id, lease_token=token, payload={})


def test_restart_runs_startup_recovery_for_lost_worker(runtime):
    supervisor, clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    running(supervisor, task)
    clock.advance(11)
    from mana_agent.execution_supervisor.recovery_runtime import invalidate_initialization_recovery
    invalidate_initialization_recovery(supervisor.config.root)
    restarted = ExecutionSupervisor(supervisor.config, clock=clock)
    recovered = restarted.store.get_task(task.task_id)
    assert recovered.state == ExecutionState.RETRY_SCHEDULED
    assert task.task_id in restarted.startup_recovery_summary.retry_scheduled


def test_restart_after_creation_preserves_unstarted_task(runtime):
    supervisor, clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    from mana_agent.execution_supervisor.recovery_runtime import invalidate_initialization_recovery
    invalidate_initialization_recovery(supervisor.config.root)
    restarted = ExecutionSupervisor(supervisor.config, clock=clock)
    assert restarted.store.get_task(task.task_id).state == ExecutionState.CREATED


def test_restart_during_cancellation_finishes_cooperatively(runtime):
    supervisor, clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    running(supervisor, task)
    supervisor.transition(
        task.task_id,
        ExecutionState.CANCELLING,
        reason="operator cancellation interrupted by process exit",
    )
    from mana_agent.execution_supervisor.recovery_runtime import invalidate_initialization_recovery
    invalidate_initialization_recovery(supervisor.config.root)
    restarted = ExecutionSupervisor(supervisor.config, clock=clock)
    recovered = restarted.store.get_task(task.task_id)
    assert recovered.state == ExecutionState.CANCELLED
    assert recovered.cancellation_status.value == "completed"


def test_ambiguous_lost_lease_creates_durable_review_intervention_without_retry(runtime):
    supervisor, clock, tmp_path = runtime
    task = create(
        supervisor,
        tmp_path,
        side_effect_classification=SideEffectClassification.NON_IDEMPOTENT,
    )
    attempt_id, _token = running(supervisor, task)
    action = ActionRecord(
        execution_id=task.task_id,
        attempt_id=attempt_id,
        attempt_generation=1,
        tool_name="external_api_call",
        action_fingerprint="fp-api",
        classification=SideEffectClassification.NON_IDEMPOTENT,
        request_state=ActionRequestState.STARTED,
    )
    supervisor.store.save_action(action)
    clock.advance(11)
    first = supervisor.recover()
    blocked = supervisor.store.get_task(task.task_id)
    interventions = supervisor.store.recovery_interventions_for_task(task.task_id)

    assert task.task_id in first.intervention_required
    assert blocked.state == ExecutionState.RECOVERY_REVIEW_REQUIRED
    assert blocked.attempt_ids == [attempt_id]  # no duplicate execution was created
    assert len(interventions) == 1
    intervention = interventions[0]
    assert intervention.task_id == task.task_id
    assert intervention.execution_id == task.task_id
    assert intervention.attempt_id == attempt_id
    assert intervention.execution_state == "interrupted"
    assert intervention.last_lease_owner == "worker-a"
    assert intervention.lease_expiry == clock() - timedelta(seconds=1)
    assert intervention.terminal_state == ExecutionState.RECOVERY_REVIEW_REQUIRED
    assert intervention.external_side_effects_possible is True
    assert {
        "status": "blocked",
        "reason": "AMBIGUOUS_LOST_LEASE",
        "action": "human_review_required",
    }.items() <= intervention.model_dump(mode="json").items()
    assert first.intervention_records == [intervention]

    second = supervisor.recover()
    assert supervisor.store.get_task(task.task_id).attempt_ids == [attempt_id]
    assert supervisor.store.recovery_interventions_for_task(task.task_id) == [intervention]
    assert task.task_id not in second.retry_scheduled
    assert second.intervention_records == [intervention]


def test_p09_test_a_lost_lease_before_side_effects_auto_recovers(runtime):
    """P0.9 Test A: Lost lease during model/reasoning/read-only work with no started side effects automatically recovers."""
    supervisor, clock, tmp_path = runtime
    task = create(
        supervisor,
        tmp_path,
        side_effect_classification=SideEffectClassification.UNKNOWN,
    )
    attempt_id, _token = running(supervisor, task)
    clock.advance(11)
    # Recover should automatically schedule retry, NOT produce AMBIGUOUS_LOST_LEASE
    summary = supervisor.recover()
    assert task.task_id in summary.retry_scheduled
    assert task.task_id not in summary.intervention_required
    recovered_task = supervisor.store.get_task(task.task_id)
    assert recovered_task.state in {ExecutionState.RETRY_SCHEDULED, ExecutionState.QUEUED}
    assert supervisor.store.recovery_interventions_for_task(task.task_id) == []


def test_p09_test_f_durable_external_receipt_prevents_replay(runtime):
    """P0.9 Test F: Consequential action with durable success receipt is reused, not replayed or blocked."""
    supervisor, clock, tmp_path = runtime
    task = create(
        supervisor,
        tmp_path,
        side_effect_classification=SideEffectClassification.NON_IDEMPOTENT,
    )
    attempt_id, token = running(supervisor, task)
    action = ActionRecord(
        execution_id=task.task_id,
        attempt_id=attempt_id,
        attempt_generation=1,
        tool_name="cloud_deploy",
        action_fingerprint="fp-deploy",
        classification=SideEffectClassification.NON_IDEMPOTENT,
        request_state=ActionRequestState.SUCCEEDED,
        external_receipt="deploy-receipt-12345",
        verification_state={
            "resume_checkpoint_id": "checkpoint-after-deploy",
            "next_stage": "VERIFY_DEPLOYMENT",
        },
    )
    supervisor.store.save_action(action)
    clock.advance(11)
    summary = supervisor.recover()
    assert task.task_id in summary.recovered
    assert task.task_id not in summary.retry_scheduled
    assert task.task_id not in summary.intervention_required
    assert supervisor.store.recovery_interventions_for_task(task.task_id) == []
    consumed = supervisor.store.get_action(action.action_id)
    assert consumed.request_state == ActionRequestState.RECONCILED
    assert consumed.verification_state["receipt_consumed"] is True
    resumed = supervisor.store.get_task(task.task_id)
    assert resumed.resume_checkpoint_id == "checkpoint-after-deploy"
    assert resumed.resume_operation == "VERIFY_DEPLOYMENT"


def test_p09_test_g_genuine_external_ambiguity_creates_human_inbox_intervention(runtime):
    """P0.9 Test G: Started consequential external action with no receipt creates durable intervention and human wait."""
    supervisor, clock, tmp_path = runtime
    task = create(
        supervisor,
        tmp_path,
        side_effect_classification=SideEffectClassification.NON_IDEMPOTENT,
    )
    attempt_id, token = running(supervisor, task)
    action = ActionRecord(
        execution_id=task.task_id,
        attempt_id=attempt_id,
        attempt_generation=1,
        tool_name="send_payment",
        action_fingerprint="fp-pay",
        classification=SideEffectClassification.NON_IDEMPOTENT,
        request_state=ActionRequestState.STARTED,
    )
    supervisor.store.save_action(action)
    clock.advance(11)
    summary = supervisor.recover()
    assert task.task_id in summary.intervention_required
    blocked = supervisor.store.get_task(task.task_id)
    assert blocked.state == ExecutionState.RECOVERY_REVIEW_REQUIRED
    assert blocked.waiting_kind == "human_review"
    assert blocked.waiting_reason == "ambiguous_lost_lease"
    assert blocked.wake_up_source == "human_inbox"
    assert blocked.wake_up_reference != ""


def test_p09_test_h_human_decision_resumes_lineage(runtime):
    """P0.9 Test H: Human decision resolves recovery intervention and resumes original task lineage."""
    supervisor, clock, tmp_path = runtime
    task = create(
        supervisor,
        tmp_path,
        side_effect_classification=SideEffectClassification.NON_IDEMPOTENT,
    )
    attempt_id, token = running(supervisor, task)
    action = ActionRecord(
        execution_id=task.task_id,
        attempt_id=attempt_id,
        attempt_generation=1,
        tool_name="send_payment",
        action_fingerprint="fp-pay",
        classification=SideEffectClassification.NON_IDEMPOTENT,
        request_state=ActionRequestState.STARTED,
    )
    supervisor.store.save_action(action)
    clock.advance(11)
    supervisor.recover()

    interventions = supervisor.store.recovery_interventions_for_task(task.task_id)
    assert len(interventions) == 1
    intervention_id = interventions[0].intervention_id

    # Resolve via MARK_ACTION_ALREADY_COMPLETED
    resolved_task = supervisor.resolve_recovery_intervention(
        intervention_id,
        action=HumanRecoveryDecisionAction.MARK_ACTION_ALREADY_COMPLETED,
        actor_id="admin",
        comment="payment confirmed in banking portal",
    )
    assert resolved_task.task_id == task.task_id
    assert resolved_task.state == ExecutionState.QUEUED
    updated_action = supervisor.store.get_action(action.action_id)
    assert updated_action.request_state == ActionRequestState.SUCCEEDED
    assert updated_action.external_receipt == "payment confirmed in banking portal"


def test_p09_test_i_heartbeat_prevents_false_lease_expiry(runtime):
    """P0.9 Test I: Background heartbeat renewal keeps attempt active without modifying deadline_at."""
    supervisor, clock, tmp_path = runtime
    task = create(
        supervisor,
        tmp_path,
        side_effect_classification=SideEffectClassification.IDEMPOTENT,
    )
    task, token = supervisor.acquire_lease(task.task_id, owner="worker-live")
    task = supervisor.start(task.task_id, attempt_id=task.attempt_id, lease_token=token)
    initial_deadline = task.deadline_at
    initial_expiry = task.lease_expires_at

    # Run renewal context for several intervals
    with supervisor.lease_renewal(task.task_id, attempt_id=task.attempt_id, lease_token=token):
        clock.advance(supervisor.config.heartbeat_seconds)
        time.sleep(0.05)
        current = supervisor.store.get_task(task.task_id)
        assert current.state == ExecutionState.RUNNING

    final_task = supervisor.store.get_task(task.task_id)
    assert final_task.deadline_at == initial_deadline  # deadline never extended
    assert final_task.state == ExecutionState.RUNNING


def test_p09_heartbeat_long_operation_renews_same_lease_without_deadline_extension(runtime):
    supervisor, clock, tmp_path = runtime
    task, token = supervisor.acquire_lease(create(supervisor, tmp_path).task_id, owner="worker-long")
    task = supervisor.start(task.task_id, attempt_id=task.attempt_id, lease_token=token)
    initial_deadline = task.deadline_at
    initial_owner = task.lease_owner
    initial_token = task.lease_token
    initial_expiry = task.lease_expires_at

    with supervisor.lease_renewal(task.task_id, attempt_id=task.attempt_id, lease_token=token):
        for _ in range(3):
            clock.advance(supervisor.config.heartbeat_seconds)
            time.sleep(0.05)
    renewed = supervisor.store.get_task(task.task_id)
    assert renewed.lease_expires_at > initial_expiry
    assert renewed.lease_owner == initial_owner
    assert renewed.lease_token == initial_token
    assert renewed.deadline_at == initial_deadline
    completed = supervisor.submit_result(
        task.task_id,
        attempt_id=task.attempt_id,
        lease_token=token,
        payload={"status": "completed"},
    )
    assert completed.state == ExecutionState.COMPLETED


def test_p09_test_j_lease_renewal_ownership_failure(runtime):
    """P0.9 Test J: Stale lease ownership during renewal surfaces failure before result publication."""
    supervisor, clock, tmp_path = runtime
    task = create(
        supervisor,
        tmp_path,
        side_effect_classification=SideEffectClassification.IDEMPOTENT,
    )
    task, token = supervisor.acquire_lease(task.task_id, owner="worker-1")
    task = supervisor.start(task.task_id, attempt_id=task.attempt_id, lease_token=token)

    # Invalidate lease token in store to simulate stolen lease
    supervisor.store.update_task(task.task_id, lambda t: setattr(t, "lease_token", "rival-token"))

    with pytest.raises((StaleLeaseError, LeaseConflictError)):
        with supervisor.lease_renewal(task.task_id, attempt_id=task.attempt_id, lease_token=token):
            clock.advance(supervisor.config.heartbeat_seconds)
            time.sleep(0.05)


def test_p09_test_b_local_file_write_reconciles_and_recovers(runtime):
    """P0.9 Test B: Local file write action reconciles against workspace and auto-recovers without human intervention."""
    supervisor, clock, tmp_path = runtime
    task = create(
        supervisor,
        tmp_path,
        side_effect_classification=SideEffectClassification.NON_IDEMPOTENT,
    )
    attempt_id, _token = running(supervisor, task)

    target_file = tmp_path / "hello.py"
    target_file.write_text("print('hello')\n", encoding="utf-8")
    digest = hashlib.sha256(target_file.read_bytes()).hexdigest()

    action = ActionRecord(
        execution_id=task.task_id,
        attempt_id=attempt_id,
        attempt_generation=1,
        tool_name="write_file",
        action_fingerprint="fp-write",
        classification=SideEffectClassification.NON_IDEMPOTENT,
        effect_scope=ActionEffectScope.LOCAL_REPOSITORY,
        request_state=ActionRequestState.STARTED,
        verification_state={"artifact_hashes": {"hello.py": digest}},
    )
    supervisor.store.save_action(action)
    clock.advance(11)

    summary = supervisor.recover()
    assert task.task_id in summary.retry_scheduled
    assert task.task_id not in summary.intervention_required
    assert supervisor.store.recovery_interventions_for_task(task.task_id) == []

    updated_action = supervisor.store.get_action(action.action_id)
    assert updated_action.request_state == ActionRequestState.SUCCEEDED
    assert updated_action.external_receipt == "reconciled_from_local_workspace"


def test_p09_local_patch_receipt_requires_exact_attempt_identity(runtime):
    """A generic patch-success flag from another attempt cannot prove completion."""
    supervisor, clock, tmp_path = runtime
    task = create(supervisor, tmp_path, side_effect_classification=SideEffectClassification.NON_IDEMPOTENT)
    attempt_id, _token = running(supervisor, task)
    action = ActionRecord(
        execution_id=task.task_id,
        attempt_id=attempt_id,
        attempt_generation=1,
        tool_name="apply_patch",
        action_fingerprint="patch-current",
        classification=SideEffectClassification.NON_IDEMPOTENT,
        effect_scope=ActionEffectScope.LOCAL_REPOSITORY,
        request_state=ActionRequestState.STARTED,
        verification_state={
            "patch_result": {
                "action_id": "action-foreign",
                "attempt_id": "attempt-foreign",
                "action_fingerprint": "patch-foreign",
                "success": True,
            }
        },
    )
    supervisor.store.save_action(action)
    clock.advance(11)

    summary = supervisor.recover()
    assert task.task_id in summary.intervention_required
    assert supervisor.store.get_action(action.action_id).request_state == ActionRequestState.OUTCOME_UNKNOWN


def test_p09_test_c_local_file_write_without_evidence_requires_reconciliation(runtime):
    """A started local mutation without proof is never reset for automatic replay."""
    supervisor, clock, tmp_path = runtime
    task = create(
        supervisor,
        tmp_path,
        side_effect_classification=SideEffectClassification.NON_IDEMPOTENT,
    )
    attempt_id, _token = running(supervisor, task)
    (tmp_path / "missing.py").write_text("pre-existing\n", encoding="utf-8")

    action = ActionRecord(
        execution_id=task.task_id,
        attempt_id=attempt_id,
        attempt_generation=1,
        tool_name="apply_patch",
        action_fingerprint="fp-patch",
        classification=SideEffectClassification.NON_IDEMPOTENT,
        effect_scope=ActionEffectScope.LOCAL_REPOSITORY,
        request_state=ActionRequestState.STARTED,
        verification_state={"files": ["missing.py"]},
    )
    supervisor.store.save_action(action)
    clock.advance(11)

    summary = supervisor.recover()
    assert task.task_id in summary.intervention_required
    assert supervisor.store.recovery_interventions_for_task(task.task_id) == []

    updated_action = supervisor.store.get_action(action.action_id)
    assert updated_action.request_state == ActionRequestState.OUTCOME_UNKNOWN
    assert updated_action.verification_state["reconciliation_required"] is True


def test_p09_unknown_action_scope_fails_closed(runtime):
    supervisor, clock, tmp_path = runtime
    task = create(supervisor, tmp_path, side_effect_classification=SideEffectClassification.UNKNOWN)
    attempt_id, _token = running(supervisor, task)
    action = ActionRecord(
        execution_id=task.task_id,
        attempt_id=attempt_id,
        attempt_generation=1,
        tool_name="unregistered_action",
        action_fingerprint="fp-unknown",
        classification=SideEffectClassification.UNKNOWN,
    )
    action.request_state = ActionRequestState.STARTED
    assert action.effect_scope is ActionEffectScope.UNKNOWN
    supervisor.store.save_action(action)
    clock.advance(11)
    summary = supervisor.recover()
    assert task.task_id in summary.intervention_required
    assert supervisor.store.get_action(action.action_id).effect_scope == ActionEffectScope.UNKNOWN


def test_p09_test_d_retry_budget_exhaustion_does_not_create_ambiguous_lost_lease(runtime):
    """P0.9 Test D: Retry budget exhaustion fails task without creating AMBIGUOUS_LOST_LEASE."""
    supervisor, clock, tmp_path = runtime
    task = create(
        supervisor,
        tmp_path,
        side_effect_classification=SideEffectClassification.IDEMPOTENT,
    )
    supervisor.store.update_task(
        task.task_id,
        lambda t: setattr(t, "retry_usage", {"lease_loss": t.retry_budget.lease_loss}),
    )
    attempt_id, _token = running(supervisor, task)
    clock.advance(11)

    summary = supervisor.recover()
    assert task.task_id in summary.intervention_required
    assert supervisor.store.recovery_interventions_for_task(task.task_id) == []
    final_task = supervisor.store.get_task(task.task_id)
    assert final_task.state in {ExecutionState.BUDGET_EXHAUSTED, ExecutionState.FAILED}


def test_p09_test_e_deadline_expiry_fails_closed_without_ambiguous_lost_lease(runtime):
    """P0.9 Test E: Wall-clock deadline expiry marks task FAILED without AMBIGUOUS_LOST_LEASE."""
    supervisor, clock, tmp_path = runtime
    task = create(
        supervisor,
        tmp_path,
        side_effect_classification=SideEffectClassification.IDEMPOTENT,
    )
    supervisor.store.update_task(
        task.task_id,
        lambda t: setattr(t, "deadline_at", clock() + timedelta(seconds=5)),
    )
    attempt_id, _token = running(supervisor, task)
    clock.advance(11)

    summary = supervisor.recover()
    assert task.task_id in summary.intervention_required
    assert supervisor.store.recovery_interventions_for_task(task.task_id) == []
    final_task = supervisor.store.get_task(task.task_id)
    assert final_task.state == ExecutionState.FAILED


def test_p09_test_k_human_inbox_integration_with_real_item_and_response_wiring(runtime):
    """P0.9 Test K: Real Human Inbox service receives review item and responds to unblock execution lineage."""
    supervisor, clock, tmp_path = runtime
    from mana_agent.human_inbox import (
        HumanInboxService,
        LocalInboxRepository,
        StaticIdentityDirectory,
        ReviewerIdentity,
        ResponseTokenSigner,
    )
    from mana_agent.human_inbox.models import ResponseSubmission, ResponseOperation

    inbox_repo = LocalInboxRepository(tmp_path / "inbox")
    identities = StaticIdentityDirectory([
        ReviewerIdentity(identity_id="operator", tenant_ids={"local"}),
    ])
    token_signer = ResponseTokenSigner(tmp_path / "inbox" / "token.key")
    inbox_service = HumanInboxService(
        repository=inbox_repo,
        identities=identities,
        token_signer=token_signer,
        branch_controller=supervisor,
        clock=clock,
    )

    class CustomReviewPublisher:
        def create_recovery_review(self, *, intervention, task, action=None):
            from mana_agent.human_inbox.models import (
                InboxRequest,
                InboxRequestType,
                ReviewerAssignment,
                ReviewerType,
                RiskLevel,
            )
            item = inbox_service.create(
                InboxRequest(
                    request_type=InboxRequestType.APPROVAL,
                    task_id=task.task_id,
                    branch_id=task.task_id,
                    checkpoint_id=task.checkpoint_id,
                    execution_attempt_id=task.attempt_id,
                    policy_decision_id=f"policy:{task.task_id}",
                    action_intent_id=f"recovery:{intervention.intervention_id}",
                    action_digest=intervention.intervention_id,
                    requested_by_agent_id="execution_supervisor",
                    reviewer=ReviewerAssignment(
                        reviewer_type=ReviewerType.PERSON,
                        reviewer_id="operator",
                    ),
                    title=f"Review lost lease for task {task.task_id}",
                    summary="Consequential action lost lease",
                    risk_level=RiskLevel.CRITICAL,
                    allowed_responses=[ResponseOperation.APPROVE, ResponseOperation.DENY],
                    minimal_context={"intervention_id": intervention.intervention_id},
                    expires_at=clock() + timedelta(days=1),
                )
            )
            return item.inbox_item_id

    supervisor.recovery_review_publisher = CustomReviewPublisher()

    task = create(
        supervisor,
        tmp_path,
        side_effect_classification=SideEffectClassification.NON_IDEMPOTENT,
    )
    attempt_id, _token = running(supervisor, task)
    action = ActionRecord(
        execution_id=task.task_id,
        attempt_id=attempt_id,
        attempt_generation=1,
        tool_name="cloud_deploy",
        action_fingerprint="fp-deploy",
        classification=SideEffectClassification.NON_IDEMPOTENT,
        effect_scope=ActionEffectScope.EXTERNAL_CONSEQUENTIAL,
        request_state=ActionRequestState.STARTED,
    )
    supervisor.store.save_action(action)
    clock.advance(11)

    summary = supervisor.recover()
    assert task.task_id in summary.intervention_required
    interventions = supervisor.store.recovery_interventions_for_task(task.task_id)
    assert len(interventions) == 1
    intervention = interventions[0]

    items = inbox_service.list(assigned_to="operator")
    assert len(items) == 1
    inbox_item = items[0]
    assert inbox_item.task_id == task.task_id
    assert intervention.inbox_item_id == inbox_item.inbox_item_id

    inbox_service.respond(
        ResponseSubmission(
            inbox_item_id=inbox_item.inbox_item_id,
            reviewer_identity_id="operator",
            operation=ResponseOperation.APPROVE,
            comment="deployment verified manually in cloud dashboard",
        )
    )

    resumed_task = supervisor.store.get_task(task.task_id)
    assert resumed_task.state == ExecutionState.QUEUED
    assert resumed_task.waiting_kind == ""
    assert resumed_task.waiting_reason == ""
    updated_action = supervisor.store.get_action(action.action_id)
    assert updated_action.request_state == ActionRequestState.SUCCEEDED


def test_p09_test_l_recovery_idempotency(runtime):
    """P0.9 Test L: Repeated recover invocations are idempotent and safe."""
    supervisor, clock, tmp_path = runtime
    task = create(
        supervisor,
        tmp_path,
        side_effect_classification=SideEffectClassification.NON_IDEMPOTENT,
    )
    attempt_id, _token = running(supervisor, task)
    action = ActionRecord(
        execution_id=task.task_id,
        attempt_id=attempt_id,
        attempt_generation=1,
        tool_name="cloud_deploy",
        action_fingerprint="fp-deploy",
        classification=SideEffectClassification.NON_IDEMPOTENT,
        effect_scope=ActionEffectScope.EXTERNAL_CONSEQUENTIAL,
        request_state=ActionRequestState.STARTED,
    )
    supervisor.store.save_action(action)
    clock.advance(11)

    first_summary = supervisor.recover()
    second_summary = supervisor.recover()
    third_summary = supervisor.recover()

    assert first_summary.intervention_required == second_summary.intervention_required == third_summary.intervention_required
    interventions = supervisor.store.recovery_interventions_for_task(task.task_id)
    assert len(interventions) == 1


def test_checkpoint_and_durable_result_escrow_survive_restart(runtime):
    supervisor, _clock, tmp_path = runtime
    parent = create(supervisor, tmp_path)
    child = create(supervisor, tmp_path, parent_task_id=parent.task_id)
    attempt_id, token = running(supervisor, child)
    checkpoint = supervisor.checkpoint(
        child.task_id,
        attempt_id=attempt_id,
        lease_token=token,
        resume_payload={"cursor": 4},
        completed_steps=["inspect"],
    )
    supervisor.set_completion_contract(
        child.task_id,
        attempt_id=attempt_id,
        lease_token=token,
        contracts=[CompletionContract(
            contract_type=CompletionContractType.STRUCTURED_RESULT_VALID,
            metadata={"required_keys": ["answer"]},
        )],
    )
    completed = supervisor.submit_result(
        child.task_id,
        attempt_id=attempt_id,
        lease_token=token,
        payload={"answer": 42},
    )
    from mana_agent.execution_supervisor.recovery_runtime import invalidate_initialization_recovery
    invalidate_initialization_recovery(supervisor.config.root)
    restarted = ExecutionSupervisor(supervisor.config, clock=supervisor.clock)
    escrow = restarted.store.unacknowledged_results(parent.task_id)
    assert restarted.store.get_checkpoint(checkpoint.checkpoint_id).resume_payload == {"cursor": 4}
    assert completed.state == ExecutionState.COMPLETED
    assert len(escrow) == 1
    restarted.acknowledge_result(escrow[0].result_id, parent_task_id=parent.task_id)
    assert restarted.store.unacknowledged_results(parent.task_id) == []


def test_recovery_relinks_checkpoint_written_before_task_update(runtime):
    supervisor, clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    attempt_id, _token = running(supervisor, task)
    interrupted = CheckpointRecord(
        task_id=task.task_id,
        attempt_id=attempt_id,
        state_version=supervisor.store.get_task(task.task_id).state_version,
        resume_payload={"cursor": 9},
    )
    supervisor.store.save_checkpoint(interrupted)
    clock.advance(11)
    supervisor.recover()
    recovered = supervisor.store.get_task(task.task_id)
    assert recovered.checkpoint_id == interrupted.checkpoint_id
    assert recovered.state == ExecutionState.RETRY_SCHEDULED


def test_recovery_relinks_result_written_before_task_update(runtime):
    supervisor, _clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    attempt_id, _token = running(supervisor, task)
    supervisor.set_completion_contract(
        task.task_id,
        attempt_id=attempt_id,
        lease_token=_token,
        contracts=[CompletionContract(
            contract_type=CompletionContractType.STRUCTURED_RESULT_VALID,
            metadata={"required_keys": ["answer"]},
        )],
    )
    active = supervisor.store.get_task(task.task_id)
    interrupted = EscrowResult(
        task_id=task.task_id,
        attempt_id=attempt_id,
        lease_token_hash=active.lease_token,
        payload={"answer": 42},
    )
    supervisor.store.save_result(interrupted)
    summary = supervisor.recover()
    recovered = supervisor.store.get_task(task.task_id)
    assert recovered.result_id == interrupted.result_id
    assert recovered.state == ExecutionState.COMPLETED
    assert task.task_id in summary.recovered


def test_corrupt_checkpoint_refuses_resume(runtime):
    supervisor, _clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    attempt_id, token = running(supervisor, task)
    checkpoint = supervisor.checkpoint(
        task.task_id, attempt_id=attempt_id, lease_token=token, resume_payload={"step": 1}
    )
    supervisor.store.root.joinpath("checkpoints", f"{checkpoint.checkpoint_id}.json").write_text("{bad", encoding="utf-8")
    with pytest.raises(RetrySafetyError, match="missing or corrupt"):
        supervisor.retry(task.task_id, decision(
            task.task_id,
            action=RecoveryAction.RESUME_CHECKPOINT,
            resume_checkpoint_id=checkpoint.checkpoint_id,
        ))


def test_corrupt_checkpoint_recovery_fails_closed(runtime):
    supervisor, clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    attempt_id, token = running(supervisor, task)
    checkpoint = supervisor.checkpoint(
        task.task_id,
        attempt_id=attempt_id,
        lease_token=token,
        resume_payload={"step": 1},
    )
    supervisor.store.root.joinpath(
        "checkpoints", f"{checkpoint.checkpoint_id}.json"
    ).write_text("{bad", encoding="utf-8")
    clock.advance(11)
    summary = supervisor.recover()
    recovered = supervisor.store.get_task(task.task_id)
    assert recovered.state == ExecutionState.FAILED
    assert task.task_id in summary.intervention_required
    assert "no fallback action" in recovered.failure_reason


def test_retry_budget_backoff_and_idempotency_safety(runtime):
    supervisor, _clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    attempt_id, token = running(supervisor, task)
    supervisor.transition(task.task_id, ExecutionState.FAILED, reason="tool failed")
    first = supervisor.retry_policy.backoff_seconds(task, RetryCategory.TOOL)
    supervisor.retry(task.task_id, decision(task.task_id))
    updated = supervisor.store.get_task(task.task_id)
    second = supervisor.retry_policy.backoff_seconds(updated, RetryCategory.TOOL)
    assert second > first

    unsafe = create(
        supervisor,
        tmp_path,
        side_effect_classification=SideEffectClassification.IDEMPOTENT,
    )
    running(supervisor, unsafe)
    supervisor.transition(unsafe.task_id, ExecutionState.FAILED, reason="ambiguous")
    with pytest.raises(RetrySafetyError, match="idempotency key"):
        supervisor.retry(unsafe.task_id, decision(unsafe.task_id))


def test_realtime_deadline_policy_preserves_the_explicit_parent_boundary(runtime):
    supervisor, clock, root = runtime
    ordinary = create(supervisor, root)
    realtime = create(supervisor, root, workflow_coordinator=True, assigned_agent="lane:coding",
                      apply_default_deadline=False)
    assert ordinary.deadline_at is not None
    assert realtime.deadline_at is None
    explicit_deadline = clock() + timedelta(seconds=60)
    coordinator = create(supervisor, root, workflow_coordinator=True, assigned_agent="lane:coding",
                         deadline_at=explicit_deadline, apply_default_deadline=False)
    child = create(supervisor, root, parent_task_id=coordinator.task_id, assigned_agent="lane:coding",
                   apply_default_deadline=False)
    assert coordinator.deadline_at == child.deadline_at == explicit_deadline
    assert child.deadline_is_explicit
    preserved = supervisor.clear_realtime_coding_default_deadline(child.task_id,
                                                                 workflow_task_id=coordinator.task_id)
    assert preserved.deadline_at == explicit_deadline


def test_retry_refuses_wall_clock_deadline_dead_task(runtime):
    supervisor, clock, tmp_path = runtime
    task = create(
        supervisor,
        tmp_path,
        deadline_at=clock() + timedelta(seconds=5),
    )
    running(supervisor, task)
    supervisor.transition(
        task.task_id,
        ExecutionState.FAILED,
        reason="task wall-clock deadline exceeded",
    )
    clock.advance(10)

    with pytest.raises(RetrySafetyError, match="create a new task instead of retrying"):
        supervisor.retry(task.task_id, decision(task.task_id))


def test_create_child_refuses_deadline_dead_parent(runtime):
    supervisor, clock, tmp_path = runtime
    parent = create(
        supervisor,
        tmp_path,
        deadline_at=clock() + timedelta(seconds=5),
    )
    clock.advance(10)

    with pytest.raises(BudgetExceededError, match="create a new root task"):
        create(supervisor, tmp_path, parent_task_id=parent.task_id)


def test_task_creation_records_provenance_and_ambiguous_actions_block_retry(runtime):
    supervisor, _clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    assert task.schema_version == 8
    assert task.completion_contract
    assert task.field_provenance["actual_cost"] == "pending_runtime_accounting"

    attempt_id, token = running(supervisor, task)
    action = supervisor.prepare_action(
        task.task_id,
        attempt_id=attempt_id,
        lease_token=token,
        tool_name="server_command",
        action_fingerprint="action-fingerprint",
        classification=SideEffectClassification.UNKNOWN,
    )
    supervisor.update_action(action.action_id, request_state=ActionRequestState.OUTCOME_UNKNOWN)
    supervisor.transition(task.task_id, ExecutionState.FAILED, reason="connection interrupted")

    with pytest.raises(RetrySafetyError, match="outcome is ambiguous"):
        supervisor.retry(task.task_id, decision(task.task_id))


def test_legacy_task_records_upgrade_to_metadata_provenance_schema() -> None:
    legacy = TaskRecord.model_validate(
        {
            "schema_version": 6,
            "task_id": "task_legacy",
            "routing_decision_id": "decision_legacy",
        }
    )

    assert legacy.schema_version == 8
    assert legacy.field_provenance["actual_cost"] == "pending_runtime_accounting"


def test_replan_limit_and_child_limits(runtime):
    supervisor, _clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    for index in range(supervisor.config.max_replans):
        if index == 0:
            running(supervisor, task)
        supervisor.transition(task.task_id, ExecutionState.FAILED, reason="plan failed")
        replanning = supervisor.retry(task.task_id, decision(
            task.task_id,
            action=RecoveryAction.REPLAN,
            retry_category=RetryCategory.REPLAN,
        ))
        assert replanning.state == ExecutionState.REPLANNING
        supervisor.release_retry(task.task_id)
        leased, token = supervisor.acquire_lease(task.task_id, owner=f"worker-{index}")
        supervisor.start(task.task_id, attempt_id=leased.attempt_id, lease_token=token)
    supervisor.transition(task.task_id, ExecutionState.FAILED, reason="plan failed again")
    with pytest.raises(RetrySafetyError, match="budget is exhausted"):
        supervisor.retry(task.task_id, decision(
            task.task_id,
            action=RecoveryAction.REPLAN,
            retry_category=RetryCategory.REPLAN,
        ))

    constrained = ExecutionSupervisor(
        supervisor.config.model_copy(update={"max_children_per_task": 1}),
        clock=supervisor.clock,
    )
    parent = create(constrained, tmp_path)
    create(constrained, tmp_path, parent_task_id=parent.task_id)
    with pytest.raises(ValueError, match="maximum supervised children"):
        create(constrained, tmp_path, parent_task_id=parent.task_id)


def test_non_idempotent_manual_retry_is_refused(runtime):
    supervisor, _clock, tmp_path = runtime
    task = create(
        supervisor,
        tmp_path,
        side_effect_classification=SideEffectClassification.NON_IDEMPOTENT,
    )
    running(supervisor, task)
    supervisor.transition(task.task_id, ExecutionState.FAILED, reason="ambiguous external failure")
    with pytest.raises(RetrySafetyError, match="may already have produced"):
        supervisor.retry(task.task_id, decision(task.task_id))


def test_unknown_task_may_resume_exact_checkpoint_without_irreversible_side_effect(runtime):
    supervisor, _clock, tmp_path = runtime
    task = create(
        supervisor,
        tmp_path,
        side_effect_classification=SideEffectClassification.UNKNOWN,
    )
    attempt_id, token = running(supervisor, task)
    checkpoint = supervisor.checkpoint(
        task.task_id,
        attempt_id=attempt_id,
        lease_token=token,
        resume_payload={"cursor": 2},
    )
    supervisor.transition(task.task_id, ExecutionState.FAILED, reason="worker stopped")

    scheduled = supervisor.retry(
        task.task_id,
        decision(
            task.task_id,
            action=RecoveryAction.RESUME_CHECKPOINT,
            resume_checkpoint_id=checkpoint.checkpoint_id,
        ),
    )

    assert scheduled.state == ExecutionState.RETRY_SCHEDULED
    assert scheduled.checkpoint_id == checkpoint.checkpoint_id


def test_unknown_task_may_retry_when_model_authorizes_same_stable_work(runtime):
    supervisor, _clock, tmp_path = runtime
    task = create(
        supervisor,
        tmp_path,
        side_effect_classification=SideEffectClassification.UNKNOWN,
    )
    running(supervisor, task)
    supervisor.transition(task.task_id, ExecutionState.FAILED, reason="worker stopped")

    scheduled = supervisor.retry(
        task.task_id,
        decision(
            task.task_id,
            same_task_retry_authorized=True,
        ),
    )

    assert scheduled.state == ExecutionState.RETRY_SCHEDULED


def test_unknown_task_retry_without_model_authorization_still_fails_closed(runtime):
    supervisor, _clock, tmp_path = runtime
    task = create(
        supervisor,
        tmp_path,
        side_effect_classification=SideEffectClassification.UNKNOWN,
    )
    running(supervisor, task)
    supervisor.transition(task.task_id, ExecutionState.FAILED, reason="worker stopped")

    with pytest.raises(RetrySafetyError, match="no retry was scheduled"):
        supervisor.retry(task.task_id, decision(task.task_id))


def test_legacy_unknown_retry_setting_does_not_bypass_model_authorization(runtime):
    supervisor, _clock, tmp_path = runtime
    supervisor.config.allow_unknown_side_effect_retry = True
    task = create(
        supervisor,
        tmp_path,
        side_effect_classification=SideEffectClassification.UNKNOWN,
    )
    running(supervisor, task)
    supervisor.transition(task.task_id, ExecutionState.FAILED, reason="worker stopped")

    with pytest.raises(RetrySafetyError, match="no retry was scheduled"):
        supervisor.retry(task.task_id, decision(task.task_id))


def test_operator_retry_decision_is_attached_from_task_id(runtime):
    supervisor, _clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    running(supervisor, task)
    failed = supervisor.transition(task.task_id, ExecutionState.FAILED, reason="model failed")

    selected = _operator_retry_decision(
        supervisor,
        task.task_id,
        category=RetryCategory.MODEL,
    )

    assert selected.task_id == task.task_id
    assert selected.decision_id == f"operator-cli:{task.task_id}:{failed.state_version}:retry"
    assert selected.action == RecoveryAction.RETRY
    assert selected.retry_category == RetryCategory.MODEL
    assert selected.safe_to_continue is True
    assert supervisor.retry(task.task_id, selected).state == ExecutionState.RETRY_SCHEDULED


def test_retry_cli_does_not_require_decision_json(runtime, monkeypatch):
    supervisor, _clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    running(supervisor, task)
    supervisor.transition(task.task_id, ExecutionState.FAILED, reason="model failed")
    monkeypatch.setattr(
        "mana_agent.execution_supervisor.cli._supervisor",
        lambda: supervisor,
    )

    result = CliRunner().invoke(tasks_app, ["retry", task.task_id])

    assert result.exit_code == 0
    assert json.loads(result.stdout)["state"] == ExecutionState.RETRY_SCHEDULED.value


def test_routing_decision_registry_has_actionable_retry_error(tmp_path):
    registry = tmp_path / "decisions.json"
    registry.write_text(
        json.dumps(
            {
                "decision_000001": {
                    "decision_id": "decision_000001",
                    "task_id": "task_000001",
                    "selected_route": "simple",
                }
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="routing-decision registry"):
        _decision(str(registry))


def test_cancellation_propagates_and_preserves_irreversible_child(runtime):
    supervisor, _clock, tmp_path = runtime
    parent = create(supervisor, tmp_path)
    child = create(supervisor, tmp_path, parent_task_id=parent.task_id)
    attempt_id, token = running(supervisor, child)
    supervisor.mark_irreversible_side_effect(child.task_id, attempt_id=attempt_id, lease_token=token)
    changed = supervisor.cancel(parent.task_id, reason="operator requested")
    assert parent.task_id in changed
    assert child.task_id not in changed
    assert supervisor.store.get_task(child.task_id).cancellation_status.value == "blocked_by_side_effect"
    assert supervisor.store.get_task(parent.task_id).cancellation_status.value == "partially_completed"


def test_parent_wait_timeout_and_minimum_success(runtime):
    supervisor, clock, tmp_path = runtime
    parent = create(
        supervisor,
        tmp_path,
        wait_policy=WaitPolicy.MINIMUM_SUCCESS_COUNT,
        minimum_success_count=1,
        deadline_at=clock() + timedelta(seconds=5),
    )
    create(supervisor, tmp_path, parent_task_id=parent.task_id)
    assert not supervisor.parent_progress(parent.task_id).satisfied
    clock.advance(6)
    assert supervisor.parent_progress(parent.task_id).timed_out


def test_token_and_cost_overrun_requires_a_fresh_model_finalization_decision(runtime):
    supervisor, _clock, tmp_path = runtime
    task = create(
        supervisor,
        tmp_path,
        token_budget=1,
        estimated_cost=0.05,
        monetary_budget=0.1,
    )
    attempt_id, token = running(supervisor, task)
    pending = supervisor.submit_result(
        task.task_id,
        attempt_id=attempt_id,
        lease_token=token,
        payload={"ok": True},
        token_usage=2,
    )
    assert pending.state == ExecutionState.PENDING_BUDGET_DECISION
    assert pending.result_id
    assert pending.budget_overrun["status"] == "pending_model_decision"

    finalized = supervisor.finalize_budget_overrun(BudgetOverrunFinalizationDecision(
        decision_id="decision_budget_review",
        task_id=task.task_id,
        attempt_id=attempt_id,
        result_id=pending.result_id,
        result_evidence_hash=pending.budget_overrun["evidence_hash"],
        action=BudgetOverrunAction.REQUIRE_REVIEW,
        reason="model requires operator review",
        safe_to_continue=True,
    ))
    assert finalized.state == ExecutionState.PENDING_BUDGET_DECISION
    assert finalized.budget_overrun["status"] == "requires_human_review"


def test_budget_overrun_prompt_requires_safe_to_continue_for_require_review() -> None:
    from mana_agent.execution_supervisor.budget_decision import _PROMPT

    text = _PROMPT.casefold()
    assert "safe_to_continue must be true" in text
    assert "require_review is a valid finalization" in text


def test_budget_overrun_rejects_stale_model_decision_evidence(runtime):
    supervisor, _clock, tmp_path = runtime
    task = create(supervisor, tmp_path, token_budget=1)
    attempt_id, token = running(supervisor, task)
    pending = supervisor.submit_result(
        task.task_id, attempt_id=attempt_id, lease_token=token,
        payload={"ok": True}, token_usage=2,
    )

    with pytest.raises(BudgetExceededError, match="does not match durable result evidence"):
        supervisor.finalize_budget_overrun(BudgetOverrunFinalizationDecision(
            decision_id="decision_stale_budget_evidence",
            task_id=task.task_id,
            attempt_id=attempt_id,
            result_id=pending.result_id,
            result_evidence_hash="sha256:stale",
            action=BudgetOverrunAction.REQUIRE_REVIEW,
            reason="stale evidence",
            safe_to_continue=True,
        ))
    assert supervisor.store.get_task(task.task_id).state == ExecutionState.PENDING_BUDGET_DECISION


def test_duplicate_create_does_not_duplicate_event(runtime):
    supervisor, _clock, tmp_path = runtime
    task = create(supervisor, tmp_path, task_id="task_stable")
    create(supervisor, tmp_path, task_id="task_stable")
    created = [
        row for row in supervisor.store.events_for_task(task.task_id)
        if row["event_type"] == "task_created"
    ]
    assert len(created) == 1


def test_store_redacts_secrets_and_rotates_logs(tmp_path):
    store = LocalExecutionStore(tmp_path / "execution", max_log_bytes=4096)
    supervisor = ExecutionSupervisor(
        ExecutionSupervisorConfig(root=store.root, lease_seconds=10, heartbeat_seconds=2),
        store=store,
    )
    task = supervisor.create_task(
        task_id="task_logs",
        routing_decision_id="decision_logs",
        side_effect_classification=SideEffectClassification.READ_ONLY,
    )
    for index in range(80):
        supervisor._emit("log_event", task, api_key="secret-value", content="x" * 100)
    log_text = (store.root / "logs" / "execution.jsonl").read_text(encoding="utf-8")
    assert "secret-value" not in log_text
    assert (store.root / "logs" / "execution.jsonl.1").exists()


def test_file_completion_and_missing_or_changed_checksums(runtime):
    supervisor, _clock, tmp_path = runtime
    output = tmp_path / "output.txt"
    output.write_text("durable", encoding="utf-8")
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    task = create(supervisor, tmp_path)
    attempt_id, token = running(supervisor, task)
    supervisor.set_completion_contract(
        task.task_id,
        attempt_id=attempt_id,
        lease_token=token,
        contracts=[CompletionContract(
            contract_type=CompletionContractType.FILE_EXISTS,
            path="output.txt",
            expected_sha256=digest,
            minimum_size=1,
        )],
    )
    assert supervisor.submit_result(
        task.task_id, attempt_id=attempt_id, lease_token=token, payload={}
    ).state == ExecutionState.COMPLETED

    for path, checksum in (("missing.txt", ""), ("output.txt", "0" * 64)):
        pending = create(supervisor, tmp_path)
        attempt_id, token = running(supervisor, pending)
        supervisor.set_completion_contract(
            pending.task_id,
            attempt_id=attempt_id,
            lease_token=token,
            contracts=[CompletionContract(
                contract_type=CompletionContractType.FILE_EXISTS,
                path=path,
                expected_sha256=checksum,
            )],
        )
        result = supervisor.submit_result(
            pending.task_id, attempt_id=attempt_id, lease_token=token, payload={}
        )
        assert result.state == ExecutionState.COMPLETED_PENDING_VERIFICATION
        assert result.verification_status == VerificationStatus.FAILED


def test_completion_paths_with_platform_safe_spaces(tmp_path):
    workspace = tmp_path / "workspace with spaces"
    workspace.mkdir()
    output = workspace / "result file.txt"
    output.write_text("verified", encoding="utf-8")
    config = ExecutionSupervisorConfig(
        root=tmp_path / "execution state",
        lease_seconds=10,
        heartbeat_seconds=2,
    )
    supervisor = ExecutionSupervisor(config)
    task = supervisor.create_task(
        routing_decision_id="decision_paths",
        side_effect_classification=SideEffectClassification.READ_ONLY,
        workspace_path=workspace,
        completion_contract=[CompletionContract(
            contract_type=CompletionContractType.FILE_EXISTS,
            path="result file.txt",
            minimum_size=1,
        )],
    )
    attempt_id, token = running(supervisor, task)
    completed = supervisor.submit_result(
        task.task_id,
        attempt_id=attempt_id,
        lease_token=token,
        payload={},
    )
    assert completed.state == ExecutionState.COMPLETED


def test_atomic_writes_leave_no_partial_task_files(runtime):
    supervisor, _clock, tmp_path = runtime
    create(supervisor, tmp_path)
    assert not list((supervisor.store.root / "tasks").glob("*.tmp"))
    for path in (supervisor.store.root / "tasks").glob("*.json"):
        assert isinstance(json.loads(path.read_text(encoding="utf-8")), dict)


def test_atomic_store_retries_transient_replace_denial(runtime, monkeypatch):
    supervisor, _clock, tmp_path = runtime
    real_replace = os.replace
    replace_calls = 0

    def transiently_denied(source, destination):
        nonlocal replace_calls
        replace_calls += 1
        if replace_calls == 1:
            raise PermissionError(13, "Access is denied")
        real_replace(source, destination)

    monkeypatch.setattr(
        "mana_agent.execution_supervisor.store._atomic_replace",
        transiently_denied,
    )
    task = create(supervisor, tmp_path)

    assert supervisor.store.get_task(task.task_id).task_id == task.task_id
    assert replace_calls == 2


@pytest.mark.parametrize("reader", ["get_task", "list_tasks"])
@pytest.mark.parametrize("denied_reads", [1, 6], ids=["transient", "persistent"])
def test_task_store_retries_read_denial(runtime, monkeypatch, reader, denied_reads):
    supervisor, _clock, tmp_path = runtime
    store = supervisor.store
    task = create(supervisor, tmp_path)
    task_path = store.root / "tasks" / f"{task.task_id}.json"
    read_text = Path.read_text
    attempts = 0

    def denied_then_read(path, *args, **kwargs):
        nonlocal attempts
        if path == task_path:
            attempts += 1
            if attempts <= denied_reads:
                raise PermissionError(13, "Permission denied", str(path))
        return read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", denied_then_read)
    if reader == "get_task":
        def read():
            return [store.get_task(task.task_id)]
        error = TaskNotFoundError
    else:
        read = store.list_tasks
        error = ConcurrentUpdateError

    if denied_reads == 1:
        assert [item.task_id for item in read()] == [task.task_id]
        assert attempts == 2
    else:
        with pytest.raises(error, match="unreadable") as failure:
            read()
        assert isinstance(failure.value.__cause__, PermissionError)
        assert attempts == 6


def test_consequential_action_duplicate_and_stale_generation_are_fenced(runtime):
    supervisor, clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    attempt_id, token = running(supervisor, task)
    action = supervisor.prepare_action(
        task.task_id,
        attempt_id=attempt_id,
        lease_token=token,
        tool_name="email_send",
        action_fingerprint="recipient:subject:body-hash",
        classification=SideEffectClassification.NON_IDEMPOTENT,
    )
    supervisor.update_action(action.action_id, request_state=ActionRequestState.STARTED)
    with pytest.raises(RetrySafetyError, match="reconcile"):
        supervisor.prepare_action(
            task.task_id,
            attempt_id=attempt_id,
            lease_token=token,
            tool_name="email_send",
            action_fingerprint="recipient:subject:body-hash",
            classification=SideEffectClassification.NON_IDEMPOTENT,
        )

    with pytest.raises(RetrySafetyError, match="outcome is ambiguous"):
        supervisor.retry(task.task_id, decision(task.task_id))
    supervisor.update_action(action.action_id, request_state=ActionRequestState.FAILED)
    supervisor.retry(task.task_id, decision(task.task_id))
    clock.advance(120)
    supervisor.release_retry(task.task_id)
    next_attempt, _next_token = running(supervisor, supervisor.store.get_task(task.task_id))
    assert next_attempt != attempt_id
    with pytest.raises(StaleLeaseError, match="generation"):
        supervisor.update_action(
            action.action_id,
            request_state=ActionRequestState.SUCCEEDED,
            external_receipt="provider-receipt",
        )


def test_local_action_can_reexecute_after_completion(runtime):
    supervisor, clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    attempt_id, token = running(supervisor, task)
    action1 = supervisor.prepare_action(
        task.task_id,
        attempt_id=attempt_id,
        lease_token=token,
        tool_name="shell",
        action_fingerprint="pytest:tests/test_foo.py",
        classification=SideEffectClassification.IDEMPOTENT,
        idempotency_key="tool_call_1",
    )
    supervisor.update_action(action1.action_id, request_state=ActionRequestState.SUCCEEDED)

    # Re-executing the same local command in a subsequent tool call must succeed
    action2 = supervisor.prepare_action(
        task.task_id,
        attempt_id=attempt_id,
        lease_token=token,
        tool_name="shell",
        action_fingerprint="pytest:tests/test_foo.py",
        classification=SideEffectClassification.IDEMPOTENT,
        idempotency_key="tool_call_2",
    )
    assert action2.action_id != action1.action_id
    assert action2.request_state == ActionRequestState.PREPARED


@pytest.mark.parametrize("tool_name", ["run_command", "verify_coding_change"])
def test_run_command_action_can_reexecute_after_completion(runtime, tool_name):
    supervisor, clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    attempt_id, token = running(supervisor, task)
    action1 = supervisor.prepare_action(
        task.task_id,
        attempt_id=attempt_id,
        lease_token=token,
        tool_name=tool_name,
        action_fingerprint=f"{tool_name}:pytest tests/test_foo.py",
        classification=SideEffectClassification.IDEMPOTENT,
        idempotency_key="tool_call_cmd_1",
    )
    assert action1.effect_scope is ActionEffectScope.LOCAL_REPOSITORY
    supervisor.update_action(action1.action_id, request_state=ActionRequestState.SUCCEEDED)

    # A fresh tool call may run the same command after the first call succeeds.
    action2 = supervisor.prepare_action(
        task.task_id,
        attempt_id=attempt_id,
        lease_token=token,
        tool_name=tool_name,
        action_fingerprint=f"{tool_name}:pytest tests/test_foo.py",
        classification=SideEffectClassification.IDEMPOTENT,
        idempotency_key="tool_call_cmd_2",
    )
    assert action2.action_id != action1.action_id
    assert action2.request_state == ActionRequestState.PREPARED


@pytest.mark.parametrize("tool_name", ["run_command", "verify_coding_change"])
def test_existing_unknown_effect_scope_is_reconciled_on_reexecution(runtime, tool_name):
    supervisor, clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    attempt_id, token = running(supervisor, task)
    action1 = supervisor.prepare_action(
        task.task_id,
        attempt_id=attempt_id,
        lease_token=token,
        tool_name=tool_name,
        action_fingerprint=f"{tool_name}:pytest tests/test_foo.py",
        classification=SideEffectClassification.IDEMPOTENT,
        idempotency_key="tool_call_legacy_1",
    )
    # Simulate an older record persisted with UNKNOWN effect_scope
    supervisor.store.save_action(action1.model_copy(update={
        "effect_scope": ActionEffectScope.UNKNOWN, "request_state": ActionRequestState.SUCCEEDED,
    }))

    # Preparing the action again must reconcile the UNKNOWN effect_scope and allow re-execution
    action2 = supervisor.prepare_action(
        task.task_id,
        attempt_id=attempt_id,
        lease_token=token,
        tool_name=tool_name,
        action_fingerprint=f"{tool_name}:pytest tests/test_foo.py",
        classification=SideEffectClassification.IDEMPOTENT,
        idempotency_key="tool_call_legacy_2",
    )
    assert action2.action_id != action1.action_id
    assert action2.request_state == ActionRequestState.PREPARED
    # Loading the legacy record infers the same scope as for a new action.
    reloaded1 = supervisor.store.get_action(action1.action_id)
    assert reloaded1.effect_scope is ActionEffectScope.LOCAL_REPOSITORY


@pytest.mark.parametrize("state", [ActionRequestState.STARTED, ActionRequestState.OUTCOME_UNKNOWN])
def test_checkout_verification_repeat_fences_unsettled_action(runtime, state):
    supervisor, _, tmp_path = runtime
    task = create(supervisor, tmp_path)
    attempt_id, token = running(supervisor, task)
    action_args = {
        "attempt_id": attempt_id, "lease_token": token,
        "tool_name": "verify_coding_change", "action_fingerprint": "pytest:tests/test_foo.py",
        "classification": SideEffectClassification.IDEMPOTENT,
    }
    first = supervisor.prepare_action(task.task_id, idempotency_key="check-1", **action_args)
    supervisor.update_action(first.action_id, request_state=state)

    with pytest.raises(RetrySafetyError, match="reconcile"):
        supervisor.prepare_action(task.task_id, idempotency_key="check-2", **action_args)
    assert [action.action_id for action in supervisor.store.actions_for_task(task.task_id)] == [first.action_id]


def test_git_and_batch_tools_infer_local_repository_scope(runtime):
    supervisor, clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    attempt_id, token = running(supervisor, task)
    for tool_name in ("git_commit", "git_add", "batch_write_files", "run_script_once", "verify_project"):
        action = supervisor.prepare_action(
            task.task_id,
            attempt_id=attempt_id,
            lease_token=token,
            tool_name=tool_name,
            action_fingerprint=f"fp:{tool_name}",
            classification=SideEffectClassification.IDEMPOTENT,
            idempotency_key=f"call_{tool_name}",
        )
        assert action.effect_scope in {ActionEffectScope.LOCAL_REPOSITORY, ActionEffectScope.LOCAL_PROCESS}


def test_prepared_action_reattaches_with_matching_idempotency_key(runtime):
    supervisor, clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    attempt_id, token = running(supervisor, task)
    action = supervisor.prepare_action(
        task.task_id,
        attempt_id=attempt_id,
        lease_token=token,
        tool_name="shell",
        action_fingerprint="python:main.py",
        classification=SideEffectClassification.IDEMPOTENT,
        idempotency_key="tool_call_same",
    )
    supervisor.update_action(action.action_id, request_state=ActionRequestState.STARTED)

    # Resuming the in-flight action with the same idempotency key must re-attach cleanly
    reattached = supervisor.prepare_action(
        task.task_id,
        attempt_id=attempt_id,
        lease_token=token,
        tool_name="shell",
        action_fingerprint="python:main.py",
        classification=SideEffectClassification.IDEMPOTENT,
        idempotency_key="tool_call_same",
    )
    assert reattached.action_id == action.action_id
    assert reattached.request_state == ActionRequestState.STARTED


def test_completed_file_result_is_reverified_against_recorded_hash(runtime):
    supervisor, _clock, tmp_path = runtime
    output = tmp_path / "reverify.txt"
    output.write_text("first", encoding="utf-8")
    task = create(supervisor, tmp_path)
    attempt_id, token = running(supervisor, task)
    supervisor.set_completion_contract(
        task.task_id,
        attempt_id=attempt_id,
        lease_token=token,
        contracts=[CompletionContract(
            contract_type=CompletionContractType.FILE_EXISTS,
            path="reverify.txt",
            minimum_size=1,
        )],
    )
    assert supervisor.submit_result(
        task.task_id, attempt_id=attempt_id, lease_token=token, payload={}
    ).state == ExecutionState.COMPLETED
    output.write_text("changed", encoding="utf-8")

    with pytest.raises(CompletionVerificationError, match="no longer satisfies"):
        supervisor.reverify_completed(task.task_id)
    assert supervisor.store.get_task(task.task_id).verification_status == VerificationStatus.FAILED


def test_supervisor_store_persists_actions_and_results_with_sets(runtime):
    supervisor, _clock, tmp_path = runtime
    task = create(supervisor, tmp_path)
    attempt_id, token = running(supervisor, task)

    # Save action with sets in verification_state
    action = ActionRecord(
        execution_id=task.task_id,
        attempt_id=attempt_id,
        attempt_generation=1,
        tool_name="email_search",
        action_fingerprint="action_fp_1",
        classification=SideEffectClassification.READ_ONLY,
        verification_state={
            "labels": {"INBOX", "UNREAD"},
            "granted_permissions": {"email.read", "email.metadata"},
        },
    )
    supervisor.store.save_action(action)
    reloaded_action = supervisor.store.get_action(action.action_id)
    assert reloaded_action is not None
    assert sorted(reloaded_action.verification_state["labels"]) == ["INBOX", "UNREAD"]
    assert sorted(reloaded_action.verification_state["granted_permissions"]) == ["email.metadata", "email.read"]

    # Submit result with sets in payload and verification_evidence
    result_payload = {
        "messages": [
            {
                "id": "msg-1",
                "labels": {"INBOX", "IMPORTANT"},
                "tags": frozenset({"tag1", "tag2"}),
            }
        ]
    }
    submitted_task = supervisor.submit_result(
        task.task_id,
        attempt_id=attempt_id,
        lease_token=token,
        payload=result_payload,
    )
    assert submitted_task.state in {
        ExecutionState.COMPLETED_PENDING_VERIFICATION,
        ExecutionState.COMPLETED,
    }
    escrow = supervisor.store.get_result(submitted_task.result_id)
    assert escrow is not None
    assert sorted(escrow.payload["messages"][0]["labels"]) == ["IMPORTANT", "INBOX"]
    assert sorted(escrow.payload["messages"][0]["tags"]) == ["tag1", "tag2"]

