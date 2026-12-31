"""Persistent resource coordinator for gateway-owned specialist lanes."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Sequence

from mana_agent.coding.models import compute_duration_breakdown
from mana_agent.compat import process_exists
from mana_agent.gateway.lanes import (
    ACTIVE_LANE_STATES,
    LockMode,
    LaneContract,
    LaneId,
    LanePriority,
    LaneTaskState,
    PRIORITY_ORDER,
    configured_lane_contracts,
    select_lane,
    validate_tool_permission,
)
from mana_agent.multi_agent.taskboard.taskboard import TaskBoard
from mana_agent.multi_agent.core.types import TaskStatus
from mana_agent.workspaces.paths import workspace_dir
from mana_agent.evals.recorder import record_current
from mana_agent.config.settings import Settings
from mana_agent.execution_supervisor import (
    CompletionContract,
    CompletionContractType,
    ExecutionState as SupervisorState,
    ExecutionSupervisor,
    ExecutionSupervisorConfig,
    SideEffectClassification,
    RecoveryDecision,
)
from mana_agent.execution_supervisor.errors import (
    BudgetExceededError,
    CompletionVerificationError,
    ExecutionSupervisorError,
    TaskDeadlineExceededError,
)
from mana_agent.execution_supervisor.models import (
    BudgetOverrunFinalizationDecision,
    CheckpointRecord,
    CheckpointResumeEligibility,
    EscrowLookupStatus,
    ExecutionState,
    RecoveryAction,
    TaskRecord,
    VerifiedExecutionResultLookup,
    utc_now,
)

if os.name == "nt":  # pragma: no cover - exercised on Windows CI
    import msvcrt
else:  # pragma: no cover - platform branch
    import fcntl


def _lock_process_file(handle: Any) -> None:
    if os.name == "nt":  # pragma: no cover - exercised on Windows CI
        handle.seek(0)
        try:
            if not handle.read(1):
                handle.write(b"0")
                handle.flush()
        except (OSError, PermissionError):
            pass
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
    else:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)


def _unlock_process_file(handle: Any) -> None:
    if os.name == "nt":  # pragma: no cover - exercised on Windows CI
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None = None) -> str:
    return (value or _now()).isoformat()


def _stable_hash(value: Mapping[str, Any]) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _completion_verification_failure(manifest: Mapping[str, Any], execution: Any = None, supervised: Any = None) -> str:
    verification = manifest.get("verification")
    if not isinstance(verification, Mapping):
        return "Durable completion verification failed without a persisted verification report."
    checks = verification.get("checks")
    checks = checks if isinstance(checks, list) else []
    failures: list[str] = []
    

    for raw in checks:
        if not isinstance(raw, Mapping) or raw.get("passed") is True:
            continue
        contract = str(raw.get("contract_type") or raw.get("verifier_type") or "contract")
        reference = str(raw.get("artifact_reference") or raw.get("path") or "").strip()
        reason = str(raw.get("failure_reason") or "condition not satisfied").strip()
        label = f"{contract} ({reference})" if reference else contract
        failures.append(f"{label}: {reason}")
    if not failures:
        return "Durable completion verification failed; the persisted report contains no passing completion projection."
    return "Durable completion verification failed: " + "; ".join(failures[:5])


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True, default=str)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        for attempt in range(6):
            try:
                os.replace(temporary, path)
                break
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.01 * (2**attempt))
    finally:
        temporary.unlink(missing_ok=True)


class LaneCoordinatorError(RuntimeError):
    code = "lane_coordinator_error"


class LaneCapacityError(LaneCoordinatorError):
    code = "lane_capacity_unavailable"


class LaneBudgetError(LaneCoordinatorError):
    code = "lane_budget_exhausted"


class LaneLockTimeout(LaneCoordinatorError):
    code = "lane_lock_timeout"


class LaneHandoffError(LaneCoordinatorError):
    code = "lane_handoff_invalid"


_CONTROL_TRANSITIONS: dict[LaneTaskState, frozenset[LaneTaskState]] = {
    LaneTaskState.CREATED: frozenset({LaneTaskState.ROUTING, LaneTaskState.REJECTED, LaneTaskState.FAILED}),
    LaneTaskState.ROUTING: frozenset({LaneTaskState.QUEUED, LaneTaskState.REJECTED, LaneTaskState.FAILED}),
    LaneTaskState.QUEUED: frozenset({LaneTaskState.RUNNING, LaneTaskState.PAUSED, LaneTaskState.CANCELLING, LaneTaskState.BLOCKED, LaneTaskState.REJECTED}),
    LaneTaskState.RUNNING: frozenset({LaneTaskState.WAITING, LaneTaskState.BLOCKED, LaneTaskState.CANCELLING, LaneTaskState.VERIFYING, LaneTaskState.PENDING_BUDGET_DECISION, LaneTaskState.COMPLETED, LaneTaskState.FAILED}),
    LaneTaskState.WAITING: frozenset({LaneTaskState.QUEUED, LaneTaskState.RUNNING, LaneTaskState.PAUSED, LaneTaskState.BLOCKED, LaneTaskState.CANCELLING}),
    LaneTaskState.BLOCKED: frozenset({LaneTaskState.QUEUED, LaneTaskState.CANCELLING, LaneTaskState.FAILED, LaneTaskState.REJECTED}),
    LaneTaskState.PAUSED: frozenset({LaneTaskState.QUEUED, LaneTaskState.CANCELLING}),
    LaneTaskState.CANCELLING: frozenset({LaneTaskState.CANCELLED, LaneTaskState.FAILED}),
    LaneTaskState.HANDOFF: frozenset({LaneTaskState.QUEUED, LaneTaskState.CANCELLING, LaneTaskState.FAILED}),
    LaneTaskState.VERIFYING: frozenset({LaneTaskState.SELECTING_WINNER, LaneTaskState.APPLYING, LaneTaskState.COMPLETED, LaneTaskState.REJECTED, LaneTaskState.FAILED, LaneTaskState.CANCELLING}),
    LaneTaskState.SELECTING_WINNER: frozenset({LaneTaskState.APPLYING, LaneTaskState.REJECTED, LaneTaskState.FAILED, LaneTaskState.CANCELLING}),
    LaneTaskState.APPLYING: frozenset({LaneTaskState.COMPLETED, LaneTaskState.FAILED, LaneTaskState.CANCELLING}),
}

_CONTROL_TERMINAL_STATES = frozenset({
    LaneTaskState.COMPLETED, LaneTaskState.FAILED, LaneTaskState.CANCELLED,
    LaneTaskState.REJECTED, LaneTaskState.TIMED_OUT, LaneTaskState.INTERRUPTED,
    LaneTaskState.BUDGET_EXHAUSTED,
})

from mana_agent.gateway.lane_models import (
    LaneBudget,
    LaneExecution,
    LaneHandoff,
    LaneReservation,
    LockLease,
)


class GatewayLockManager:
    """Lease-based central lock table with reader/writer compatibility."""

    def __init__(self, coordinator: "LaneCoordinator") -> None:
        self.coordinator = coordinator

    @staticmethod
    def _conflicts(left: LockLease, right: LockLease) -> bool:
        if left.task_id == right.task_id:
            return False
        if left.workspace_id != right.workspace_id:
            return False
        if LockMode.WORKSPACE_WRITE in {left.mode, right.mode}:
            return True
        same_repo = bool(left.repository_id and left.repository_id == right.repository_id)
        if not same_repo:
            return False
        if LockMode.REPOSITORY_WRITE in {left.mode, right.mode}:
            return True
        if LockMode.SNAPSHOT_READ in {left.mode, right.mode}:
            return False
        repo_modes = {LockMode.REPOSITORY_READ, LockMode.REPOSITORY_WRITE}
        if left.mode in repo_modes and right.mode in repo_modes:
            return False
        if (
            left.mode == LockMode.REPOSITORY_READ and right.mode == LockMode.FILE_WRITE
        ) or (
            right.mode == LockMode.REPOSITORY_READ and left.mode == LockMode.FILE_WRITE
        ):
            return True
        left_paths, right_paths = set(left.paths), set(right.paths)
        overlap = bool(left_paths.intersection(right_paths))
        if not overlap:
            return False
        return LockMode.FILE_WRITE in {left.mode, right.mode}

    def acquire(
        self,
        *,
        task_id: str,
        mode: LockMode,
        workspace_id: str,
        repository_id: str,
        paths: Sequence[str],
        timeout_seconds: float,
        lease_seconds: int,
    ) -> LockLease | None:
        if mode == LockMode.NONE:
            return None
        canonical = self.coordinator.canonical_paths(paths)
        requested = LockLease(
            lease_id=f"lock_{uuid.uuid4().hex}", task_id=task_id, mode=mode,
            workspace_id=workspace_id, repository_id=repository_id, paths=canonical,
            owner_pid=os.getpid(), acquired_at=_iso(),
            expires_at=_iso(_now() + timedelta(seconds=max(1, lease_seconds))),
        )
        deadline = time.monotonic() + max(0.0, timeout_seconds)
        waiting_emitted = False
        self.coordinator.emit("lock.requested", task_id=task_id, lane_id=None, mode=mode.value)
        with self.coordinator._condition:
            while True:
                acquired = False
                with self.coordinator._process_state_lock():
                    self.coordinator._load_locks_file_locked()
                    self.coordinator._recover_stale_locked()
                    if not any(self._conflicts(requested, lease) for lease in self.coordinator._locks.values()):
                        self.coordinator._locks[requested.lease_id] = requested
                        self.coordinator._persist_locks_file_locked()
                        acquired = True
                if acquired:
                    self.coordinator.emit("lock.acquired", task_id=task_id, lane_id=None, mode=mode.value)
                    return requested
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise LaneLockTimeout(f"Timed out waiting for {mode.value} lock")
                if not waiting_emitted:
                    self.coordinator.emit(
                        "lock.waiting", task_id=task_id, lane_id=None, mode=mode.value
                    )
                    waiting_emitted = True
                self.coordinator._condition.wait(timeout=min(remaining, 0.25))

    def release_task(self, task_id: str) -> None:
        with self.coordinator._condition:
            with self.coordinator._process_state_lock():
                self.coordinator._load_locks_file_locked()
                released = [key for key, value in self.coordinator._locks.items() if value.task_id == task_id]
                for key in released:
                    self.coordinator._locks.pop(key, None)
                if released:
                    self.coordinator._persist_locks_file_locked()
            if released:
                self.coordinator._condition.notify_all()
                self.coordinator.emit("lock.released", task_id=task_id, lane_id=None, count=len(released))

    def recover_stale(self) -> None:
        with self.coordinator._condition:
            with self.coordinator._process_state_lock():
                self.coordinator._load_locks_file_locked()
                before = len(self.coordinator._locks)
                self.coordinator._recover_stale_locked()
                if len(self.coordinator._locks) != before:
                    self.coordinator._persist_locks_file_locked()
            self.coordinator._condition.notify_all()


class LaneCoordinator:
    """Coordinates one owning specialist lane for each gateway task."""

    def __init__(
        self,
        root: str | Path,
        *,
        contracts: Mapping[str, Any] | Mapping[LaneId, LaneContract] | None = None,
        taskboard: TaskBoard | None = None,
        event_sink: Callable[..., None] | None = None,
        global_worker_limit: int = 8,
        provider_limits: Mapping[str, int] | None = None,
        session_token_budget: int | None = None,
        global_token_budget: int | None = None,
        execution_supervisor: ExecutionSupervisor | None = None,
    ) -> None:
        self.root = Path(root).expanduser().resolve()
        self.taskboard = taskboard or TaskBoard(self.root)
        if contracts and all(isinstance(key, LaneId) and isinstance(value, LaneContract) for key, value in contracts.items()):
            self.contracts = dict(contracts)  # type: ignore[arg-type]
        else:
            self.contracts = configured_lane_contracts(contracts)  # type: ignore[arg-type]
        self.event_sink = event_sink
        self.routing_denial_observer: Callable[[str, str], None] | None = None
        self.global_worker_limit = max(1, int(global_worker_limit))
        self.provider_limits = {str(key): max(1, int(value)) for key, value in (provider_limits or {}).items()}
        self.session_token_budget = session_token_budget
        self.global_token_budget = global_token_budget
        self._last_supervisor_ui_heartbeat: dict[str, float] = {}
        self._condition = threading.Condition(threading.RLock())
        self._executions: dict[str, LaneExecution] = {}
        self._locks: dict[str, LockLease] = {}
        self._waiters: list[dict[str, Any]] = []
        self._wait_sequence = 0
        self._claiming_waiters: dict[str, tuple[LaneId, float]] = {}
        self._synchronous_steps: dict[str, set[str]] = {}
        supervisor_config = ExecutionSupervisorConfig.from_settings(Settings())
        self.execution_supervisor = execution_supervisor or ExecutionSupervisor(
            supervisor_config,
            event_sink=self._supervisor_event,
        )
        self.taskboard.set_task_id_reservation_checker(
            lambda task_id: self.execution_supervisor.store.get_task_or_none(task_id)
            is not None
        )
        self._supervisor_heartbeat_stops: dict[str, threading.Event] = {}
        self._supervisor_heartbeat_threads: dict[str, threading.Thread] = {}
        self._human_resume_dispatcher: Callable[[str, str, str, dict[str, Any]], None] | None = None
        self._active_human_resumes: set[tuple[str, str]] = set()
        self.lock_manager = GatewayLockManager(self)
        self.repository = self.taskboard.store.repository
        from mana_agent.persistence.migration import TaskboardGatewayMigrator
        migrator = TaskboardGatewayMigrator(self.taskboard.store.workspace_id, db=self.taskboard.store.db)
        if not migrator.is_gateway_migrated():
            migrator.migrate_gateway()
        self.state_path = workspace_dir(self.taskboard.store.workspace_id) / "gateway" / "lane_coordinator.json"
        self.locks_path = self.state_path.with_name("lane_locks.json")
        self.guard_path = self.state_path.with_name("lane_coordinator.lock")
        self._load()
        self._migrate_legacy_supervisor_records()
        self.recover(
            supervise=self.execution_supervisor.config.startup_recovery,
            initialization=True,
        )

    @property
    def store(self) -> Any:
        """Expose the durable supervisor store required by the inbox controller contract."""
        return self.execution_supervisor.store

    def set_human_resume_dispatcher(
        self,
        dispatcher: Callable[[str, str, str, dict[str, Any]], None] | None,
    ) -> None:
        """Register the branch-owned dispatcher for durable human responses."""
        self._human_resume_dispatcher = dispatcher

    def suspend_for_human_input(
        self,
        task_id: str,
        *,
        inbox_item_id: str,
        checkpoint_id: str,
        request_type: str,
    ) -> Any:
        """Suspend one gateway branch for its linked durable inbox item."""
        task = self.execution_supervisor.suspend_for_human_input(
            task_id,
            inbox_item_id=inbox_item_id,
            checkpoint_id=checkpoint_id,
            request_type=request_type,
        )
        self.transition(
            task_id,
            LaneTaskState.WAITING,
            reason=f"waiting for {request_type} inbox item {inbox_item_id}",
        )
        self._stop_supervisor_heartbeats(task_id)
        return task

    def resume_from_human_input(
        self,
        task_id: str,
        *,
        inbox_item_id: str,
        checkpoint_id: str,
        resume_claim_id: str,
        structured_response: dict[str, Any],
    ) -> Any:
        """Queue only the branch whose durable inbox response holds this claim."""
        task = self.execution_supervisor.resume_from_human_input(
            task_id,
            inbox_item_id=inbox_item_id,
            checkpoint_id=checkpoint_id,
            resume_claim_id=resume_claim_id,
            structured_response=structured_response,
        )
        with self._condition:
            # A response can be replayed by the inbox while its continuation is
            # already running. Only the current queued claim may clear lane ownership.
            if task is not None and resume_claim_id in task.human_resume_claim_ids:
                current = self.execution_supervisor.store.get_task(task_id)
                if (current.state is not SupervisorState.QUEUED
                        or current.human_inputs[-1]["resume_claim_id"] != resume_claim_id):
                    return current
            execution = self._executions[task_id]
            execution.worker_id = ""
            execution.supervisor_attempt_id = ""
            execution.supervisor_lease_token = ""
            execution.updated_at = _iso()
            self._persist_locked()
            if execution.state is LaneTaskState.RUNNING:
                self.transition(
                    task_id,
                    LaneTaskState.WAITING,
                    reason=f"waiting for approval inbox item {inbox_item_id}",
                )
            self.transition(task_id, LaneTaskState.QUEUED, reason="durable human response received")
        self._dispatch_human_resume(
            task_id,
            inbox_item_id=inbox_item_id,
            resume_claim_id=resume_claim_id,
            structured_response=structured_response,
        )
        return task

    def restore_human_wait(
        self,
        task_id: str,
        *,
        inbox_item_id: str,
        checkpoint_id: str,
        request_type: str,
    ) -> Any:
        """Restore an unresolved durable inbox wait without starting new work."""
        task = self.execution_supervisor.restore_human_wait(
            task_id,
            inbox_item_id=inbox_item_id,
            checkpoint_id=checkpoint_id,
            request_type=request_type,
        )
        if self.inspect_task(task_id).state is not LaneTaskState.WAITING:
            self.transition(
                task_id,
                LaneTaskState.WAITING,
                reason=f"restored {request_type} inbox wait {inbox_item_id}",
            )
        self._stop_supervisor_heartbeats(task_id)
        return task

    def _dispatch_human_resume(
        self,
        task_id: str,
        *,
        inbox_item_id: str,
        resume_claim_id: str,
        structured_response: dict[str, Any],
    ) -> bool:
        dispatcher = self._human_resume_dispatcher
        if dispatcher is None:
            return False
        identity = (task_id, resume_claim_id)
        with self._condition:
            if identity in self._active_human_resumes:
                return False
            self._active_human_resumes.add(identity)

        def run() -> None:
            try:
                dispatcher(task_id, inbox_item_id, resume_claim_id, structured_response)
            except Exception as exc:
                execution = self._executions.get(task_id)
                if execution is not None:
                    execution.error = f"human resume dispatch failed: {type(exc).__name__}: {exc}"
                    execution.updated_at = _iso()
                    with self._condition:
                        self._persist_locked()
                self.emit(
                    "human_input.dispatch_failed",
                    task_id=task_id,
                    lane_id=execution.owning_lane if execution is not None else LaneId.RESEARCH,
                    inbox_item_id=inbox_item_id,
                    resume_claim_id=resume_claim_id,
                    error_type=type(exc).__name__,
                )
            finally:
                with self._condition:
                    self._active_human_resumes.discard(identity)
                    self._condition.notify_all()

        resume_worker = threading.Thread(
            target=run,
            name=f"mana-human-resume-{task_id}",
            daemon=True,
        )
        try:
            resume_worker.start()
        except RuntimeError:
            with self._condition:
                self._active_human_resumes.discard(identity)
            raise
        return True

    def dispatch_queued_human_resume(
        self,
        task_id: str,
        *,
        inbox_item_id: str,
        resume_claim_id: str,
        structured_response: dict[str, Any],
    ) -> bool:
        """Dispatch a recovered response only while its exact branch is still queued."""
        task = self.execution_supervisor.store.get_task_or_none(task_id)
        execution = self._executions.get(task_id)
        if (
            task is None
            or task.state is not SupervisorState.QUEUED
            or task.waiting_inbox_item_id
            or execution is None
            or execution.state is not LaneTaskState.QUEUED
        ):
            return False
        return self._dispatch_human_resume(
            task_id,
            inbox_item_id=inbox_item_id,
            resume_claim_id=resume_claim_id,
            structured_response=structured_response,
        )

    def _supervisor_event(self, event_type: str, payload: dict[str, Any]) -> None:
        task_id = str(payload.get("task_id") or "")
        if event_type == "heartbeat":
            now = time.monotonic()
            previous = self._last_supervisor_ui_heartbeat.get(task_id, 0.0)
            if now - previous < max(60.0, self.execution_supervisor.config.heartbeat_seconds * 4.0):
                return
            self._last_supervisor_ui_heartbeat[task_id] = now
        lane = self._executions.get(task_id)
        self.emit(
            event_type,
            task_id=task_id,
            lane_id=lane.owning_lane if lane else None,
            execution_supervisor=True,
            supervisor_event=payload,
        )

    def canonical_paths(self, paths: Sequence[str]) -> list[str]:
        resolved: list[str] = []
        for item in paths:
            path = Path(str(item))
            target = path if path.is_absolute() else self.root / path
            canonical = str(target.expanduser().resolve(strict=False))
            if canonical not in resolved:
                resolved.append(canonical)
        return sorted(resolved)

    def emit(self, event_type: str, *, task_id: str, lane_id: LaneId | None, **metadata: Any) -> None:
        payload = {"event_type": event_type, "task_id": task_id, "lane_id": lane_id.value if lane_id else None, **metadata}
        record_current(event_type, payload)
        try:
            self.taskboard.store.append_history({"event_type": event_type, "payload": payload, "created_at": _iso()})
        except OSError:
            pass
        if callable(self.event_sink):
            title = {
                "lane.queued": "Waiting for specialist lane",
                "lane.started": f"{lane_id.value.title() if lane_id else 'Lane'} work",
                "lock.waiting": "Waiting for repository lock",
                "lane.completed": "Specialist lane completed",
            }.get(event_type, event_type.replace(".", " ").title())
            try:
                self.event_sink(event_type, title, status=metadata.pop("status", "running"), metadata=payload)
            except Exception:
                pass

    def select_lane(self, *, entry_route: str = "", intent: str = "", model_lane: str | LaneId | None = None) -> LaneId:
        lane = select_lane(entry_route=entry_route, intent=intent, model_lane=model_lane)
        contract = self.contracts[lane]
        if not contract.enabled:
            raise LaneCoordinatorError(f"Selected specialist lane {lane.value} is disabled")
        return lane

    def reserve(
        self,
        *,
        normalized_intent: str,
        lane_id: LaneId,
        session_id: str,
        workspace_id: str,
        repository_id: str,
        target_files: Sequence[str] = (),
        parent_task_id: str | None = None,
        root_task_id: str | None = None,
        priority: LanePriority | None = None,
        model: str = "",
        requested_input_tokens: int = 0,
        requested_output_tokens: int = 0,
        estimated_cost: float | None = None,
        model_context_window: int = 0,
        model_max_output_tokens: int = 0,
        estimate_confidence: str = "",
        estimate_source: str = "",
        capabilities: Sequence[str] = (),
        routing_decision_id: str = "",
        provider: str = "",
        task_type: str = "single",
        taskboard_task_id: str | None = None,
        supersedes_execution_id: str = "",
        derived_from_execution_id: str = "",
        previous_execution_id: str = "",
        trigger_turn_id: str = "",
        relation_type: str = "independent",
        previous_task_id: str = "",
        user_message_id: str = "",
        supervision_contract_decision_id: str = "",
        side_effect_classification: SideEffectClassification | None = None,
        completion_contract: Sequence[CompletionContract] = (),
        compensation_strategy: str = "",
        important_constraints: Sequence[str] = (),
        execution_workspace: Path | None = None,
        workflow_coordinator: bool = False,
        apply_default_deadline: bool = True,
    ) -> LaneReservation:
        assigned_root = execution_workspace.resolve() if execution_workspace is not None else self.root
        if assigned_root != self.root:
            parent = self.execution_supervisor.store.get_task_or_none(parent_task_id) if parent_task_id else None
            if parent is None or Path(parent.workspace_path).resolve() != assigned_root:
                raise PermissionError("A child execution must use its parent's assigned worktree")
        if not self.execution_supervisor.config.enabled:
            raise LaneCoordinatorError(
                "execution supervisor is disabled; no gateway task was created"
            )
        contract = self.contracts[lane_id]
        if workflow_coordinator and (lane_id not in {LaneId.CODING, LaneId.RESEARCH} or capabilities):
            raise LaneCoordinatorError("A coding workflow coordinator cannot reserve tool capabilities directly")
        if contract.requires_repository and not repository_id:
            raise LaneCoordinatorError(f"Lane {lane_id.value} requires a repository identity")
        if contract.allowed_models and model not in contract.allowed_models:
            raise LaneCoordinatorError(f"Model {model or '<unset>'} is not allowed for lane {lane_id.value}")
        files = self.canonical_paths(target_files)
        fingerprint = _stable_hash({
            "intent": " ".join(normalized_intent.lower().split()), "repository_id": repository_id,
            "workspace_id": workspace_id, "target_files": files,
            "lane": lane_id.value, "parent_task_id": parent_task_id,
            "relation_type": relation_type,
            "workflow_coordinator": workflow_coordinator,
        })
        # ``lane_id`` is itself a validated structured routing decision. Older
        # callers did not persist a separate decision ID, so derive a stable
        # audit reference from that explicit selection without rerouting.
        effective_routing_decision_id = routing_decision_id or f"lane-selection:{fingerprint}"
        selected_priority = priority or contract.default_priority
        with self._condition:
            reuses_parent = bool(parent_task_id and taskboard_task_id
                                 and taskboard_task_id in (self._synchronous_steps.get(parent_task_id) or ()))
            self._wait_sequence += 1
            waiter = {
                "waiter_id": f"wait_{uuid.uuid4().hex}",
                # A multi-task child has a TaskBoard identity before capacity
                # becomes available. Preserve that identity on the transient
                # waiter so callers can explain why that task has not yet
                # materialized a lane execution, lease, or QueueManager job.
                "task_id": str(taskboard_task_id or ""),
                "lane_id": lane_id.value,
                "model": model,
                "priority": selected_priority.value,
                "sequence": self._wait_sequence,
                "created_at": _iso(),
            }
            self._waiters.append(waiter)
            waiter_persisted = False
            deadline = time.monotonic() + contract.timeout_seconds
            try:
                while True:
                    for active in self._executions.values():
                        active_fingerprint = _stable_hash({
                            "intent": " ".join(active.normalized_intent.lower().split()), "repository_id": active.repository_id,
                            "workspace_id": active.workspace_id,
                            "target_files": active.target_files, "lane": active.owning_lane.value,
                            "parent_task_id": active.parent_task_id,
                            "relation_type": active.relation_type,
                            "workflow_coordinator": active.workflow_coordinator,
                        })
                        explicit_identity_matches = (
                            not taskboard_task_id
                            or active.taskboard_task_id == taskboard_task_id
                        )
                        if (
                            active.state in ACTIVE_LANE_STATES
                            and active_fingerprint == fingerprint
                            and explicit_identity_matches
                        ):
                            self.emit("lane.duplicate_detected", task_id=active.task_id, lane_id=lane_id, duplicate_of=active.task_id)
                            return LaneReservation(active, duplicate=True)
                    capacity_available = True
                    try:
                        self._assert_capacity(contract, model, exclude_task_id=parent_task_id if reuses_parent else "")
                    except LaneCapacityError:
                        capacity_available = False
                    if capacity_available and (reuses_parent or self._next_waiter_id() == waiter["waiter_id"]):
                        if waiter_persisted and not reuses_parent:
                            self._claiming_waiters[waiter["waiter_id"]] = (contract.lane_id, time.monotonic())
                        break
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise LaneCapacityError(f"lane {lane_id.value} capacity wait timed out")
                    if not waiter_persisted:
                        self.emit(
                            "lane.queued",
                            task_id=waiter["waiter_id"],
                            lane_id=lane_id,
                            reason="capacity",
                        )
                        self._persist_locked()
                        waiter_persisted = True
                    self._condition.wait(timeout=min(remaining, 0.25))
            finally:
                self._waiters = [item for item in self._waiters if item["waiter_id"] != waiter["waiter_id"]]
                if waiter_persisted:
                    self._persist_locked()
            budget = LaneBudget(
                reserved_input_tokens=max(0, requested_input_tokens),
                reserved_output_tokens=max(0, requested_output_tokens),
                estimated_cost=max(0.0, float(estimated_cost or 0.0)),
                estimated_cost_known=estimated_cost is not None,
                model_context_window=max(0, int(model_context_window)),
                model_max_output_tokens=max(0, int(model_max_output_tokens)),
                estimate_confidence=estimate_confidence,
                estimate_source=estimate_source,
            )
            if parent_task_id:
                parent = self._executions.get(parent_task_id)
                if parent is None:
                    raise LaneBudgetError("parent task budget is unavailable")
                # Grow the active parent (and ancestors) before the child is
                # charged against session/global caps, so the expanded parent
                # envelope is included in the subsequent budget assertion.
                # Terminal parents do not constrain children (same policy as
                # recalculate_budget). Hard-fail only when expansion exceeds a
                # real lane/session/global cap.
                if parent.state not in {
                    LaneTaskState.COMPLETED,
                    LaneTaskState.VERIFYING,
                    LaneTaskState.FAILED,
                    LaneTaskState.CANCELLED,
                }:
                    self._ensure_parent_envelope_for_child_locked(
                        child_task_id=None,
                        parent_task_id=parent_task_id,
                        required_child_tokens=budget.reserved_tokens,
                        child_estimated_cost=(
                            float(budget.estimated_cost)
                            if budget.estimated_cost_known
                            else None
                        ),
                        reason="parent envelope for child reservation",
                    )
            self._assert_budget(contract, session_id, budget)
            if taskboard_task_id:
                task = self.taskboard.get_task(taskboard_task_id)
                expected_parent = self._executions[parent_task_id].taskboard_task_id if parent_task_id else None
                if task.parent_task_id != expected_parent:
                    raise LaneCoordinatorError("existing TaskBoard child does not match the selected lane parent")
                self.taskboard.add_files_to_inspect(task.task_id, files)
            elif parent_task_id:
                parent_execution = self._executions[parent_task_id]
                task = self.taskboard.create_child_task(
                    parent_execution.taskboard_task_id,
                    title=f"{contract.display_name}: {normalized_intent[:100]}",
                    user_request=normalized_intent,
                    owner_agent_id=f"lane:{lane_id.value}",
                    trigger_turn_id=trigger_turn_id,
                    relation_type=relation_type,
                    previous_task_id=previous_task_id or parent_task_id,
                )
                self.taskboard.add_files_to_inspect(task.task_id, files)
            else:
                task = self.taskboard.create_task(
                    title=f"{contract.display_name}: {normalized_intent[:100]}", user_request=normalized_intent,
                    normalized_goal=normalized_intent, owner_agent_id=f"lane:{lane_id.value}",
                    related_files=files, action_type=f"lane:{lane_id.value}", workspace_id=workspace_id,
                    session_id=session_id, repository_ids=[repository_id] if repository_id else [],
                    primary_repository_id=repository_id,
                    trigger_turn_id=trigger_turn_id,
                    relation_type=relation_type,
                    previous_task_id=previous_task_id,
                )
            task_id = task.task_id
            side_effect = side_effect_classification or (
                SideEffectClassification.READ_ONLY
                if lane_id in {LaneId.RESEARCH, LaneId.REVIEW, LaneId.VERIFY}
                and not contract.requires_write_access
                and set(capabilities).issubset({"repository_read"})
                else SideEffectClassification.UNKNOWN
            )
            if workflow_coordinator and side_effect_classification is None:
                side_effect = SideEffectClassification.READ_ONLY
            initial_contract = list(completion_contract) or [
                CompletionContract(
                    contract_type=CompletionContractType.STRUCTURED_RESULT_VALID,
                    metadata={
                        "required_keys": ["lane_state", "verification_evidence_present"],
                        "expected_values": {"lane_state": "completed"},
                    },
                )
            ]
            contract_decision_id = supervision_contract_decision_id or effective_routing_decision_id
            self.execution_supervisor.create_task(
                task_id=task_id,
                parent_task_id=parent_task_id,
                task_type=task_type,
                workflow_coordinator=workflow_coordinator,
                assigned_agent=f"lane:{lane_id.value}",
                assigned_model=model,
                runtime_provider=provider,
                workspace_path=assigned_root,
                routing_decision_id=effective_routing_decision_id,
                side_effect_classification=side_effect,
                completion_contract=initial_contract,
                compensation_strategy=compensation_strategy,
                dependency_task_ids=task.depends_on,
                token_budget=budget.reserved_tokens or None,
                estimated_cost=(budget.estimated_cost if budget.estimated_cost_known else None),
                model_context_window=budget.model_context_window,
                model_max_output_tokens=budget.model_max_output_tokens,
                estimate_confidence=budget.estimate_confidence,
                estimate_source=budget.estimate_source,
                monetary_budget=contract.cost_budget,
                apply_default_deadline=apply_default_deadline,
                execution_fingerprint=fingerprint,
                session_id=session_id,
                workspace_id=workspace_id,
                repository_id=repository_id,
                normalized_intent=normalized_intent,
                requested_operation=lane_id.value,
                target_resources=files,
                expected_output=task_type,
                important_constraints=important_constraints,
                field_provenance={
                    "side_effect_classification": "model_selected_lane_contract",
                    "completion_contract": "model_selected_lane_contract",
                    "target_resources": "model_selected" if files else "not_applicable_or_not_selected",
                    "important_constraints": (
                        "model_selected" if important_constraints else "not_applicable_or_not_selected"
                    ),
                },
                supervision_contract_decision_id=contract_decision_id,
                supersedes_execution_id=supersedes_execution_id,
                derived_from_execution_id=derived_from_execution_id,
                previous_execution_id=previous_execution_id,
                trigger_turn_id=trigger_turn_id,
                relation_type=relation_type,
                previous_task_id=previous_task_id,
                task_created_at=datetime.fromisoformat(waiter["created_at"].replace("Z", "+00:00")),
                scheduled_at=datetime.now(timezone.utc),
                idempotency_key=(f"{session_id}:{user_message_id}" if user_message_id else ""),
            )
            self.execution_supervisor.queue(task_id)
            scheduled_at_iso = _iso()
            execution = LaneExecution(
                task_id=task_id,
                root_task_id=(root_task_id or (self._executions[parent_task_id].root_task_id if parent_task_id else task_id)),
                parent_task_id=parent_task_id,
                owning_lane=lane_id, state=LaneTaskState.QUEUED, normalized_intent=normalized_intent,
                repository_id=repository_id, workspace_id=workspace_id, session_id=session_id,
                target_files=files, priority=selected_priority, budget=budget,
                taskboard_task_id=task.task_id, model=model, capabilities=list(capabilities),
                routing_decision_id=effective_routing_decision_id, provider=provider, task_type=task_type,
                workflow_coordinator=workflow_coordinator,
                trigger_turn_id=trigger_turn_id, relation_type=relation_type, previous_task_id=previous_task_id,
                user_message_id=user_message_id,
                waiter_id=waiter["waiter_id"],
                task_created_at=waiter["created_at"],
                scheduled_at=scheduled_at_iso,
                lane_history=[{"lane_id": lane_id.value, "state": "queued", "at": scheduled_at_iso}],
            )
            self._executions[task_id] = execution
            tb_task = self.taskboard.get_task_or_none(task_id) if hasattr(self.taskboard, "get_task_or_none") else self.taskboard.get_task(task_id)
            if tb_task is not None:
                if hasattr(tb_task, "task_created_at") and not tb_task.task_created_at:
                    tb_task.task_created_at = datetime.fromisoformat(waiter["created_at"].replace("Z", "+00:00"))
                if hasattr(tb_task, "scheduled_at") and not tb_task.scheduled_at:
                    tb_task.scheduled_at = datetime.fromisoformat(scheduled_at_iso.replace("Z", "+00:00"))
            self.taskboard.update_status(task_id, TaskStatus.ROUTED)
            self.taskboard.update_status(task_id, TaskStatus.QUEUED)
            if workflow_coordinator:
                self.taskboard.update_orchestration(task_id, owning_lane=lane_id.value)
            self._persist_locked()
            self.emit("lane.queued", task_id=task_id, lane_id=lane_id)
            self.emit("task.created", task_id=task_id, lane_id=lane_id, parent_task_id=parent_task_id)
            self.emit("model.assigned", task_id=task_id, lane_id=lane_id, routing_decision_id=effective_routing_decision_id, provider=provider, model=model)
            self.emit("resource.reserved", task_id=task_id, lane_id=lane_id, budget=asdict(budget))
            return LaneReservation(execution)

    def start(self, reservation: LaneReservation) -> LaneExecution:
        execution = reservation.execution
        if reservation.duplicate:
            return execution
        contract = self.contracts[execution.owning_lane]
        mode = LockMode.NONE if execution.workflow_coordinator else contract.lock_policy
        paths = execution.target_files
        assigned_task = self.taskboard.get_task(execution.task_id)
        if assigned_task.task_kind in {"investigation", "understanding"} and paths:
            mode = LockMode.FILE_READ
        if (mode == LockMode.FILE_WRITE and "repository_write" not in execution.capabilities
                and execution.owning_lane == LaneId.CODING
                and (assigned_task.mode_workflow.get("adaptive_pool_child")
                     or assigned_task.mode_workflow.get("assignment_effect") == "verification")):
            workflow = assigned_task.mode_workflow
            if paths and workflow.get("assignment_effect") == "verification" and workflow.get("assignment_verification_command"):
                # The preselected check binds its inputs inside a private snapshot.
                mode = LockMode.SNAPSHOT_READ
            elif workflow.get("adaptive_pool_child") and not {"shell_write", "git_write"}.intersection(execution.capabilities):
                mode = LockMode.FILE_READ if paths else LockMode.REPOSITORY_READ
        if mode == LockMode.NONE and "repository_write" in execution.capabilities:
            mode = LockMode.FILE_WRITE
        elif mode == LockMode.NONE and "repository_read" in execution.capabilities:
            mode = LockMode.REPOSITORY_READ
        if mode in {LockMode.FILE_READ, LockMode.FILE_WRITE} and not paths:
            mode = LockMode.REPOSITORY_WRITE if contract.requires_write_access else LockMode.REPOSITORY_READ
        self.lock_manager.acquire(
            task_id=execution.task_id, mode=mode, workspace_id=execution.workspace_id,
            repository_id=execution.repository_id, paths=paths,
            timeout_seconds=float(contract.timeout_seconds), lease_seconds=contract.timeout_seconds + 30,
        )
        try:
            current = self.execution_supervisor.store.get_task(execution.task_id)
            if execution.supervisor_attempt_id and execution.supervisor_lease_token:
                supervised = self.execution_supervisor.resume_running(
                    execution.task_id,
                    attempt_id=execution.supervisor_attempt_id,
                    lease_token=execution.supervisor_lease_token,
                )
                lease_token = execution.supervisor_lease_token
            else:
                if current.state == SupervisorState.RETRY_SCHEDULED:
                    current = self.execution_supervisor.release_retry(execution.task_id)
                if current.state != SupervisorState.QUEUED:
                    raise LaneCoordinatorError(
                        "durable task is not ready for a new lease; recover or wait for the "
                        "active lease to expire before resuming"
                    )
                supervised, lease_token = self.execution_supervisor.acquire_lease(
                    execution.task_id,
                    owner=f"gateway:{os.getpid()}",
                    worker=f"gateway:{os.getpid()}:{threading.get_ident()}",
                )
                self.execution_supervisor.start(
                    execution.task_id,
                    attempt_id=supervised.attempt_id,
                    lease_token=lease_token,
                )
        except Exception:
            self.lock_manager.release_task(execution.task_id)
            raise
        with self._condition:
            if getattr(execution, "waiter_id", ""):
                self._claiming_waiters.pop(execution.waiter_id, None)
            execution.state = LaneTaskState.RUNNING
            execution.worker_id = f"gateway:{os.getpid()}:{threading.get_ident()}"
            execution.worker_claimed_at = _iso()
            execution.heartbeat_failure = ""
            execution.supervisor_attempt_id = supervised.attempt_id
            execution.supervisor_lease_token = lease_token
            execution.last_heartbeat = execution.updated_at = _iso()
            execution.lane_history.append({"lane_id": execution.owning_lane.value, "state": "running", "at": execution.updated_at})
            def update_claimed(curr: TaskRecord) -> None:
                curr.worker_claimed_at = datetime.fromisoformat(execution.worker_claimed_at.replace("Z", "+00:00"))
                curr.updated_at = utc_now()
            self.execution_supervisor.store.update_task(execution.task_id, update_claimed)
            task_status = self.taskboard.get_task(execution.taskboard_task_id).status
            if task_status in {TaskStatus.QUEUED, TaskStatus.ROUTED, TaskStatus.WAITING_FOR_TOOLS}:
                self.taskboard.update_status(execution.taskboard_task_id, TaskStatus.IN_PROGRESS)
            tb_task = self.taskboard.get_task_or_none(execution.taskboard_task_id) if hasattr(self.taskboard, "get_task_or_none") else self.taskboard.get_task(execution.taskboard_task_id)
            if tb_task is not None and hasattr(tb_task, "worker_claimed_at") and not tb_task.worker_claimed_at:
                tb_task.worker_claimed_at = datetime.fromisoformat(execution.worker_claimed_at.replace("Z", "+00:00"))
            self._persist_locked()
        self._start_supervisor_heartbeats(execution)
        self.emit("lane.started", task_id=execution.task_id, lane_id=execution.owning_lane)
        return execution

    def _start_supervisor_heartbeats(self, execution: LaneExecution) -> None:
        self._stop_supervisor_heartbeats(execution.task_id)
        stop = threading.Event()
        self._supervisor_heartbeat_stops[execution.task_id] = stop
        # Lease credentials belong to one attempt. Capture them rather than
        # reading mutable execution fields on each renewal; recovery may replace
        # those fields while an old heartbeat thread is winding down.
        attempt_id = execution.supervisor_attempt_id
        lease_token = execution.supervisor_lease_token

        def renew() -> None:
            interval = self.execution_supervisor.config.heartbeat_seconds
            while not stop.wait(interval):
                try:
                    renewed = self.execution_supervisor.heartbeat(
                        execution.task_id,
                        attempt_id=attempt_id,
                        lease_token=lease_token,
                    )
                    if execution.owning_lane == LaneId.CODING and not stop.is_set():
                        from mana_agent.repository_evidence.tool_queue import ToolQueueStore

                        try:
                            ToolQueueStore(self.taskboard.store.db).refresh_operation_leases(renewed)
                        except (OSError, ValueError, sqlite3.Error):
                            logging.getLogger(__name__).warning(
                                "Could not refresh the job lease projection for %s", execution.task_id,
                            )
                except Exception as exc:
                    # Lifecycle transitions revoke a lease before their caller
                    # stops this thread (e.g. suspension or completion). A
                    # renewal that loses that race is expected, not evidence
                    # that the active worker lost ownership. Only surface a
                    # failure while this same attempt is still authoritative.
                    if stop.is_set():
                        return
                    inspection_error = ""
                    try:
                        current = self.execution_supervisor.store.get_task_or_none(
                            execution.task_id
                        )
                    except Exception as state_exc:
                        current = None
                        inspection_error = f"; current attempt could not be verified: {state_exc}"
                    if not inspection_error and (
                        current is None
                        or current.attempt_id != attempt_id
                        or current.state
                        not in {
                            SupervisorState.LEASED,
                            SupervisorState.RUNNING,
                            SupervisorState.CHECKPOINTING,
                        }
                    ):
                        return
                    # Fence the write against an attempt replacement or shutdown
                    # that happened while the durable state was being inspected.
                    with self._condition:
                        if (
                            stop.is_set()
                            or execution.supervisor_attempt_id != attempt_id
                        ):
                            return
                        failure = (
                            f"supervisor heartbeat failed: {type(exc).__name__}: {exc}"
                            f"{inspection_error}"
                        )
                        execution.heartbeat_failure = failure
                        execution.error = failure
                        stop.set()
                    return

        heartbeat_thread = threading.Thread(
            target=renew,
            name=f"mana-supervisor-heartbeat-{execution.task_id}",
            daemon=True,
        )
        self._supervisor_heartbeat_threads[execution.task_id] = heartbeat_thread
        heartbeat_thread.start()

    def _stop_supervisor_heartbeats(self, task_id: str) -> None:
        stop = self._supervisor_heartbeat_stops.pop(task_id, None)
        if stop is not None:
            stop.set()
        heartbeat_thread = self._supervisor_heartbeat_threads.pop(task_id, None)
        if heartbeat_thread is not None and heartbeat_thread is not threading.current_thread():
            heartbeat_thread.join(timeout=min(5.0, self.execution_supervisor.config.lease_seconds / 2))

    def can_checkpoint(self, task_id: str) -> bool:
        """Check whether the authoritative execution supervisor permits checkpointing."""
        execution = self._executions.get(task_id)
        if execution is not None and execution.state == LaneTaskState.WAITING:
            return False
        return self.execution_supervisor.can_checkpoint(task_id)

    def checkpoint(
        self,
        task_id: str,
        *,
        boundary: str,
        resume_payload: Mapping[str, Any] | None = None,
        completed_steps: Sequence[str] = (),
        pending_steps: Sequence[str] = (),
    ) -> str:
        execution = self._executions.get(task_id)
        if execution is None:
            return ""
        if not self.can_checkpoint(task_id):
            return execution.checkpoint_id or ""
        task = self.taskboard.get_task(task_id)
        resume_payload = {**dict(resume_payload or {}), "repository_evidence_refs": task.evidence_refs,
                          "coding_assignment": task.coding_assignment, "evidence_requirements": task.evidence_requirements}
        checkpoint = self.execution_supervisor.checkpoint(
            task_id,
            attempt_id=execution.supervisor_attempt_id,
            lease_token=execution.supervisor_lease_token,
            resume_payload={"boundary": boundary, **dict(resume_payload or {})},
            completed_steps=completed_steps,
            pending_steps=pending_steps,
            child_execution_ids=[
                item.task_id
                for item in self._executions.values()
                if item.parent_task_id == task_id
            ],
            result_escrow_references=[
                item.result_id
                for item in self.execution_supervisor.store.unacknowledged_results(task_id)
            ],
            budget_snapshot=asdict(execution.budget),
            resume_cursor=boundary,
            caller="lane_coordinator",
        )
        if checkpoint is None:
            self.emit(
                "checkpoint.skipped",
                task_id=task_id,
                lane_id=execution.owning_lane,
                checkpoint_id=execution.checkpoint_id,
                boundary=boundary,
                status="skipped",
            )
            return execution.checkpoint_id or ""

        execution.checkpoint_id = checkpoint.checkpoint_id
        execution.updated_at = _iso()
        with self._condition:
            self._persist_locked()
        self.emit(
            "checkpoint.saved",
            task_id=task_id,
            lane_id=execution.owning_lane,
            checkpoint_id=checkpoint.checkpoint_id,
            boundary=boundary,
        )
        return checkpoint.checkpoint_id

    @contextmanager
    def execution(self, **kwargs: Any) -> Iterator[LaneReservation]:
        reservation = self.reserve(**kwargs)
        if reservation.duplicate:
            yield reservation
            return
        self.start(reservation)
        try:
            yield reservation
        except BaseException as exc:
            self.finish(reservation.execution.task_id, state=LaneTaskState.FAILED, error=str(exc))
            raise

    def complete_lane(
        self,
        task_id: str,
        *,
        state: LaneTaskState = LaneTaskState.COMPLETED,
        **kwargs: Any,
    ) -> LaneExecution:
        return self.finish(task_id, state=state, **kwargs)

    def finish(
        self,
        task_id: str,
        *,
        state: LaneTaskState = LaneTaskState.COMPLETED,
        changed_files: Sequence[str] = (),
        reconciled_file_versions: Mapping[str, str] | None = None,
        consumed_input_tokens: int = 0,
        consumed_output_tokens: int = 0,
        actual_cost: float | None = None,
        verification_state: Mapping[str, Any] | None = None,
        error: str = "",
        provider_metadata: Mapping[str, Any] | Any | None = None,
    ) -> LaneExecution:
        effective_provider_metadata = provider_metadata
        if effective_provider_metadata is None and isinstance(verification_state, Mapping):
            # Coding adapters expose provider evidence under this typed result
            # field; only that explicit field is promoted to supervisor escrow.
            effective_provider_metadata = verification_state.get("codex_metadata")
        with self._condition:
            execution = self._executions[task_id]
            if execution.state == LaneTaskState.WAITING and state in {LaneTaskState.WAITING, LaneTaskState.RUNNING}:
                return execution
            if getattr(execution, "waiter_id", ""):
                self._claiming_waiters.pop(execution.waiter_id, None)
            if state == LaneTaskState.COMPLETED and execution.heartbeat_failure:
                supervised = self.execution_supervisor.get_task(task_id)
                if supervised.wall_clock_deadline_exceeded(self.execution_supervisor.clock()):
                    state = LaneTaskState.TIMED_OUT
                    error = "task wall-clock deadline exceeded"
                else:
                    state = LaneTaskState.FAILED
                    error = execution.heartbeat_failure
            execution.changed_files = self.canonical_paths(changed_files)
            execution_had_usage = execution.budget.consumed_tokens > 0
            incremental_usage = consumed_input_tokens > 0 or consumed_output_tokens > 0
            execution.budget.consumed_input_tokens += max(0, consumed_input_tokens)
            execution.budget.consumed_output_tokens += max(0, consumed_output_tokens)
            execution.budget.turn_consumed_tokens += max(0, consumed_input_tokens) + max(0, consumed_output_tokens)
            execution.budget.turn_reserved_tokens = max(
                0,
                execution.budget.turn_reserved_tokens
                - (max(0, consumed_input_tokens) + max(0, consumed_output_tokens)),
            )
            execution.budget.actual_cost += max(0.0, float(actual_cost or 0.0))
            if actual_cost is not None:
                execution.budget.actual_cost_known = (
                    not execution_had_usage or execution.budget.actual_cost_known
                )
            elif incremental_usage:
                execution.budget.actual_cost_known = False
            if execution.parent_task_id and execution.parent_task_id in self._executions:
                parent = self._executions[execution.parent_task_id]
                parent_had_usage = parent.budget.consumed_tokens > 0
                parent.budget.consumed_input_tokens += max(0, consumed_input_tokens)
                parent.budget.consumed_output_tokens += max(0, consumed_output_tokens)
                parent.budget.turn_consumed_tokens += max(0, consumed_input_tokens) + max(0, consumed_output_tokens)
                parent.budget.turn_reserved_tokens = max(
                    0,
                    parent.budget.turn_reserved_tokens
                    - (max(0, consumed_input_tokens) + max(0, consumed_output_tokens)),
                )
                parent.budget.actual_cost += max(0.0, float(actual_cost or 0.0))
                if actual_cost is not None:
                    parent.budget.actual_cost_known = (
                        not parent_had_usage or parent.budget.actual_cost_known
                    )
                elif incremental_usage:
                    parent.budget.actual_cost_known = False
                parent.updated_at = _iso()
            execution.verification_state.update(dict(verification_state or {}))
            if effective_provider_metadata is not None:
                self.execution_supervisor.persist_provider_metadata(task_id, effective_provider_metadata)
            p_started = None
            p_completed = None
            if isinstance(effective_provider_metadata, Mapping):
                p_started = effective_provider_metadata.get("provider_started_at")
                p_completed = effective_provider_metadata.get("provider_completed_at")
            if isinstance(verification_state, Mapping):
                if not p_started:
                    p_started = verification_state.get("provider_started_at")
                if not p_completed:
                    p_completed = verification_state.get("provider_completed_at")
            if p_started:
                execution.provider_started_at = str(p_started)
            if p_completed:
                execution.provider_completed_at = str(p_completed)
            execution.task_completed_at = _iso()
            breakdown = compute_duration_breakdown(
                task_created_at=execution.task_created_at or execution.created_at,
                scheduled_at=execution.scheduled_at,
                worker_claimed_at=execution.worker_claimed_at,
                provider_started_at=execution.provider_started_at,
                provider_completed_at=execution.provider_completed_at,
                task_completed_at=execution.task_completed_at,
            )
            execution.duration_breakdown = breakdown
            def update_timestamps(curr: TaskRecord) -> None:
                if execution.task_created_at:
                    curr.task_created_at = datetime.fromisoformat(execution.task_created_at.replace("Z", "+00:00"))
                if execution.scheduled_at:
                    curr.scheduled_at = datetime.fromisoformat(execution.scheduled_at.replace("Z", "+00:00"))
                if execution.worker_claimed_at:
                    curr.worker_claimed_at = datetime.fromisoformat(execution.worker_claimed_at.replace("Z", "+00:00"))
                if execution.provider_started_at:
                    try:
                        curr.provider_started_at = datetime.fromisoformat(execution.provider_started_at.replace("Z", "+00:00"))
                    except Exception:
                        pass
                if execution.provider_completed_at:
                    try:
                        curr.provider_completed_at = datetime.fromisoformat(execution.provider_completed_at.replace("Z", "+00:00"))
                    except Exception:
                        pass
                if execution.task_completed_at:
                    curr.task_completed_at = datetime.fromisoformat(execution.task_completed_at.replace("Z", "+00:00"))
                curr.duration_breakdown = dict(breakdown)
                curr.updated_at = utc_now()
            self.execution_supervisor.store.update_task(task_id, update_timestamps)
            execution.error = error
            execution.updated_at = execution.last_heartbeat = _iso()
            accounted_input_tokens = execution.budget.consumed_input_tokens
            accounted_output_tokens = execution.budget.consumed_output_tokens
            accounted_actual_cost = execution.budget.actual_cost
        self._stop_supervisor_heartbeats(task_id)
        verified = False
        if state == LaneTaskState.COMPLETED:
            workspace_root = Path(self.execution_supervisor.get_task(task_id).workspace_path or self.root)
            lookup = self.execution_supervisor.get_verified_execution_result(task_id)
            if lookup.status == EscrowLookupStatus.FOUND and lookup.is_verified and lookup.task is not None:
                supervised = lookup.task
                verified = supervised.state == SupervisorState.COMPLETED
                state = LaneTaskState.COMPLETED if verified else LaneTaskState.VERIFYING
            else:
                contracts: list[CompletionContract] = []
                for changed in execution.changed_files:
                    path = Path(changed)
                    path = (workspace_root / path).resolve() if not path.is_absolute() else path.resolve()
                    relative = path.relative_to(workspace_root.resolve())
                    version = (reconciled_file_versions or {}).get(relative.as_posix())
                    if path.is_file():
                        contracts.append(
                            CompletionContract(
                                contract_type=CompletionContractType.FILE_EXISTS,
                                path=str(relative),
                                minimum_size=0,
                                expected_sha256=version or "",
                                require_attempt_change=version is None,
                            )
                        )
                    elif path.is_dir():
                        contracts.append(
                            CompletionContract(
                                contract_type=CompletionContractType.DIRECTORY_EXISTS,
                                path=str(relative),
                                expected_kind="directory",
                                require_attempt_change=True,
                            )
                        )
                    else:
                        contracts.append(
                            CompletionContract(
                                contract_type=CompletionContractType.GIT_DIFF_PRESENT,
                                path=str(relative),
                            )
                        )
                evidence_task = self.taskboard.get_task(task_id)
                if evidence_task.evidence_requirements:
                    contracts.append(CompletionContract(contract_type=CompletionContractType.CUSTOM_VERIFIER,
                        verifier_name="repository_evidence_requirements", metadata={"task_id": task_id, "workspace_id": self.taskboard.store.workspace_id}))
                if not contracts:
                    contracts.append(
                        CompletionContract(
                            contract_type=CompletionContractType.STRUCTURED_RESULT_VALID,
                            metadata={
                                "required_keys": ["lane_state", "verification_evidence_present"],
                                "expected_values": {
                                    "lane_state": "completed",
                                    "verification_evidence_present": True,
                                },
                            },
                        )
                    )
                try:
                    self.execution_supervisor.set_completion_contract(
                        task_id,
                        attempt_id=execution.supervisor_attempt_id,
                        lease_token=execution.supervisor_lease_token,
                        contracts=contracts,
                    )
                    supervised = self.execution_supervisor.submit_result(
                        task_id,
                        attempt_id=execution.supervisor_attempt_id,
                        lease_token=execution.supervisor_lease_token,
                        payload={
                            "lane_state": "completed",
                            "changed_files": list(execution.changed_files),
                            "verification_evidence_present": bool(
                                execution.verification_state or execution.evidence
                            ),
                            "verification_state": dict(execution.verification_state),
                            "chat_result": dict(execution.verification_state.get("chat_result") or {}),
                            "evidence": list(execution.evidence),
                            "token_usage": accounted_input_tokens + accounted_output_tokens,
                            "actual_cost": accounted_actual_cost,
                        },
                        token_usage=accounted_input_tokens + accounted_output_tokens,
                        actual_cost=(accounted_actual_cost if execution.budget.actual_cost_known else None),
                        provider_metadata=effective_provider_metadata,
                    )
                except CompletionVerificationError as exc:
                    execution.error = str(exc)
                    state = LaneTaskState.VERIFYING
                except TaskDeadlineExceededError as exc:
                    execution.error = str(exc)
                    supervised = self.execution_supervisor.transition(
                        task_id, SupervisorState.FAILED, reason=execution.error,
                        attempt_id=execution.supervisor_attempt_id,
                    )
                    state = (LaneTaskState.CANCELLED if supervised.state == SupervisorState.CANCELLED
                             else LaneTaskState.TIMED_OUT)
                except BudgetExceededError as exc:
                    # submit_result has already projected the durable task to its
                    # authoritative terminal budget state. Do not replace it with
                    # a second terminal transition to FAILED.
                    execution.error = str(exc)
                    if execution.verification_state.get("chat_result", {}).get("status") == "completed":
                        state = LaneTaskState.COMPLETED
                    else:
                        state = LaneTaskState.BUDGET_EXHAUSTED
                except ExecutionSupervisorError as exc:
                    execution.error = str(exc)
                    supervised = self.execution_supervisor.store.get_task(task_id)
                    state = (
                        LaneTaskState.BUDGET_EXHAUSTED
                        if supervised.state == SupervisorState.BUDGET_EXHAUSTED
                        else LaneTaskState.FAILED
                    )
                    if supervised.state not in {
                        SupervisorState.FAILED,
                        SupervisorState.CANCELLED,
                        SupervisorState.COMPLETED,
                        SupervisorState.COMPLETED_PENDING_VERIFICATION,
                        SupervisorState.BUDGET_EXHAUSTED,
                    }:
                        self.execution_supervisor.transition(
                            task_id,
                            SupervisorState.FAILED,
                            reason=f"lane completion supervision failed: {exc}",
                        )
                else:
                    if supervised.state == SupervisorState.COMPLETED_PENDING_VERIFICATION:
                        try:
                            self.execution_supervisor.verify_completion(task_id)
                            supervised = self.execution_supervisor.store.get_task(task_id)
                        except Exception as exc:
                            self.execution_supervisor.transition(
                                task_id, SupervisorState.FAILED, reason=f"Verification failed: {exc}"
                            )
                            supervised = self.execution_supervisor.store.get_task(task_id)

                    verified = supervised.state == SupervisorState.COMPLETED
                    state = (
                        LaneTaskState.COMPLETED if verified
                        else LaneTaskState.PENDING_BUDGET_DECISION
                        if supervised.state is SupervisorState.PENDING_BUDGET_DECISION
                        else LaneTaskState.VERIFYING
                    )
                    if not verified:
                        if state is LaneTaskState.PENDING_BUDGET_DECISION:
                            execution.error = "A validated model budget-overrun decision is required before finalization."
                        else:
                            manifest = self.execution_supervisor.store.artifact_manifest(task_id) or {}
                            execution.error = _completion_verification_failure(manifest, execution, supervised)
        elif state == LaneTaskState.CANCELLED:
            self.execution_supervisor.cancel(task_id, reason=error or "lane execution cancelled")
        elif state == LaneTaskState.BUDGET_EXHAUSTED:
            supervised = self.execution_supervisor.store.get_task(task_id)
            if supervised.state not in {
                SupervisorState.BUDGET_EXHAUSTED,
                SupervisorState.COMPLETED,
                SupervisorState.CANCELLED,
            }:
                self.execution_supervisor.transition(
                    task_id,
                    SupervisorState.BUDGET_EXHAUSTED,
                    reason=error or "canonical execution budget exhausted",
                )
        else:
            if effective_provider_metadata is not None:
                self.execution_supervisor.record_terminal_result(
                    task_id,
                    state=ExecutionState.FAILED,
                    reason=error or f"lane execution ended as {state.value}",
                    provider_metadata=effective_provider_metadata,
                )
            supervised = self.execution_supervisor.store.get_task(task_id)
            if state is LaneTaskState.TIMED_OUT and supervised.state is SupervisorState.CANCELLED:
                state = LaneTaskState.CANCELLED
            elif supervised.state not in {SupervisorState.FAILED, SupervisorState.CANCELLED}:
                self.execution_supervisor.transition(
                    task_id,
                    SupervisorState.FAILED,
                    reason=error or f"lane execution ended as {state.value}",
                )
        execution.supervisor_lease_token = ""
        with self._condition:
            execution.state = state
            mapped_status = {
                LaneTaskState.COMPLETED: TaskStatus.DONE,
                LaneTaskState.VERIFYING: TaskStatus.NEEDS_REVIEW,
                LaneTaskState.CANCELLED: TaskStatus.CANCELLED,
                LaneTaskState.PENDING_BUDGET_DECISION: TaskStatus.NEEDS_REVIEW,
                LaneTaskState.BUDGET_EXHAUSTED: TaskStatus.BLOCKED,
            }.get(state, TaskStatus.FAILED)
            reason = error or execution.error or f"lane execution ended as {state.value}"
            if mapped_status == TaskStatus.DONE:
                supervised = self.execution_supervisor.store.get_task(task_id)
                manifest = self.execution_supervisor.store.artifact_manifest(task_id) or {}
                self.taskboard.project_supervisor_completion(
                    execution.taskboard_task_id,
                    supervisor_task=supervised,
                    verification_evidence={
                        "result_id": supervised.result_id,
                        "verification": manifest.get("verification"),
                        "artefacts": manifest.get("artefacts", []),
                    },
                )
            else:
                self.taskboard.update_status(
                    execution.taskboard_task_id,
                    mapped_status,
                    reason=reason if mapped_status in {TaskStatus.FAILED, TaskStatus.BLOCKED} else None,
                )
            self._persist_locked()
        self._stop_supervisor_heartbeats(task_id)
        self.lock_manager.release_task(task_id)
        if state is LaneTaskState.PENDING_BUDGET_DECISION:
            # The result is durable and valid, but requires its separate
            # finalization decision. Never publish it as a lane failure: a
            # later accepted decision would otherwise leave the UI showing a
            # false execution error beside a successful response.
            event = "budget.overrun.decision.required"
            event_status = "waiting"
        else:
            event = {
                LaneTaskState.COMPLETED: "lane.completed", LaneTaskState.CANCELLED: "lane.cancelled",
                LaneTaskState.BUDGET_EXHAUSTED: "lane.budget_exhausted",
            }.get(state, "lane.failed" if state != LaneTaskState.VERIFYING else "verification.failed")
            event_status = "success" if verified else "error"
        self.emit(event, task_id=task_id, lane_id=execution.owning_lane, status=event_status)
        self.emit("resource.released", task_id=task_id, lane_id=execution.owning_lane)
        with self._condition:
            self._condition.notify_all()
        return execution

    def get_verified_execution_result(
        self, execution_id: str
    ) -> VerifiedExecutionResultLookup:
        """Authoritative retrieval of verified results or terminal outcomes from escrow."""
        return self.execution_supervisor.get_verified_execution_result(execution_id)

    def synchronize_usage(
        self,
        task_id: str,
        *,
        consumed_input_tokens: int = 0,
        consumed_output_tokens: int = 0,
        actual_cost: float | None = None,
        accounting_reservation_ids: Sequence[str] = (),
    ) -> LaneExecution:
        """Persist cumulative provider usage without double-counting a later finish."""
        with self._condition:
            execution = self._executions[task_id]
            input_delta = max(
                0,
                int(consumed_input_tokens)
                - execution.budget.consumed_input_tokens,
            )
            output_delta = max(
                0,
                int(consumed_output_tokens)
                - execution.budget.consumed_output_tokens,
            )
            cost_delta = max(0.0, float(actual_cost or 0.0) - execution.budget.actual_cost)
            execution.budget.consumed_input_tokens += input_delta
            execution.budget.consumed_output_tokens += output_delta
            execution.budget.turn_consumed_tokens += input_delta + output_delta
            execution.budget.turn_reserved_tokens = max(0, execution.budget.turn_reserved_tokens - (input_delta + output_delta))
            execution.budget.actual_cost += cost_delta
            execution.budget.actual_cost_known = actual_cost is not None
            for reservation_id in accounting_reservation_ids:
                if reservation_id not in execution.accounting_reservation_ids:
                    execution.accounting_reservation_ids.append(reservation_id)
            if execution.parent_task_id and execution.parent_task_id in self._executions:
                parent = self._executions[execution.parent_task_id]
                parent_had_usage = parent.budget.consumed_tokens > 0
                parent.budget.consumed_input_tokens += input_delta
                parent.budget.consumed_output_tokens += output_delta
                parent.budget.turn_consumed_tokens += input_delta + output_delta
                parent.budget.turn_reserved_tokens = max(
                    0, parent.budget.turn_reserved_tokens - (input_delta + output_delta)
                )
                parent.budget.actual_cost += cost_delta
                parent.budget.actual_cost_known = (
                    (not parent_had_usage or parent.budget.actual_cost_known)
                    and actual_cost is not None
                )
                parent.updated_at = _iso()
            execution.updated_at = _iso()
            self._persist_locked()
            if accounting_reservation_ids:
                self.execution_supervisor.record_accounting_reservations(
                    task_id, accounting_reservation_ids
                )
            return execution

    def recalculate_budget(
        self,
        task_id: str,
        *,
        forecast_input_tokens: int,
        forecast_output_tokens: int,
        forecast_cost: float | None,
        accounting_reservation_id: str = "",
        reason: str = "provider-call forecast",
        advisory_tokens: bool = False,
    ) -> LaneExecution:
        """Atomically grow a reservation only when every immutable cap admits it.

        When the task has an active parent, the parent (and active ancestors)
        reserved envelope is expanded first so child growth adds into the parent
        budget instead of failing with "recalculated child budget exceeds the
        parent remaining budget". Terminal parents do not constrain children.
        """
        with self._condition:
            execution = self._executions[task_id]
            if execution.state not in ACTIVE_LANE_STATES:
                raise LaneBudgetError("task is not eligible for budget recalculation")
            budget = execution.budget
            next_input = max(budget.reserved_input_tokens, budget.consumed_input_tokens + max(0, int(forecast_input_tokens)))
            next_output = max(budget.reserved_output_tokens, budget.consumed_output_tokens + max(0, int(forecast_output_tokens)))
            next_total = next_input + next_output
            next_cost = max(budget.estimated_cost, budget.actual_cost + max(0.0, float(forecast_cost or 0.0)))
            contract = self.contracts[execution.owning_lane]
            if contract.token_budget is not None and next_total > contract.token_budget:
                raise LaneBudgetError("recalculated budget exceeds the lane token limit")
            if contract.cost_budget is not None and (forecast_cost is None or next_cost > contract.cost_budget):
                raise LaneBudgetError("recalculated budget exceeds the lane cost limit")
            active = [item for item in self._executions.values() if item.state in ACTIVE_LANE_STATES and item.task_id != task_id]
            if self.session_token_budget is not None and sum(item.budget.reserved_tokens for item in active if item.session_id == execution.session_id) + next_total > self.session_token_budget:
                raise LaneBudgetError("recalculated budget exceeds the session token limit")
            if self.global_token_budget is not None and sum(item.budget.reserved_tokens for item in active) + next_total > self.global_token_budget:
                raise LaneBudgetError("recalculated budget exceeds the global token limit")

            delta_total = next_total - budget.reserved_tokens
            if not advisory_tokens and delta_total > 0 and budget.turn_budget_tokens > 0:
                if budget.turn_consumed_tokens + budget.turn_reserved_tokens + delta_total > budget.turn_budget_tokens:
                    raise LaneBudgetError("recalculated budget exceeds the turn token limit")

            if execution.parent_task_id and execution.parent_task_id in self._executions:
                parent = self._executions[execution.parent_task_id]
                if parent.state not in {
                    LaneTaskState.COMPLETED,
                    LaneTaskState.VERIFYING,
                    LaneTaskState.FAILED,
                    LaneTaskState.CANCELLED,
                }:
                    self._ensure_parent_envelope_for_child_locked(
                        child_task_id=task_id,
                        parent_task_id=execution.parent_task_id,
                        required_child_tokens=next_total,
                        child_estimated_cost=forecast_cost,
                        reason="parent envelope for child recalculation",
                    )
            if not advisory_tokens and next_total <= budget.reserved_tokens and next_cost <= budget.estimated_cost:
                return execution
            previous_total = budget.reserved_tokens
            try:
                self.execution_supervisor.revise_budget(
                    task_id,
                    token_budget=next_total,
                    estimated_cost=(next_cost if forecast_cost is not None else None),
                    reason=reason,
                    advisory_token_forecast=advisory_tokens,
                    evidence={
                        "forecast_input_tokens": max(0, int(forecast_input_tokens)),
                        "forecast_output_tokens": max(0, int(forecast_output_tokens)),
                        "forecast_cost": forecast_cost,
                        "accounting_reservation_id": accounting_reservation_id,
                    },
                )
                if advisory_tokens and execution.parent_task_id in self._executions:
                    parent = self._executions[execution.parent_task_id]
                    if parent.workflow_coordinator and parent.owning_lane is LaneId.CODING:
                        record = self.execution_supervisor.get_task(parent.task_id)
                        if not record.advisory_token_forecast:
                            self.execution_supervisor.revise_budget(
                                parent.task_id, token_budget=record.token_budget or 0,
                                estimated_cost=record.estimated_cost if record.estimated_cost_known else None,
                                reason=reason, evidence={"child_task_id": task_id}, advisory_token_forecast=True,
                            )
            except BudgetExceededError as exc:
                raise LaneBudgetError(str(exc)) from exc
            budget.reserved_input_tokens = next_input
            budget.reserved_output_tokens = next_output
            if delta_total > 0:
                budget.turn_reserved_tokens += delta_total
            budget.estimated_cost = next_cost
            budget.estimated_cost_known = forecast_cost is not None
            budget.revisions.append({
                "reason": reason,
                "previous_reserved_tokens": previous_total,
                "revised_reserved_tokens": next_total,
                "forecast_input_tokens": max(0, int(forecast_input_tokens)),
                "forecast_output_tokens": max(0, int(forecast_output_tokens)),
                "forecast_cost": forecast_cost,
                "accounting_reservation_id": accounting_reservation_id,
                "at": _iso(),
            })
            execution.updated_at = _iso()
            self._persist_locked()
            self.emit("budget.recalculated", task_id=task_id, lane_id=execution.owning_lane, budget=asdict(budget))
            return execution

    def _ensure_parent_envelope_for_child_locked(
        self,
        *,
        child_task_id: str | None,
        parent_task_id: str,
        required_child_tokens: int,
        child_estimated_cost: float | None = None,
        reason: str = "parent envelope for child budget",
    ) -> None:
        """Grow parent (and active ancestors) so required_child_tokens fits.

        ``required_child_tokens`` is the full post-change total for the target
        child. Active siblings keep their current reservations; the revising
        child (when provided) is excluded so its previous reservation is not
        double-counted. Terminal parents are not expanded and do not block.

        Must be called while holding ``self._condition``.
        """
        parent_id: str | None = parent_task_id
        revising_id = str(child_task_id or "")
        required = max(0, int(required_child_tokens))
        cost = child_estimated_cost
        seen: set[str] = set()

        while parent_id and parent_id in self._executions and parent_id not in seen:
            seen.add(parent_id)
            parent = self._executions[parent_id]
            if parent.state in {
                LaneTaskState.COMPLETED,
                LaneTaskState.VERIFYING,
                LaneTaskState.FAILED,
                LaneTaskState.CANCELLED,
            }:
                # Terminal parents do not constrain live children (matches reserve).
                return

            sibling_reserved = sum(
                item.budget.reserved_tokens
                for item in self._executions.values()
                if item.parent_task_id == parent_id
                and item.state in ACTIVE_LANE_STATES
                and item.task_id != revising_id
            )
            needed_total = (
                parent.budget.consumed_tokens
                + sibling_reserved
                + required
            )
            if needed_total <= parent.budget.reserved_tokens:
                return

            # Expand ancestors first so the parent's new total still fits.
            grandparent_id = parent.parent_task_id
            if grandparent_id and grandparent_id in self._executions:
                grandparent = self._executions[grandparent_id]
                if grandparent.state not in {
                    LaneTaskState.COMPLETED,
                    LaneTaskState.VERIFYING,
                    LaneTaskState.FAILED,
                    LaneTaskState.CANCELLED,
                }:
                    self._ensure_parent_envelope_for_child_locked(
                        child_task_id=parent_id,
                        parent_task_id=grandparent_id,
                        required_child_tokens=needed_total,
                        child_estimated_cost=cost,
                        reason=reason,
                    )

            self._grow_execution_reservation_locked(
                parent_id,
                target_total_tokens=needed_total,
                additional_cost=cost,
                reason=reason,
                evidence={
                    "for_child_task_id": revising_id or "",
                    "required_child_tokens": required,
                },
            )
            return

    def _grow_execution_reservation_locked(
        self,
        task_id: str,
        *,
        target_total_tokens: int,
        additional_cost: float | None,
        reason: str,
        evidence: Mapping[str, Any] | None = None,
    ) -> None:
        """Increase one execution's reserved tokens/cost under lane/session/global caps.

        Must be called while holding ``self._condition``.
        """
        execution = self._executions[task_id]
        budget = execution.budget
        target = max(
            0,
            int(target_total_tokens),
            budget.reserved_tokens,
            budget.consumed_tokens,
        )
        current_output = max(
            budget.reserved_output_tokens,
            budget.consumed_output_tokens,
        )
        target_input = max(budget.reserved_input_tokens, target - current_output)
        if target_input + current_output < target:
            current_output = target - target_input
        next_total = target_input + current_output
        next_cost = budget.estimated_cost
        cost_known = budget.estimated_cost_known
        if additional_cost is not None or budget.estimated_cost_known:
            next_cost = max(
                0.0,
                float(budget.estimated_cost)
                + max(0.0, float(additional_cost or 0.0)),
            )
            cost_known = additional_cost is not None or budget.estimated_cost_known
        if next_total <= budget.reserved_tokens and (
            additional_cost is None or next_cost <= budget.estimated_cost
        ):
            return

        contract = self.contracts[execution.owning_lane]
        if contract.token_budget is not None and next_total > contract.token_budget:
            raise LaneBudgetError(
                "parent envelope expansion exceeds the lane token limit"
            )
        if contract.cost_budget is not None and (
            not cost_known or next_cost > contract.cost_budget
        ):
            raise LaneBudgetError(
                "parent envelope expansion exceeds the lane cost limit"
            )
        active = [
            item
            for item in self._executions.values()
            if item.state in ACTIVE_LANE_STATES and item.task_id != task_id
        ]
        if self.session_token_budget is not None and (
            sum(
                item.budget.reserved_tokens
                for item in active
                if item.session_id == execution.session_id
            )
            + next_total
            > self.session_token_budget
        ):
            raise LaneBudgetError(
                "parent envelope expansion exceeds the session token limit"
            )
        if self.global_token_budget is not None and (
            sum(item.budget.reserved_tokens for item in active) + next_total
            > self.global_token_budget
        ):
            raise LaneBudgetError(
                "parent envelope expansion exceeds the global token limit"
            )

        previous_total = budget.reserved_tokens
        try:
            self.execution_supervisor.revise_budget(
                task_id,
                token_budget=next_total,
                estimated_cost=(next_cost if cost_known else None),
                reason=reason,
                evidence=dict(evidence or {}),
            )
        except BudgetExceededError as exc:
            raise LaneBudgetError(str(exc)) from exc

        budget.reserved_input_tokens = target_input
        budget.reserved_output_tokens = current_output
        budget.estimated_cost = next_cost
        budget.estimated_cost_known = cost_known
        budget.revisions.append(
            {
                "reason": reason,
                "previous_reserved_tokens": previous_total,
                "revised_reserved_tokens": next_total,
                "forecast_input_tokens": max(
                    0, target_input - budget.consumed_input_tokens
                ),
                "forecast_output_tokens": max(
                    0, current_output - budget.consumed_output_tokens
                ),
                "forecast_cost": (next_cost if cost_known else None),
                "accounting_reservation_id": "",
                "at": _iso(),
                **{
                    key: value
                    for key, value in dict(evidence or {}).items()
                    if key
                    not in {
                        "reason",
                        "previous_reserved_tokens",
                        "revised_reserved_tokens",
                        "forecast_input_tokens",
                        "forecast_output_tokens",
                        "forecast_cost",
                        "accounting_reservation_id",
                        "at",
                    }
                },
            }
        )
        execution.updated_at = _iso()
        self.emit(
            "budget.recalculated",
            task_id=task_id,
            lane_id=execution.owning_lane,
            reserved_tokens=budget.reserved_tokens,
            estimated_cost=budget.estimated_cost,
            reason=reason,
        )
        return execution

    def reset_turn_accounting(self, task_id: str, allocated_tokens: int) -> LaneExecution:
        with self._condition:
            execution = self._executions[task_id]
            execution.budget.start_new_turn(allocated_tokens)
            execution.updated_at = _iso()
            self._persist_locked()
        self.emit(
            "budget.turn_reset",
            task_id=task_id,
            lane_id=execution.owning_lane,
            allocated_tokens=allocated_tokens,
        )
        return execution

    def suspend_for_batch(self, task_id: str, *, operation_id: str, expires_at: datetime) -> LaneExecution:
        """Release lane resources and the attempt while the provider owns the wait."""
        active = self.inspect_task(task_id)
        self.execution_supervisor.suspend_for_batch(task_id, operation_id=operation_id, expires_at=expires_at,
            attempt_id=active.supervisor_attempt_id, lease_token=active.supervisor_lease_token)
        execution = self.transition(task_id, LaneTaskState.WAITING, reason="waiting_for_batch")
        self._stop_supervisor_heartbeats(task_id)
        self.lock_manager.release_task(task_id)
        with self._condition:
            execution.supervisor_attempt_id = execution.supervisor_lease_token = ""
            self._persist_locked()
        task = self.taskboard.get_task(execution.taskboard_task_id)
        task.waiting_kind, task.waiting_reason = "external_dependency", "waiting_for_batch"
        task.wake_up_source, task.wake_up_reference = "openai_batch", operation_id
        self.taskboard.save()
        return execution

    def transition(
        self,
        task_id: str,
        state: LaneTaskState,
        *,
        reason: str = "",
        progress_summary: str = "",
    ) -> LaneExecution:
        """Apply one validated live-control transition to authoritative state."""

        with self._condition:
            execution = self._executions[task_id]
            if state == execution.state:
                return execution
            if state not in _CONTROL_TRANSITIONS.get(execution.state, frozenset()):
                raise LaneCoordinatorError(
                    f"Invalid task-state transition: {execution.state.value} -> {state.value}"
                )
            previous = execution.state
            if state in {
                LaneTaskState.WAITING,
                LaneTaskState.BLOCKED,
                LaneTaskState.PAUSED,
            }:
                supervised = self.execution_supervisor.store.get_task(task_id)
                if supervised.state in {SupervisorState.LEASED, SupervisorState.RUNNING}:
                    self.execution_supervisor.transition(
                        task_id,
                        SupervisorState.WAITING,
                        reason=reason,
                    )
            elif (
                state == LaneTaskState.RUNNING
                and execution.supervisor_attempt_id
                and execution.supervisor_lease_token
            ):
                self.execution_supervisor.resume_running(
                    task_id,
                    attempt_id=execution.supervisor_attempt_id,
                    lease_token=execution.supervisor_lease_token,
                )
            execution.state = state
            execution.updated_at = _iso()
            if reason:
                execution.error = reason
            if progress_summary:
                execution.progress_summary = progress_summary
            execution.lane_history.append({
                "lane_id": execution.owning_lane.value,
                "state": state.value,
                "previous_state": previous.value,
                "reason": reason,
                "at": execution.updated_at,
            })
            task = self.taskboard.get_task(execution.taskboard_task_id)
            mapped_task_status = {
                LaneTaskState.QUEUED: TaskStatus.QUEUED,
                LaneTaskState.RUNNING: TaskStatus.IN_PROGRESS,
                LaneTaskState.WAITING: TaskStatus.WAITING_FOR_TOOLS,
                LaneTaskState.BLOCKED: TaskStatus.BLOCKED,
                LaneTaskState.CANCELLED: TaskStatus.CANCELLED,
            }.get(state)
            if mapped_task_status is not None and task.status != mapped_task_status:
                self.taskboard.update_status(
                    execution.taskboard_task_id,
                    mapped_task_status,
                    reason=reason if mapped_task_status == TaskStatus.BLOCKED else None,
                )
            self._persist_locked()
        if state in _CONTROL_TERMINAL_STATES or state in {LaneTaskState.PAUSED, LaneTaskState.BLOCKED}:
            self._stop_supervisor_heartbeats(task_id)
            self.lock_manager.release_task(task_id)
        self.emit(
            f"task.{state.value}",
            task_id=task_id,
            lane_id=execution.owning_lane,
            previous_state=previous.value,
            reason=reason,
        )
        with self._condition:
            self._condition.notify_all()
        return execution

    def list_tasks(self, *, active_only: bool = False, session_id: str = "") -> tuple[LaneExecution, ...]:
        with self._condition:
            rows = tuple(
                execution for execution in self._executions.values()
                if (not active_only or execution.state not in _CONTROL_TERMINAL_STATES)
                and (not session_id or execution.session_id == session_id)
            )
        return tuple(sorted(rows, key=lambda item: (PRIORITY_ORDER[item.priority], item.created_at, item.task_id)))

    def inspect_task(self, task_id: str) -> LaneExecution:
        try:
            return self._executions[task_id]
        except KeyError as exc:
            raise LaneCoordinatorError(f"Unknown gateway task: {task_id}") from exc

    def scheduling_diagnostics(self, task_id: str) -> dict[str, Any]:
        """Return a read-only explanation of one task's scheduler state.

        A task can exist on the TaskBoard while its caller is blocked in
        ``reserve``.  Before this diagnostic existed, that pre-reservation
        interval had neither a lane execution nor a worker/queue-job identity,
        making it indistinguishable from a stalled QueueManager job.
        """
        with self._condition:
            execution = self._executions.get(task_id)
            waiter = next(
                (
                    item
                    for item in self._waiters
                    if str(item.get("task_id") or "") == task_id
                ),
                None,
            )
            task = self.taskboard.tasks.get(task_id)
            lane_value = (
                execution.owning_lane.value
                if execution is not None
                else str((waiter or {}).get("lane_id") or getattr(task, "owning_lane", ""))
            )
            try:
                lane_id = LaneId(lane_value)
            except ValueError:
                lane_id = None
            model = (
                execution.model
                if execution is not None
                else str((waiter or {}).get("model") or "")
            )
            active = self._active_capacity_executions()
            ordered_waiters = self._ordered_waiters_locked()
            queue_position = (
                next(
                    (
                        index
                        for index, item in enumerate(ordered_waiters, start=1)
                        if item.get("waiter_id") == (waiter or {}).get("waiter_id")
                    ),
                    None,
                )
                if waiter is not None
                else None
            )
            lane_active = [item for item in active if lane_id is not None and item.owning_lane == lane_id]
            global_blocked = len(active) >= self.global_worker_limit
            lane_blocked = bool(lane_id and len(lane_active) >= self.contracts[lane_id].max_concurrent_jobs)
            provider_limit = self.provider_limits.get(model)
            provider_active = [item for item in active if model and item.model == model]
            provider_blocked = bool(provider_limit is not None and len(provider_active) >= provider_limit)
            blockers = (
                active
                if global_blocked
                else lane_active
                if lane_blocked
                else provider_active
                if provider_blocked
                else []
            )
            lifecycle = {
                "transition_order": ["queued", "scheduled", "assigned", "running"],
                "queued": bool(waiter is not None or (execution and execution.state is LaneTaskState.QUEUED)),
                "scheduled": execution is not None,
                "assigned": bool(
                    (execution and execution.worker_id)
                    or getattr(
                        self.execution_supervisor.store.get_task_or_none(task_id),
                        "assigned_worker",
                        "",
                    )
                ),
                "running": bool(execution and execution.state is LaneTaskState.RUNNING),
            }
            if waiter is not None:
                state = "waiting_for_capacity"
                reason = "capacity"
            elif execution is None:
                state = "not_registered_with_lane_scheduler"
                reason = "no_lane_execution_or_capacity_waiter"
            elif execution.state is LaneTaskState.QUEUED:
                state = "scheduled_waiting_for_start"
                reason = "lane_start_not_called"
            elif execution.worker_id:
                state = "assigned" if execution.state is not LaneTaskState.RUNNING else "running"
                reason = ""
            else:
                state = execution.state.value
                reason = ""
            breakdown = dict(execution.duration_breakdown) if execution is not None else {}
            if not breakdown and execution is not None:
                breakdown = compute_duration_breakdown(
                    task_created_at=execution.task_created_at or execution.created_at,
                    scheduled_at=execution.scheduled_at,
                    worker_claimed_at=execution.worker_claimed_at,
                    provider_started_at=execution.provider_started_at,
                    provider_completed_at=execution.provider_completed_at,
                    task_completed_at=execution.task_completed_at,
                )
            contract = self.contracts[lane_id] if lane_id is not None else None
            return {
                "scheduler_state": state,
                "scheduler_reason": reason,
                "queue_position": queue_position,
                "blocking_task_ids": [item.task_id for item in blockers if item.task_id != task_id],
                "timestamps": {
                    "task_created_at": execution.task_created_at if execution else (waiter.get("created_at") if isinstance(waiter, dict) else None),
                    "scheduled_at": execution.scheduled_at if execution else None,
                    "worker_claimed_at": execution.worker_claimed_at if execution else None,
                    "provider_started_at": execution.provider_started_at if execution else None,
                    "provider_completed_at": execution.provider_completed_at if execution else None,
                    "task_completed_at": execution.task_completed_at if execution else None,
                },
                "durations_ms": {
                    "queue_delay_ms": breakdown.get("queue_delay_ms", 0),
                    "worker_acquisition_delay_ms": breakdown.get("worker_acquisition_delay_ms", 0),
                    "provider_startup_delay_ms": breakdown.get("provider_startup_delay_ms", 0),
                    "provider_execution_time_ms": breakdown.get("provider_execution_time_ms", 0),
                    "finalization_time_ms": breakdown.get("finalization_time_ms", 0),
                    "total_task_duration_ms": breakdown.get("total_task_duration_ms", 0),
                },
                "timing_breakdown": breakdown,
                "owning_lane": {
                    "id": lane_id.value if lane_id is not None else "",
                    "active_jobs": len(lane_active),
                    "max_concurrent_jobs": contract.max_concurrent_jobs if contract else None,
                    "queued_waiters": sum(
                        1
                        for item in self._waiters
                        if lane_id is not None and item.get("lane_id") == lane_id.value
                    ),
                },
                "worker_availability": {
                    "global_limit": self.global_worker_limit,
                    "global_active": len(active),
                    "global_available_slots": max(0, self.global_worker_limit - len(active)),
                    "lane_available_slots": (
                        max(0, contract.max_concurrent_jobs - len(lane_active))
                        if contract
                        else None
                    ),
                    "provider_limit": provider_limit,
                    "provider_active": len(provider_active),
                    "provider_available_slots": (
                        max(0, provider_limit - len(provider_active))
                        if provider_limit is not None
                        else None
                    ),
                    "assigned_worker_id": (
                        execution.worker_id
                        if execution is not None
                        else getattr(
                            self.execution_supervisor.store.get_task_or_none(task_id),
                            "assigned_worker",
                            "",
                        )
                    ),
                },
                "queue_manager": {
                    "queue_job_ids": list(getattr(task, "queue_job_ids", [])),
                    "executed_by_worker_agent_id": getattr(task, "executed_by_worker_agent_id", None),
                    "reason_no_queue_job": (
                        "no QueueManager tool-work request was created; lane and tool-worker lifecycles are separate"
                        if not getattr(task, "queue_job_ids", [])
                        else ""
                    ),
                },
                "lifecycle": lifecycle,
            }

    _RETRYABLE_LANE_STATES = frozenset(
        {
            LaneTaskState.FAILED,
            LaneTaskState.INTERRUPTED,
            LaneTaskState.TIMED_OUT,
            LaneTaskState.BUDGET_EXHAUSTED,
            LaneTaskState.REJECTED,
            # Multi-task roots often finish as BLOCKED when children fail or wait;
            # a validated same-task recovery decision may requeue them.
            LaneTaskState.BLOCKED,
            # mark_blocked / pause leave the durable supervisor in WAITING; after
            # rehydration the lane projection is WAITING/PAUSED and must still be
            # recoverable under a validated same-task decision.
            LaneTaskState.WAITING,
            LaneTaskState.PAUSED,
            LaneTaskState.VERIFYING,
            LaneTaskState.PENDING_BUDGET_DECISION,
        }
    )

    def _lane_state_for_supervisor(self, state: SupervisorState) -> LaneTaskState:
        return {
            SupervisorState.FAILED: LaneTaskState.FAILED,
            SupervisorState.CANCELLED: LaneTaskState.CANCELLED,
            SupervisorState.BUDGET_EXHAUSTED: LaneTaskState.BUDGET_EXHAUSTED,
            SupervisorState.RECOVERY_REVIEW_REQUIRED: LaneTaskState.BLOCKED,
            SupervisorState.COMPLETED: LaneTaskState.COMPLETED,
            SupervisorState.RETRY_SCHEDULED: LaneTaskState.QUEUED,
            SupervisorState.REPLANNING: LaneTaskState.QUEUED,
            SupervisorState.QUEUED: LaneTaskState.QUEUED,
            SupervisorState.WAITING: LaneTaskState.WAITING,
            SupervisorState.RUNNING: LaneTaskState.INTERRUPTED,
            SupervisorState.LEASED: LaneTaskState.INTERRUPTED,
            SupervisorState.CHECKPOINTING: LaneTaskState.INTERRUPTED,
            SupervisorState.CANCELLING: LaneTaskState.CANCELLING,
            SupervisorState.PENDING_BUDGET_DECISION: LaneTaskState.PENDING_BUDGET_DECISION,
            SupervisorState.COMPLETED_PENDING_VERIFICATION: LaneTaskState.VERIFYING,
            SupervisorState.CREATED: LaneTaskState.FAILED,
        }.get(state, LaneTaskState.FAILED)

    def project_active_controller(self, task_id: str, *, lane_id: LaneId) -> LaneExecution:
        """Expose an already leased Autonomous Loop without creating another execution."""
        from mana_agent.services.activity_context import current_activity_context
        context = current_activity_context()
        if context is None or context.task_id != task_id or context.supervisor is not self.execution_supervisor:
            raise PermissionError("Controller projection requires its existing admitted attempt")
        if lane_id not in {LaneId.CODING, LaneId.RESEARCH}:
            raise PermissionError("A repository controller needs a repository coordination lane")
        with context.publication(), self._condition:
            durable = self.execution_supervisor.get_task(task_id)
            if not durable.workflow_coordinator:
                self.execution_supervisor.store.update_task(task_id,
                    lambda record: setattr(record, "workflow_coordinator", True))
            existing = self._executions.get(task_id)
            if existing is not None:
                if not existing.workflow_coordinator:
                    raise PermissionError("An executing specialist cannot become a controller")
                existing.state = LaneTaskState.RUNNING
                existing.supervisor_attempt_id = context.attempt_id
                existing.supervisor_lease_token = context.lease_token
                self._persist_locked()
                return existing
            task = self.taskboard.get_task(task_id)
            execution = LaneExecution(task_id=task_id, root_task_id=task.root_task_id,
                parent_task_id=task.parent_task_id, owning_lane=lane_id, state=LaneTaskState.RUNNING,
                normalized_intent=task.user_request, repository_id=task.primary_repository_id,
                workspace_id=task.workspace_id, session_id=task.session_id, taskboard_task_id=task_id,
                workflow_coordinator=True, routing_decision_id=durable.routing_decision_id,
                budget=LaneBudget(reserved_input_tokens=max(0, int(durable.token_budget or 0))),
                supervisor_attempt_id=context.attempt_id, supervisor_lease_token=context.lease_token)
            self._executions[task_id] = execution
            self._persist_locked()
            return execution

    def sync_controller_projection(self, task_id: str) -> None:
        """Mirror the existing supervisor lifecycle after its loop returns."""
        with self.execution_supervisor.store.locked(), self._condition:
            execution = self._executions.get(task_id)
            if execution is None or not execution.workflow_coordinator:
                return
            durable = self.execution_supervisor.get_task(task_id)
            execution.state = self._lane_state_for_supervisor(durable.state)
            execution.updated_at = _iso()
            if durable.state != SupervisorState.RUNNING:
                execution.supervisor_lease_token = ""
            self._persist_locked()
            self._condition.notify_all()

    def ensure_recoverable_execution(self, task_id: str, *, session_id: str | None = None) -> LaneExecution:
        """Return the lane projection, rehydrating it from the supervisor when needed.

        Recovery candidates are listed from the durable supervisor store. After a
        process restart, projection loss, or multi-task partial materialization,
        a durable task may exist without a live lane row. Validated recovery must
        not fail with an opaque unknown-task error when the supervisor record is
        present and recoverable.
        """
        durable = self.execution_supervisor.store.get_task_or_none(task_id)
        if durable is None:
            raise LaneCoordinatorError(f"Task {task_id} has no saved execution record for recovery")
        existing = self._executions.get(task_id)
        lane_token = (existing.owning_lane if existing is not None
                      else str(durable.assigned_agent or "").removeprefix("lane:"))
        if (session_id is not None and durable.workflow_coordinator and lane_token == LaneId.CODING
                and durable.session_id != session_id):
            raise PermissionError("Open the chat that owns this coding workflow to recover it")
        if existing is not None:
            return existing
        if durable.state in {
            SupervisorState.RUNNING,
            SupervisorState.LEASED,
            SupervisorState.CHECKPOINTING,
            SupervisorState.CANCELLING,
        }:
            raise LaneCoordinatorError(
                f"durable task {task_id} is still active in the supervisor and cannot "
                "be rehydrated for recovery yet"
            )
        try:
            lane_id = LaneId(lane_token) if lane_token else LaneId.RESEARCH
        except ValueError:
            lane_id = LaneId.RESEARCH
        execution = LaneExecution(
            task_id=task_id,
            root_task_id=str(durable.root_task_id or task_id),
            parent_task_id=durable.parent_task_id,
            owning_lane=lane_id,
            state=self._lane_state_for_supervisor(durable.state),
            normalized_intent=str(durable.normalized_intent or ""),
            repository_id=str(durable.repository_id or ""),
            workspace_id=str(durable.workspace_id or ""),
            session_id=str(durable.session_id or ""),
            target_files=list(durable.target_resources or []),
            priority=self.contracts[lane_id].default_priority,
            budget=LaneBudget(
                reserved_input_tokens=max(0, int(durable.token_budget or 0)),
                reserved_output_tokens=0,
                estimated_cost=float(durable.estimated_cost or 0.0),
                estimated_cost_known=bool(durable.estimated_cost_known),
                model_context_window=int(durable.model_context_window or 0),
                model_max_output_tokens=int(durable.model_max_output_tokens or 0),
                estimate_confidence=str(durable.token_estimate_confidence or ""),
                estimate_source=str(durable.token_estimate_source or ""),
            ),
            taskboard_task_id=task_id,
            model=str(durable.assigned_model or ""),
            provider=str(durable.runtime_provider or ""),
            routing_decision_id=str(durable.routing_decision_id or ""),
            task_type=str(durable.task_type or "single"),
            workflow_coordinator=durable.workflow_coordinator,
            checkpoint_id=str(durable.checkpoint_id or ""),
            error=str(durable.failure_reason or ""),
            trigger_turn_id=str(durable.trigger_turn_id or ""),
            relation_type=str(durable.relation_type or "independent"),
            previous_task_id=str(durable.previous_task_id or ""),
            lane_history=[
                {
                    "lane_id": lane_id.value,
                    "state": "rehydrated",
                    "at": _iso(),
                    "reason": "rehydrated from durable supervisor for recovery",
                }
            ],
        )
        with self._condition:
            # Another recovery path may have projected the same task.
            existing = self._executions.get(task_id)
            if existing is not None:
                return existing
            self._executions[task_id] = execution
            self._persist_locked()
        self.emit(
            "lane.rehydrated",
            task_id=task_id,
            lane_id=lane_id,
            reason="supervisor projection restored for recovery",
        )
        return execution

    def validate_checkpoint_resume(
        self,
        task: Any,
        checkpoint: CheckpointRecord | str | None = None,
        *,
        workspace_id: str = "",
        repository_id: str = "",
        allow_explicit_retry_seed: bool = False,
    ) -> CheckpointResumeEligibility:
        """Authoritative checkpoint resumability validation."""
        return self.execution_supervisor.validate_checkpoint_resume(
            task,
            checkpoint,
            workspace_id=workspace_id or self.taskboard.store.workspace_id,
            repository_id=repository_id or self.taskboard.store.repository_id,
            allow_explicit_retry_seed=allow_explicit_retry_seed,
        )

    def prepare_supervised_retry(self, task_id: str, *, session_id: str) -> LaneExecution:
        """Refresh the lane projection for a retry already admitted by the supervisor."""
        execution = self.ensure_recoverable_execution(task_id, session_id=session_id)
        durable = self.execution_supervisor.get_task(task_id)
        if (durable.session_id != session_id or durable.state not in {SupervisorState.QUEUED, SupervisorState.RETRY_SCHEDULED}
                or durable.lease_token):
            raise LaneCoordinatorError("The supervisor has no unleased retry for this assignment")
        if durable.checkpoint_id:
            eligibility = self.execution_supervisor.validate_checkpoint_resume(
                task_id, durable.checkpoint_id, allow_explicit_retry_seed=True,
            )
            if not eligibility.resumable:
                raise LaneCoordinatorError(f"Checkpoint recovery validation failed: {eligibility.reason}")
        self._stop_supervisor_heartbeats(task_id)
        self.lock_manager.release_task(task_id)
        with self._condition:
            execution.state = LaneTaskState.QUEUED
            execution.supervisor_attempt_id = ""
            execution.supervisor_lease_token = ""
            execution.worker_id = ""
            execution.updated_at = _iso()
            self._persist_locked()
        return execution

    def resume_checkpoint(
        self,
        task_id: str,
        *,
        decision: RecoveryDecision,
        session_id: str,
    ) -> LaneReservation:
        """Requeue the exact checkpoint selected by a validated model decision."""
        execution = self.ensure_recoverable_execution(task_id, session_id=session_id)
        durable = self.execution_supervisor.store.get_task(task_id)
        if not durable.checkpoint_id or durable.checkpoint_id != decision.resume_checkpoint_id:
            raise LaneCoordinatorError(
                "model-selected checkpoint does not match the durable task checkpoint"
            )
        eligibility = self.execution_supervisor.validate_checkpoint_resume(
            task_id,
            decision.resume_checkpoint_id,
            allow_explicit_retry_seed=True,
        )
        if not eligibility.resumable:
            raise LaneCoordinatorError(
                f"checkpoint recovery validation failed; no retry was executed: {eligibility.reason} - {eligibility.error_message}"
            )
        return self._retry_existing_task(
            execution,
            decision=decision,
            session_id=session_id,
            event_type="lane.checkpoint_resumed",
            checkpoint_id=decision.resume_checkpoint_id,
        )

    def retry_task(
        self,
        task_id: str,
        *,
        decision: RecoveryDecision,
        session_id: str,
    ) -> LaneReservation:
        """Requeue the exact stopped task selected by a validated model decision."""
        if decision.action is not RecoveryAction.RETRY or not decision.same_task_retry_authorized:
            raise LaneCoordinatorError(
                "same-task retry requires an explicit authorized retry decision"
            )
        execution = self.ensure_recoverable_execution(task_id, session_id=session_id)
        if execution.state not in self._RETRYABLE_LANE_STATES:
            raise LaneCoordinatorError("model-selected task is not in a retryable stopped state")
        return self._retry_existing_task(
            execution,
            decision=decision,
            session_id=session_id,
            event_type="lane.task_retried",
            checkpoint_id="",
        )

    def replan_task(
        self,
        task_id: str,
        *,
        decision: RecoveryDecision,
        session_id: str,
    ) -> LaneReservation:
        """Requeue the same stopped task after a model-selected plan revision."""
        if decision.action is not RecoveryAction.REPLAN:
            raise LaneCoordinatorError("same-task replan requires an explicit replan decision")
        execution = self.ensure_recoverable_execution(task_id, session_id=session_id)
        if execution.state not in self._RETRYABLE_LANE_STATES:
            raise LaneCoordinatorError("model-selected task is not in a replannable stopped state")
        return self._retry_existing_task(
            execution,
            decision=decision,
            session_id=session_id,
            event_type="lane.task_replanned",
            checkpoint_id="",
        )

    def _retry_existing_task(
        self,
        execution: LaneExecution,
        *,
        decision: RecoveryDecision,
        session_id: str,
        event_type: str,
        checkpoint_id: str,
    ) -> LaneReservation:
        task_id = execution.task_id
        try:
            scheduled = self.execution_supervisor.retry(task_id, decision)
        except ExecutionSupervisorError as exc:
            raise LaneCoordinatorError(
                f"same-task recovery validation failed; no retry was executed: {exc}"
            ) from exc
        retry_at = scheduled.retry_not_before
        if retry_at is not None:
            delay = max(0.0, (retry_at - _now()).total_seconds())
            if delay > self.contracts[execution.owning_lane].timeout_seconds:
                raise LaneCoordinatorError("checkpoint retry backoff exceeds the lane timeout")
            if delay:
                time.sleep(delay)
        try:
            self.execution_supervisor.release_retry(task_id)
        except ExecutionSupervisorError as exc:
            raise LaneCoordinatorError(
                f"checkpoint retry could not be released: {exc}"
            ) from exc
        self._stop_supervisor_heartbeats(task_id)
        self.lock_manager.release_task(task_id)
        with self._condition:
            execution.state = LaneTaskState.QUEUED
            execution.session_id = session_id
            execution.worker_id = ""
            execution.supervisor_attempt_id = ""
            execution.supervisor_lease_token = ""
            execution.error = ""
            execution.updated_at = _iso()
            execution.lane_history.append(
                {
                    "lane_id": execution.owning_lane.value,
                    "state": "queued",
                    "at": execution.updated_at,
                    "reason": decision.reason,
                    "checkpoint_id": checkpoint_id,
                    "recovery_decision_id": decision.decision_id,
                }
            )
            task = self.taskboard.get_task(execution.taskboard_task_id)
            if task.status in {TaskStatus.FAILED, TaskStatus.BLOCKED}:
                self.taskboard.reopen(task.task_id, reason=decision.reason)
            self.taskboard.add_decision(task.task_id, decision.decision_id)
            self._persist_locked()
        self.emit(
            event_type,
            task_id=task_id,
            lane_id=execution.owning_lane,
            checkpoint_id=checkpoint_id,
            recovery_decision_id=decision.decision_id,
        )
        return LaneReservation(execution)

    def pause(self, task_id: str, *, reason: str = "paused by coordinator") -> LaneExecution:
        return self.transition(task_id, LaneTaskState.PAUSED, reason=reason)

    def finalize_budget_overrun(
        self, decision: BudgetOverrunFinalizationDecision,
    ) -> LaneExecution:
        """Project only the validated supervisor finalization decision into the lane."""
        supervised = self.execution_supervisor.finalize_budget_overrun(decision)
        if supervised.state is ExecutionState.COMPLETED:
            return self.reconcile_authoritative_completion(decision.task_id)
        with self._condition:
            execution = self._executions[decision.task_id]
            if supervised.state is ExecutionState.PENDING_BUDGET_DECISION:
                execution.state = LaneTaskState.PENDING_BUDGET_DECISION
                self.taskboard.update_status(execution.taskboard_task_id, TaskStatus.NEEDS_REVIEW)
            else:
                execution.state = LaneTaskState.QUEUED
                self.taskboard.update_status(execution.taskboard_task_id, TaskStatus.QUEUED)
            execution.verification_state["budget_overrun"] = dict(supervised.budget_overrun)
            execution.updated_at = _iso()
            self._persist_locked()
        self.emit(
            "budget.overrun_finalized", task_id=decision.task_id,
            lane_id=execution.owning_lane, decision_id=decision.decision_id,
            action=decision.action.value,
        )
        return execution

    def reconcile_authoritative_completion(self, task_id: str) -> LaneExecution:
        """Repair the lane projection from an already completed supervisor record.

        This is deliberately deterministic: it does not make a provider call or
        authorize a result. It only exposes the supervisor completion that was
        already durably finalized by a validated decision.
        """
        supervised = self.execution_supervisor.store.get_task(task_id)
        if supervised.state is not ExecutionState.COMPLETED:
            raise LaneCoordinatorError(
                "authoritative completion reconciliation requires a completed supervisor task"
            )
        manifest = self.execution_supervisor.store.artifact_manifest(task_id) or {}
        with self._condition:
            execution = self._executions[task_id]
            self.taskboard.project_supervisor_completion(
                execution.taskboard_task_id,
                supervisor_task=supervised,
                verification_evidence={
                    "result_id": supervised.result_id,
                    "verification": manifest.get("verification"),
                    "artefacts": manifest.get("artefacts", []),
                },
            )
            execution.state = LaneTaskState.COMPLETED
            execution.error = ""
            execution.verification_state["budget_overrun"] = dict(supervised.budget_overrun)
            execution.updated_at = _iso()
            self._persist_locked()
        self.emit(
            "lane.supervisor_completion_reconciled",
            task_id=task_id,
            lane_id=execution.owning_lane,
        )
        return execution

    def resume(self, task_id: str) -> LaneExecution:
        return self.transition(task_id, LaneTaskState.QUEUED, reason="resumed by coordinator")

    def cancel_task(
        self,
        task_id: str,
        *,
        reason: str = "cancelled by coordinator",
        source: str = "ctrl_c",
    ) -> LaneExecution:
        execution = self.inspect_task(task_id)
        if execution.state in _CONTROL_TERMINAL_STATES:
            return execution
        self.emit(
            "task.cancellation.requested",
            task_id=task_id,
            lane_id=execution.owning_lane,
            reason=reason,
            source=source,
        )
        self.transition(task_id, LaneTaskState.CANCELLING, reason=reason)

        self.execution_supervisor.cancel(task_id, reason=reason, source=source, propagate=False)
        self._stop_supervisor_heartbeats(task_id)
        execution.cancellation_state.update({"requested_at": _iso(), "reason": reason, "source": source})
        result = self.transition(task_id, LaneTaskState.CANCELLED, reason=reason)
        try:
            self.taskboard.update_status(result.taskboard_task_id, TaskStatus.CANCELLED)
        except Exception:
            pass
        return result

    def cancel_tree(
        self,
        task_id: str,
        *,
        reason: str = "task tree cancelled",
        source: str = "ctrl_c",
    ) -> tuple[str, ...]:
        descendants: list[LaneExecution] = []
        pending = [task_id]
        while pending:
            parent = pending.pop()
            children = [item for item in self._executions.values() if item.parent_task_id == parent]
            descendants.extend(children)
            pending.extend(item.task_id for item in children)
        cancelled: list[str] = []
        for execution in reversed(descendants):
            if execution.state not in _CONTROL_TERMINAL_STATES:
                self.cancel_task(execution.task_id, reason=reason, source=source)
                cancelled.append(execution.task_id)
        if self.inspect_task(task_id).state not in _CONTROL_TERMINAL_STATES:
            self.cancel_task(task_id, reason=reason, source=source)
            cancelled.append(task_id)
        return tuple(cancelled)


    def reprioritize(self, task_id: str, priority: LanePriority) -> LaneExecution:
        with self._condition:
            execution = self._executions[task_id]
            if execution.state not in {LaneTaskState.QUEUED, LaneTaskState.WAITING, LaneTaskState.PAUSED}:
                raise LaneCoordinatorError("Only queued, waiting, or paused tasks can be reprioritized")
            execution.priority = priority
            execution.updated_at = _iso()
            self._persist_locked()
            self._condition.notify_all()
        self.emit("task.reprioritized", task_id=task_id, lane_id=execution.owning_lane, priority=priority.value)
        return execution

    def mark_blocked(self, task_id: str, *, reason: str) -> LaneExecution:
        if not reason.strip():
            raise LaneCoordinatorError("A blocked task requires an actionable reason")
        return self.transition(task_id, LaneTaskState.BLOCKED, reason=reason)

    def attach_evidence(self, task_id: str, evidence: Mapping[str, Any]) -> LaneExecution:
        with self._condition:
            execution = self._executions[task_id]
            execution.evidence.append({**dict(evidence), "attached_at": _iso()})
            execution.updated_at = _iso()
            self._persist_locked()
        self.emit("task.evidence_attached", task_id=task_id, lane_id=execution.owning_lane)
        return execution

    def request_verification(self, task_id: str, *, level: str = "standard") -> LaneExecution:
        execution = self.transition(task_id, LaneTaskState.VERIFYING, reason=f"verification requested: {level}")
        execution.verification_state.update({"level": level, "requested_at": _iso()})
        with self._condition:
            self._persist_locked()
        self.emit("verification.started", task_id=task_id, lane_id=execution.owning_lane, level=level)
        return execution

    def budget_usage(self, *, task_id: str = "", session_id: str = "") -> dict[str, Any]:
        rows = [
            item for item in self._executions.values()
            if (not task_id or item.task_id == task_id) and (not session_id or item.session_id == session_id)
        ]
        return {
            "reserved_tokens": sum(item.budget.reserved_tokens for item in rows),
            "consumed_tokens": sum(item.budget.consumed_tokens for item in rows),
            "estimated_cost": (sum(item.budget.estimated_cost for item in rows) if rows and all(item.budget.estimated_cost_known for item in rows) else None),
            "actual_cost": (sum(item.budget.actual_cost for item in rows) if rows and all(item.budget.actual_cost_known for item in rows) else None),
            "task_count": len(rows),
        }

    def handoff(self, handoff: LaneHandoff) -> LaneExecution:
        with self._condition:
            execution = self._executions[handoff.task_id]
            if execution.workflow_coordinator:
                raise LaneHandoffError("A coding workflow stays in its owning lane")
            if execution.owning_lane != handoff.source_lane:
                raise LaneHandoffError("handoff source does not own the task")
            source_contract = self.contracts[handoff.source_lane]
            if handoff.target_lane not in source_contract.handoff_targets:
                raise LaneHandoffError(f"handoff {handoff.source_lane.value} -> {handoff.target_lane.value} is not allowed")
            target = self.contracts[handoff.target_lane]
            self._assert_capacity(target, execution.model, exclude_task_id=execution.task_id)
            if source_contract.token_budget is not None and execution.budget.consumed_tokens >= source_contract.token_budget:
                raise LaneBudgetError("task budget is exhausted; handoff was not started")
            execution.state = LaneTaskState.HANDOFF
            execution.handoffs.append(handoff)
            execution.changed_files = self.canonical_paths(handoff.changed_files)
            execution.verification_state.update(handoff.verification_state)
            self._persist_locked()
        self.emit("lane.handoff_requested", task_id=execution.task_id, lane_id=handoff.source_lane, target_lane=handoff.target_lane.value)
        self.lock_manager.release_task(execution.task_id)
        with self._condition:
            execution.owning_lane = handoff.target_lane
            execution.state = LaneTaskState.QUEUED
            execution.target_files = self.canonical_paths(handoff.changed_files or execution.target_files)
            execution.lane_history.append({"lane_id": handoff.target_lane.value, "state": "queued", "at": _iso(), "reason": handoff.reason})
            execution.updated_at = _iso()
            self._persist_locked()
        self.start(LaneReservation(execution))
        self.emit("lane.handoff_completed", task_id=execution.task_id, lane_id=handoff.target_lane, source_lane=handoff.source_lane.value)
        return execution

    def authorize_tool(self, task_id: str, tool_name: str) -> frozenset[str]:
        execution = self._executions[task_id]
        if execution.state != LaneTaskState.RUNNING:
            raise LaneCoordinatorError(f"Task {task_id} is not running")
        if execution.workflow_coordinator:
            raise PermissionError("The workflow coordinator uses scoped repository tools and supervised steps.")
        try:
            capabilities = validate_tool_permission(
                self.contracts[execution.owning_lane], tool_name,
                task_capabilities=tuple(execution.capabilities),
            )
        except PermissionError as exc:
            if self.routing_denial_observer is not None:
                self.routing_denial_observer(task_id, execution.supervisor_attempt_id)
            self.emit("lane.permission_denied", task_id=task_id, lane_id=execution.owning_lane, tool_name=tool_name, reason=str(exc))
            raise
        held_modes = {lease.mode for lease in self._locks.values() if lease.task_id == task_id}
        if "repository_write" in capabilities and not held_modes.intersection(
            {LockMode.FILE_WRITE, LockMode.REPOSITORY_WRITE, LockMode.WORKSPACE_WRITE}
        ):
            self.emit("lane.permission_denied", task_id=task_id, lane_id=execution.owning_lane, tool_name=tool_name, reason="required write lock is not held")
            raise LaneCoordinatorError(f"Tool {tool_name} requires a gateway write lock")
        if "repository_read" in capabilities and not held_modes.intersection(
            {LockMode.FILE_READ, LockMode.SNAPSHOT_READ, LockMode.FILE_WRITE, LockMode.REPOSITORY_READ,
             LockMode.REPOSITORY_WRITE, LockMode.WORKSPACE_WRITE}
        ):
            self.emit("lane.permission_denied", task_id=task_id, lane_id=execution.owning_lane, tool_name=tool_name, reason="required read lock is not held")
            raise LaneCoordinatorError(f"Tool {tool_name} requires a gateway repository lock")
        lane_limit = self.contracts[execution.owning_lane].token_budget
        forecast_exceeded = execution.budget.consumed_tokens >= execution.budget.reserved_tokens
        if forecast_exceeded:
            record = self.execution_supervisor.store.get_task_or_none(task_id)
            forecast_exceeded = record is None or not record.advisory_token_forecast
        if (
            (lane_limit is not None and execution.budget.consumed_tokens >= lane_limit)
            or forecast_exceeded
        ):
            self.emit("lane.budget_exhausted", task_id=task_id, lane_id=execution.owning_lane)
            raise LaneBudgetError("task token budget is exhausted")
        return capabilities

    def can_create_subagent(self, task_id: str, *, child_lane: LaneId, target_files: Sequence[str] = ()) -> None:
        execution = self._executions[task_id]
        contract = self.contracts[execution.owning_lane]
        if not contract.can_create_subagents:
            raise LaneCoordinatorError(f"Lane {execution.owning_lane.value} cannot create subagents")
        children = [item for item in self._executions.values() if item.parent_task_id == task_id and item.state in ACTIVE_LANE_STATES]
        if len(children) >= contract.max_subagents:
            raise LaneCapacityError("parent task subagent limit reached")
        if child_lane not in contract.handoff_targets and child_lane != execution.owning_lane:
            raise LaneCoordinatorError(f"Lane {child_lane.value} is not an allowed child lane")
        if child_lane == LaneId.CODING and set(self.canonical_paths(target_files)).intersection(execution.target_files):
            raise LaneCoordinatorError("overlapping coding subagent files require an isolated worktree or exclusive lock")

    def recover(self, *, supervise: bool = True, initialization: bool = False) -> None:
        if supervise:
            already_initialized = (
                initialization
                and self.execution_supervisor.startup_recovery_summary is not None
            )
            if not already_initialized:
                if initialization:
                    self.execution_supervisor.ensure_startup_recovery()
                else:
                    self.execution_supervisor.reconnect_tree()
                    self.execution_supervisor.recover()
        for execution in self._executions.values():
            supervised = self.execution_supervisor.store.get_task_or_none(execution.task_id)
            if supervised is None:
                continue
            if supervised.state == SupervisorState.COMPLETED:
                manifest = self.execution_supervisor.store.artifact_manifest(execution.task_id) or {}
                board_task = self.taskboard.get_task(execution.taskboard_task_id)
                if board_task.status is not TaskStatus.DONE:
                    self.taskboard.project_supervisor_completion(
                        execution.taskboard_task_id,
                        supervisor_task=supervised,
                        verification_evidence={
                            "result_id": supervised.result_id,
                            "verification": manifest.get("verification"),
                            "artefacts": manifest.get("artefacts", []),
                        },
                    )
                execution.state = LaneTaskState.COMPLETED
            elif supervised.state == SupervisorState.BUDGET_EXHAUSTED:
                execution.state = LaneTaskState.BUDGET_EXHAUSTED
                execution.error = supervised.failure_reason or "execution budget exhausted"
            elif supervised.state == SupervisorState.RECOVERY_REVIEW_REQUIRED:
                execution.state = LaneTaskState.BLOCKED
                execution.error = (
                    supervised.failure_reason
                    or "Recovery is blocked pending human review of an ambiguous lost lease."
                )
        self.lock_manager.recover_stale()
        interrupted_task_ids: list[str] = []
        with self._condition:
            # Waiters have no live caller after process restart. Active read-only
            # executions remain available for explicit gateway revalidation;
            # abandoned queue positions must not block new work.
            self._waiters = []
            for execution in self._executions.values():
                if execution.state not in ACTIVE_LANE_STATES:
                    continue
                heartbeat = datetime.fromisoformat(execution.last_heartbeat)
                worker_parts = execution.worker_id.split(":")
                worker_missing = (
                    len(worker_parts) >= 2
                    and worker_parts[0] == "gateway"
                    and worker_parts[1].isdigit()
                    and not process_exists(int(worker_parts[1]))
                )
                expired = heartbeat + timedelta(seconds=self.contracts[execution.owning_lane].timeout_seconds + 30) < _now()
                if worker_missing or expired:
                    requires_write = self.contracts[execution.owning_lane].requires_write_access and not execution.workflow_coordinator
                    execution.state = (
                        LaneTaskState.INTERRUPTED
                        if requires_write
                        else LaneTaskState.QUEUED
                    )
                    execution.worker_id = ""
                    execution.error = (
                        "worker interrupted; repository mutations require revalidation"
                        if requires_write
                        else "read-only work requeued after worker interruption"
                    )
                    execution.updated_at = _iso()
                    interrupted_task_ids.append(execution.task_id)
                    self.emit(
                        "lane.failed" if requires_write else "lane.queued",
                        task_id=execution.task_id,
                        lane_id=execution.owning_lane,
                        reason="worker_interrupted",
                    )
            self._persist_locked()
        for task_id in interrupted_task_ids:
            self._stop_supervisor_heartbeats(task_id)
            self.lock_manager.release_task(task_id)

    def _recover_stale_locked(self) -> None:
        now = _now()
        expired = [key for key, lease in self._locks.items() if datetime.fromisoformat(lease.expires_at) <= now]
        for key in expired:
            lease = self._locks.pop(key)
            self.emit("lock.expired", task_id=lease.task_id, lane_id=None, lock_id=lease.lease_id)

    def _assert_capacity(self, contract: LaneContract, model: str, *, exclude_task_id: str = "") -> None:
        now = time.monotonic()
        stale_waiters = [
            wid for wid, (_, ts) in getattr(self, "_claiming_waiters", {}).items()
            if now - ts > 5.0
        ]
        for wid in stale_waiters:
            self._claiming_waiters.pop(wid, None)

        active = self._active_capacity_executions(exclude_task_id=exclude_task_id)
        claiming = sum(
            1 for (lane, _) in getattr(self, "_claiming_waiters", {}).values()
            if lane == contract.lane_id
        )
        if len(active) + claiming >= self.global_worker_limit:
            raise LaneCapacityError("global gateway worker limit reached")
        if sum(item.owning_lane == contract.lane_id for item in active) + claiming >= contract.max_concurrent_jobs:
            raise LaneCapacityError(f"lane {contract.lane_id.value} concurrency limit reached")
        if model and model in self.provider_limits and sum(item.model == model for item in active) >= self.provider_limits[model]:
            raise LaneCapacityError(f"model/provider concurrency limit reached for {model}")

    def _active_capacity_executions(self, *, exclude_task_id: str = "") -> list[LaneExecution]:
        """Return the executions that currently consume scheduler capacity."""
        active = [
            item
            for item in self._executions.values()
            if item.task_id != exclude_task_id
            and item.state in ACTIVE_LANE_STATES
            # A queued record has not acquired a supervisor lease or started a
            # worker. It is durable recovery state, not active execution, and
            # must not permanently consume capacity after a process exit.
            and item.state != LaneTaskState.QUEUED
            # Completion verification is durable review work after the runtime
            # lease and gateway resource lock have been released. It must
            # prevent final success and equivalent duplicate execution, but it
            # must not occupy a worker, lane, or provider execution slot.
            and item.state != LaneTaskState.VERIFYING
        ]
        active_ids = {item.task_id for item in active}
        suspended = {parent for parent, children in self._synchronous_steps.items() if children & active_ids}
        return [item for item in active if item.task_id not in suspended]

    @contextmanager
    def workflow_step_capacity(self, task_id: str, child_id: str) -> Iterator[None]:
        """A synchronous mode step runs on its parent's gateway worker."""
        parent = self.inspect_task(task_id)
        if not parent.workflow_coordinator:
            yield
            return
        with self._condition:
            child = self.taskboard.get_task(child_id)
            children = self._synchronous_steps.get(task_id) or set()
            if (parent.state != LaneTaskState.RUNNING or child.parent_task_id != task_id
                    or child_id in children):
                raise LaneCapacityError("Only a running coordinator can lend its worker to its current step")
            self._synchronous_steps.setdefault(task_id, set()).add(child_id)
        try:
            yield
        finally:
            with self._condition:
                remaining = self._synchronous_steps.get(task_id)
                if remaining is not None:
                    remaining.discard(child_id)
                    if not remaining:
                        self._synchronous_steps.pop(task_id, None)
                self._condition.notify_all()

    def _ordered_waiters_locked(self) -> list[dict[str, Any]]:
        now = _now()

        def score(item: dict[str, Any]) -> tuple[int, int]:
            priority = LanePriority(str(item["priority"]))
            created = datetime.fromisoformat(str(item["created_at"]))
            age_promotions = max(0, int((now - created).total_seconds() // 30))
            return (max(0, PRIORITY_ORDER[priority] - age_promotions), int(item["sequence"]))

        return sorted(self._waiters, key=score)

    def _next_waiter_id(self) -> str:
        ordered = self._ordered_waiters_locked()
        return str(ordered[0]["waiter_id"]) if ordered else ""

    def is_turn_budget_exhausted(self, task_id: str) -> bool:
        with self._condition:
            execution = self._executions.get(task_id)
            if execution is None:
                return True
            return execution.budget.is_turn_budget_exhausted

    def can_continue_turn(self, task_id: str, *, required_reserve: int = 0) -> bool:
        with self._condition:
            execution = self._executions.get(task_id)
            if execution is None:
                return False
            budget = execution.budget
            if budget.is_turn_budget_exhausted:
                return False
            contract = self.contracts.get(execution.owning_lane)
            if contract and contract.token_budget is not None:
                if budget.consumed_tokens + required_reserve > contract.token_budget:
                    return False
            if self.session_token_budget is not None:
                active = [
                    item
                    for item in self._executions.values()
                    if item.state in ACTIVE_LANE_STATES and item.task_id != task_id
                ]
                if (
                    sum(
                        item.budget.reserved_tokens
                        for item in active
                        if item.session_id == execution.session_id
                    )
                    + budget.consumed_tokens
                    + required_reserve
                    > self.session_token_budget
                ):
                    return False
            if self.global_token_budget is not None:
                active = [
                    item
                    for item in self._executions.values()
                    if item.state in ACTIVE_LANE_STATES and item.task_id != task_id
                ]
                if (
                    sum(item.budget.reserved_tokens for item in active)
                    + budget.consumed_tokens
                    + required_reserve
                    > self.global_token_budget
                ):
                    return False
            return True

    def _assert_budget(self, contract: LaneContract, session_id: str, requested: LaneBudget) -> None:
        if (
            (contract.token_budget is not None and requested.reserved_tokens > contract.token_budget)
            or (
                contract.cost_budget is not None
                and (not requested.estimated_cost_known or requested.estimated_cost > contract.cost_budget)
            )
        ):
            raise LaneBudgetError(f"requested budget exceeds {contract.lane_id.value} lane limit")
        active = [
            item
            for item in self._executions.values()
            if item.state in ACTIVE_LANE_STATES
            and item.state != LaneTaskState.VERIFYING
        ]
        if self.session_token_budget is not None:
            used = sum(item.budget.reserved_tokens for item in active if item.session_id == session_id)
            if used + requested.reserved_tokens > self.session_token_budget:
                raise LaneBudgetError("session token budget exhausted")
        if self.global_token_budget is not None:
            used = sum(item.budget.reserved_tokens for item in active)
            if used + requested.reserved_tokens > self.global_token_budget:
                raise LaneBudgetError("global token budget exhausted")

    def _load(self) -> None:
        for execution in self.repository.list_executions():
            execution.supervisor_lease_token = ""
            if execution.owning_lane == LaneId.CODING:
                durable = self.execution_supervisor.store.get_task_or_none(execution.task_id)
                execution.workflow_coordinator = bool(durable and durable.workflow_coordinator)
            self._executions[execution.task_id] = execution
        self._waiters = [dict(item) for item in self.repository.list_waiters()]
        self._wait_sequence = max((int(item.get("sequence", 0)) for item in self._waiters), default=0)
        for lease in self.repository.list_locks():
            self._locks[lease.lease_id] = lease

    def _migrate_legacy_supervisor_records(self) -> None:
        """Preserve active pre-supervisor lanes without unsafe replay."""
        pending = [
            item for item in self._executions.values()
            if item.state in ACTIVE_LANE_STATES
            and self.execution_supervisor.store.get_task_or_none(item.task_id) is None
        ]
        while pending:
            progressed = False
            for execution in list(pending):
                if (
                    execution.parent_task_id
                    and self.execution_supervisor.store.get_task_or_none(execution.parent_task_id) is None
                ):
                    continue
                contract = self.contracts[execution.owning_lane]
                classification = (
                    SideEffectClassification.READ_ONLY
                    if execution.owning_lane in {LaneId.RESEARCH, LaneId.REVIEW, LaneId.VERIFY}
                    and not contract.requires_write_access
                    else SideEffectClassification.UNKNOWN
                )
                supervised = self.execution_supervisor.create_task(
                    task_id=execution.task_id,
                    parent_task_id=execution.parent_task_id,
                    task_type=execution.task_type,
                    workflow_coordinator=execution.workflow_coordinator,
                    assigned_agent=f"lane:{execution.owning_lane.value}",
                    assigned_model=execution.model,
                    runtime_provider=execution.provider,
                    workspace_path=self.root,
                    routing_decision_id=(
                        execution.routing_decision_id
                        or f"legacy-lane-state:{execution.task_id}"
                    ),
                    side_effect_classification=classification,
                    dependency_task_ids=(
                        self.taskboard.get_task(execution.taskboard_task_id).depends_on
                        if execution.taskboard_task_id in self.taskboard.tasks
                        else ()
                    ),
                    token_budget=execution.budget.reserved_tokens or None,
                    estimated_cost=(execution.budget.estimated_cost if execution.budget.estimated_cost_known else None),
                    model_context_window=execution.budget.model_context_window,
                    model_max_output_tokens=execution.budget.model_max_output_tokens,
                    estimate_confidence=execution.budget.estimate_confidence,
                    estimate_source=execution.budget.estimate_source,
                    monetary_budget=contract.cost_budget,
                )
                if classification == SideEffectClassification.READ_ONLY:
                    self.execution_supervisor.queue(supervised.task_id)
                    execution.state = LaneTaskState.QUEUED
                    execution.worker_id = ""
                    execution.error = "legacy read-only task queued for supervised recovery"
                else:
                    self.execution_supervisor.transition(
                        supervised.task_id,
                        SupervisorState.FAILED,
                        reason=(
                            "Legacy active task has no supervisor lease and may have mutated state; "
                            "manual recovery decision is required"
                        ),
                    )
                    execution.state = LaneTaskState.INTERRUPTED
                    execution.worker_id = ""
                    execution.error = "legacy task requires manual recovery decision"
                pending.remove(execution)
                progressed = True
            if not progressed:
                # Preserve unresolved taskboard lineage in the legacy store and
                # stop; never invent a replacement parent or fallback route.
                break

    def _persist_locked(self) -> None:
        for item in self._executions.values():
            self.repository.save_execution(item)
        self.repository.save_waiters(self._waiters)

    @contextmanager
    def _process_state_lock(self) -> Iterator[None]:
        self.guard_path.parent.mkdir(parents=True, exist_ok=True)
        with self.guard_path.open("a+b") as handle:
            _lock_process_file(handle)
            try:
                yield
            finally:
                _unlock_process_file(handle)

    def _load_locks_file_locked(self) -> None:
        self._locks = {lease.lease_id: lease for lease in self.repository.list_locks()}

    def _persist_locks_file_locked(self) -> None:
        self.repository.clear_locks()
        for lease in self._locks.values():
            self.repository.save_lock(lease)

    @property
    def executions(self) -> tuple[LaneExecution, ...]:
        with self._condition:
            return tuple(self._executions.values())


__all__ = [
    "GatewayLockManager", "LaneBudget", "LaneBudgetError", "LaneCapacityError",
    "LaneCoordinator", "LaneCoordinatorError", "LaneExecution", "LaneHandoff",
    "LaneHandoffError", "LaneLockTimeout", "LaneReservation",
]
