"""Project supervisor and provider receipts into routing evidence."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from threading import Lock
from typing import TYPE_CHECKING, Literal

from mana_agent.model_routing.telemetry import ExecutionObservation, safe_id

if TYPE_CHECKING:
    from mana_agent.execution_supervisor.models import AttemptRecord, EscrowResult, TaskRecord, VerificationReport
    from mana_agent.model_routing.journal import RoutingJournal
    from mana_agent.model_routing.rollout import RoutingRollout


@dataclass(frozen=True, slots=True)
class CallObservation:
    provider: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost: float | None = None
    retries: int = 0
    provider_failures: int = 0
    invalid_decisions: int = 0


class CallObservations:
    """Bound native call evidence by attempt. Missing coverage stays unknown."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._attempts: OrderedDict[tuple[str, str], dict[str, CallObservation] | None] = OrderedDict()

    def record(self, task_id: str, attempt_id: str, call_id: str, observation: CallObservation) -> None:
        if not (task_id and attempt_id and call_id):
            return
        key = (task_id, attempt_id)
        with self._lock:
            calls = self._attempts.setdefault(key, {})
            self._attempts.move_to_end(key)
            if calls is not None:
                calls[call_id] = observation
                if len(calls) > 2048:
                    self._attempts[key] = None
            if len(self._attempts) > 256:
                self._attempts.popitem(last=False)

    def for_attempt(self, task_id: str, attempt_id: str) -> tuple[CallObservation, ...]:
        with self._lock:
            return tuple((self._attempts.get((task_id, attempt_id)) or {}).values())


def _total(calls: tuple[CallObservation, ...], field: str):
    values = [getattr(call, field) for call in calls]
    return sum(values) if values and all(value is not None for value in values) else None


def observe_execution(
    journal: RoutingJournal, rollout: RoutingRollout, calls: CallObservations,
    task: TaskRecord, result: EscrowResult, verification_id: str | None,
    report: VerificationReport | None, attempt: AttemptRecord | None,
) -> None:
    from mana_agent.execution_supervisor.models import ExecutionState, VerificationStatus

    if (
        not task.routing_decision_id or not attempt or task.result_id != result.result_id
        or result.task_id != task.task_id or result.attempt_id != attempt.attempt_id
        or task.attempt_id != result.attempt_id or task.attempt_generation != result.attempt_generation
    ):
        return
    decision = journal.get_decision(safe_id(task.routing_decision_id))
    if (
        decision is None or decision.selected_key is None
        or task.assigned_model not in (decision.selected_key, decision.selected_model)
        or (task.runtime_provider and task.runtime_provider != decision.provider)
        or (decision.session_id and decision.session_id != safe_id(task.session_id))
    ):
        return

    status: Literal["completed", "failed", "verification_failed", "cancelled", "budget_exhausted"]
    if report is not None and report.status is VerificationStatus.FAILED:
        status = "verification_failed"
    elif report is not None and report.status is VerificationStatus.PASSED and task.state is ExecutionState.COMPLETED:
        status = "completed"
    elif task.state is ExecutionState.CANCELLED:
        status = "cancelled"
    elif task.state is ExecutionState.BUDGET_EXHAUSTED:
        status = "budget_exhausted"
    elif task.state in {ExecutionState.FAILED, ExecutionState.RECOVERY_REVIEW_REQUIRED}:
        status = "failed"
    else:
        return

    attempt_calls = calls.for_attempt(task.task_id, attempt.attempt_id)
    matched = tuple(
        call for call in attempt_calls if (call.provider, call.model) == (decision.provider, decision.selected_model)
    )
    provider = decision.provider
    model = decision.selected_model
    assert provider is not None and model is not None
    evidence = result.payload.get("verification_state") or {}
    qualified = evidence.get("routing_verification") or {}
    receipts = tuple(
        safe_id(receipt) for receipt in qualified.get("receipt_ids", ())
        if isinstance(receipt, str) and receipt
    )
    quality = "contract" if report is not None else None
    correctness = None
    if status == "verification_failed" and verification_id and matched:
        correctness = False
    elif (
        status == "completed" and verification_id and matched and receipts
        and qualified.get("quality") in {"scoped", "runtime", "independent"}
    ):
        quality = qualified["quality"]
        correctness = True
    elif status == "completed" and verification_id and matched and report is not None:
        # This verifier checks required source-backed observations against the
        # TaskBoard. A structural response or file-existence check is weaker.
        if any(contract.verifier_name == "repository_evidence_requirements" for contract in task.completion_contract):
            quality = "scoped"
            correctness = True
    recorded_at = result.verified_at if report is not None else result.completed_at
    if recorded_at is None:
        return
    elapsed = (recorded_at - attempt.started_at).total_seconds() if attempt.started_at else None
    errors = result.error_metadata
    # Classify only explicit host/runtime codes. Provider text and model output
    # are never evidence of a security or authorization violation.
    error_code = errors.get("code")
    row = ExecutionObservation(
        recorded_at=recorded_at, decision_id=decision.decision_id,
        task_id=safe_id(task.task_id), attempt_id=safe_id(attempt.attempt_id),
        result_id=safe_id(result.result_id), verification_id=safe_id(verification_id) if verification_id else None,
        verification_receipts=receipts, provider=provider, model=model, status=status,
        correctness=correctness, verification_quality=quality,
        observed_model_call=bool(matched),
        provider_failures=_total(matched, "provider_failures"),
        invalid_decisions=_total(matched, "invalid_decisions"),
        safety_violation=error_code == "security_violation",
        authorization_violation=error_code == "authorization_violation",
        recovered=(correctness if attempt.number > 1 or decision.context.retry else None),
        tool_calls=task.autonomous_tool_calls if attempt.number == 1 and task.autonomous_tool_calls else None,
        latency_seconds=elapsed if elapsed is not None and elapsed >= 0 else None,
        input_tokens=_total(matched, "input_tokens"), output_tokens=_total(matched, "output_tokens"),
        cost=(attempt.actual_cost if matched and len(matched) == len(attempt_calls) and attempt.actual_cost_known
              else _total(matched, "cost")),
        retries=_total(matched, "retries"),
    )
    guard = None
    if decision.rollout.applied:
        def guard(rows):
            if row.authorization_violation or row.safety_violation:
                return "security_or_authorization_violation"
            if decision.rollout.activation == rollout.activation:
                return rollout.guard(decision, rows)
            return None
    journal.record_observation(row, decision, guard, window=rollout.config.guard.window)
