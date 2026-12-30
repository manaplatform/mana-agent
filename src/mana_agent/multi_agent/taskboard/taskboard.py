from __future__ import annotations

from pathlib import Path
import threading
from contextlib import contextmanager, nullcontext
from functools import wraps
import logging
import json
from typing import Any, Callable

from mana_agent.multi_agent.core.ids import new_task_id
from mana_agent.multi_agent.core.errors import InvalidTaskTransition
from mana_agent.multi_agent.core.types import (
    DecisionRecord,
    HandoffRecord,
    RiskLevel,
    TaskBoardItem,
    TaskStatus,
    VerificationResult,
    utc_now,
)
from mana_agent.memory import MultiAgentMemoryService, task_fingerprint
from mana_agent.memory import CapsuleTaskContext, MemoryPrincipal
from mana_agent.context_cost.artifact_store import ContextArtifactStore
from mana_agent.context_cost.compression import compress_tool_result, render_envelope
from mana_agent.context_cost.estimator import estimate_value_tokens
from mana_agent.multi_agent.taskboard.store import JsonStateStore, serialize, task_from_dict
from mana_agent.multi_agent.taskboard.validators import validate_transition


logger = logging.getLogger(__name__)


def _append_unique(target: list[str], values: list[str]) -> None:
    seen = set(target)
    for value in values:
        text = str(value).strip()
        if text and text not in seen:
            target.append(text)
            seen.add(text)


def taskboard_write(method):
    """Serialize local writes using the same supervisor→board→SQLite lock order."""
    @wraps(method)
    def write(board, *args, **kwargs):
        from mana_agent.services.activity_context import current_activity_context
        context = current_activity_context()
        supervisor = getattr(context, "supervisor", None)
        with supervisor.store.locked() if supervisor else nullcontext():
            with board._save_lock:
                return method(board, *args, **kwargs)
    return write


class TaskBoardProgress(dict):
    """Authoritative task progress metrics supporting both dictionary and attribute access."""

    def __getattr__(self, name: str) -> Any:
        try:
            return self[name]
        except KeyError:
            raise AttributeError(f"'TaskBoardProgress' object has no attribute '{name}'")

    def __setattr__(self, name: str, value: Any) -> None:
        self[name] = value

    def model_dump(self) -> dict[str, Any]:
        return dict(self)


class TaskBoard:
    def __init__(
        self,
        root: str | Path = ".",
        *,
        memory_service: MultiAgentMemoryService | None = None,
        task_id_is_reserved: Callable[[str], bool] | None = None,
    ) -> None:
        self.store = JsonStateStore(root)
        self._save_lock = threading.RLock()
        self.memory_service = memory_service
        self._task_id_is_reserved = task_id_is_reserved
        self.tasks: dict[str, TaskBoardItem] = {}
        self._activity_snapshots: dict[str, tuple] = {}
        self._persisted_snapshots: dict[str, str] = {}
        self.load()

    def evidence_board(self, *, root=None, repository_id=None):
        from mana_agent.repository_evidence.service import RepositoryEvidenceBoard
        from mana_agent.services.activity_context import current_activity_context
        activity = current_activity_context()
        return RepositoryEvidenceBoard(db=self.store.db,
            repository_id=repository_id or self.store.repository_id,
            root=Path(root or self.store.root),
            publication=activity.publication if activity else None)

    @contextmanager
    def transaction(self):
        from mana_agent.services.activity_context import current_activity_context
        context = current_activity_context()
        supervisor = getattr(context, "supervisor", None)
        with supervisor.store.locked() if supervisor else nullcontext():
            with self._save_lock:
                try:
                    with self.store.db.transaction():
                        yield
                except Exception:
                    # SQLite rollback must also discard this transaction's cache.
                    self.load()
                    raise

    @taskboard_write
    def refresh(self) -> None:
        """Load newer persisted rows without replacing current objects or local edits."""
        for saved in self.store.repository.list_tasks():
            cached = self.tasks.get(saved.task_id)
            if cached is not None:
                if saved.row_version <= cached.row_version:
                    continue
                if self._persisted_snapshots.get(saved.task_id) != json.dumps(serialize(cached), sort_keys=True, default=str):
                    continue
            self.tasks[saved.task_id] = saved
            self._persisted_snapshots[saved.task_id] = json.dumps(serialize(saved), sort_keys=True, default=str)

    def _new_task_id(self) -> str:
        """Allocate an ID unused by this projection or an authoritative store."""
        task_id = new_task_id()
        while task_id in self.tasks or self.store.repository.task_exists(task_id) or (
            self._task_id_is_reserved is not None
            and self._task_id_is_reserved(task_id)
        ):
            task_id = new_task_id()
        return task_id

    def set_task_id_reservation_checker(
        self, checker: Callable[[str], bool] | None
    ) -> None:
        """Bind authoritative task-ID reservations before creating new tasks."""
        self._task_id_is_reserved = checker

    @taskboard_write
    def create_task(
        self,
        *,
        task_id: str | None = None,
        title: str,
        user_request: str = "",
        description: str = "",
        normalized_goal: str | None = None,
        priority: int = 100,
        risk_level: RiskLevel = RiskLevel.LOW,
        owner_agent_id: str | None = None,
        related_files: list[str] | None = None,
        action_type: str = "task",
        expected_output: str = "",
        workspace_id: str | None = None,
        session_id: str | None = None,
        repository_ids: list[str] | None = None,
        primary_repository_id: str | None = None,
        trigger_turn_id: str = "",
        relation_type: str = "independent",
        previous_task_id: str = "",
        parent_task_id: str | None = None,
        depends_on: list[str] | None = None,
        acceptance_criteria: list[str] | None = None,
        plan: list[str] | None = None,
        wiring_required: bool = False,
        wiring_reason: str | None = None,
    ) -> TaskBoardItem:
        task_id = task_id or self._new_task_id()
        req_text = str(user_request or description or title).strip()
        goal = normalized_goal or req_text
        duplicate_of = None
        memory_bundle_id = None
        fingerprint = task_fingerprint(
            normalized_goal=goal,
            action_type=action_type,
            target_files=related_files or [],
            expected_output=expected_output,
            root=self.store.root,
            repository_ids=repository_ids or [self.store.repository_id],
        )
        if self.memory_service is not None:
            memory_goal, fingerprint = self.memory_service.normalize_task(
                goal=goal,
                action_type=action_type,
                target_files=related_files or [],
                expected_output=expected_output,
                repository_ids=repository_ids or [self.store.repository_id],
            )
            record = self.memory_service.register_task(
                task_id=task_id,
                normalized_goal=memory_goal,
                fingerprint=fingerprint,
                assigned_agent_id=owner_agent_id or "",
                related_files=related_files or [],
                repository_ids=repository_ids or [self.store.repository_id],
            )
            duplicate_of = record.duplicate_of
            if not self.memory_service.config.capsules.enabled:
                bundle = self.memory_service.build_bundle(
                    agent_id=owner_agent_id or "agent_taskboard",
                    agent_role="taskboard",
                    task_id=task_id,
                    target_files=related_files or [],
                )
                memory_bundle_id = bundle.bundle_id
        parent_item = self.get_task(parent_task_id) if parent_task_id else None
        root_id = parent_item.root_task_id if parent_item else task_id
        task = TaskBoardItem(
            task_id=task_id,
            parent_task_id=parent_task_id,
            root_task_id=root_id,
            title=title,
            user_request=req_text,
            normalized_goal=goal,
            # Duplicate detection is advisory. The execution supervisor decides
            # whether the durable work is resumed, reverified, reused, or superseded.
            status=TaskStatus.NEW,
            priority=priority,
            risk_level=risk_level,
            workspace_id=workspace_id or (parent_item.workspace_id if parent_item else self.store.workspace_id),
            session_id=session_id or (parent_item.session_id if parent_item else ""),
            trigger_turn_id=trigger_turn_id,
            relation_type=relation_type,
            previous_task_id=previous_task_id or (parent_task_id or ""),
            primary_repository_id=primary_repository_id or (parent_item.primary_repository_id if parent_item else self.store.repository_id),
            repository_ids=list(repository_ids or (parent_item.repository_ids if parent_item else [self.store.repository_id])),
            owner_agent_id=owner_agent_id,
            supervisor_agent_id=parent_item.owner_agent_id if parent_item else owner_agent_id,
            delegated_by_agent_id=parent_item.owner_agent_id if parent_item else owner_agent_id,
            approved_by_agent_id=parent_item.owner_agent_id if parent_item else owner_agent_id,
            budget_reserved_tokens=0,
            budget_remaining_tokens=0,
            budget_reserved_ms=120_000,
            acceptance_criteria=list(acceptance_criteria or []),
            plan=list(plan or []),
            depends_on=list(depends_on or []),
            blockers=[],
            wiring_required=wiring_required,
            wiring_reason=wiring_reason,
            memory_status={
                "duplicate_checked": True,
                "duplicate_of": duplicate_of,
                "cache_hits": 0,
                "file_reads_reused": 0,
                "memory_bundle_id": memory_bundle_id,
                "capsule_bundle_required": bool(self.memory_service and self.memory_service.config.capsules.enabled),
                "last_memory_check_at": utc_now(),
                "fingerprint": fingerprint,
            },
        )
        self.tasks[task_id] = task
        if parent_item is not None:
            _append_unique(parent_item.child_task_ids, [task_id])
            parent_item.updated_at = utc_now()
        self._record("task.created", task)
        self.save()
        return task

    @taskboard_write
    def create_child_task(
        self,
        parent_task_id: str,
        *,
        task_id: str | None = None,
        title: str,
        user_request: str = "",
        owner_agent_id: str | None = None,
        acceptance_criteria: list[str] | None = None,
        plan: list[str] | None = None,
        depends_on: list[str] | None = None,
        decomposition_local_id: str = "",
        preferred_parallelism: str = "automatic",
        trigger_turn_id: str = "",
        relation_type: str = "followup",
        previous_task_id: str = "",
        parent_memory_principal: MemoryPrincipal | None = None,
        delegated_capsule_ids: list[str] | None = None,
        integration_role: str = "",
    ) -> TaskBoardItem:
        parent = self.get_task(parent_task_id)
        task_id = task_id or self._new_task_id()
        req_text = str(user_request or parent.user_request or title).strip()
        task = TaskBoardItem(
            task_id=task_id,
            parent_task_id=parent_task_id,
            root_task_id=parent.root_task_id,
            execution_policy=dict(parent.execution_policy),
            title=title,
            user_request=req_text,
            normalized_goal=req_text,
            status=TaskStatus.NEW,
            priority=parent.priority,
            risk_level=parent.risk_level,
            workspace_id=parent.workspace_id,
            session_id=parent.session_id,
            trigger_turn_id=trigger_turn_id,
            relation_type=relation_type,
            previous_task_id=previous_task_id or parent_task_id,
            primary_repository_id=parent.primary_repository_id,
            repository_ids=list(parent.repository_ids),
            managed_workspace_id=parent.managed_workspace_id,
            managed_branch=parent.managed_branch,
            managed_worktree_path=parent.managed_worktree_path,
            workspace_status=parent.workspace_status,
            base_revision=parent.base_revision,
            execution_repo_root=parent.execution_repo_root,
            owner_agent_id=owner_agent_id,
            supervisor_agent_id=parent.owner_agent_id,
            delegated_by_agent_id=parent.owner_agent_id,
            budget_reserved_tokens=parent.budget_reserved_tokens,
            budget_remaining_tokens=parent.budget_remaining_tokens,
            budget_reserved_ms=parent.budget_reserved_ms,
            acceptance_criteria=list(acceptance_criteria or []),
            plan=list(plan or []),
            depends_on=list(depends_on or []),
            integration_role=integration_role,
            decomposition_local_id=decomposition_local_id,
            preferred_parallelism=preferred_parallelism,
            memory_status={
                "duplicate_checked": False,
                "duplicate_of": None,
                "cache_hits": 0,
                "file_reads_reused": 0,
                "memory_bundle_id": None,
                "last_memory_check_at": utc_now(),
            },
        )
        self.tasks[task_id] = task
        _append_unique(parent.child_task_ids, [task_id])
        if integration_role:
            _append_unique(parent.depends_on, [task_id])
            _append_unique(parent.required_wiring_task_ids, [task_id])
        if decomposition_local_id:
            # A late sibling can use the same local label without replacing
            # the already admitted TaskBoard child or one of its aliases.
            parent.decomposition_id_map.setdefault(decomposition_local_id, task_id)
        parent.updated_at = utc_now()
        if delegated_capsule_ids:
            if self.memory_service is None or parent_memory_principal is None:
                raise ValueError("Explicit capsule delegation requires a memory service and parent principal.")
            parent_context = CapsuleTaskContext(
                user_id=parent_memory_principal.user_id,
                organisation_id=parent_memory_principal.organisation_id,
                project_id=parent_memory_principal.project_id,
                team_ids=parent_memory_principal.team_ids,
                task_id=parent.task_id,
                parent_task_id=parent.parent_task_id,
                agent_id=parent_memory_principal.agent_id,
                session_id=parent.session_id,
            )
            child_context = CapsuleTaskContext(
                user_id=parent_memory_principal.user_id,
                organisation_id=parent_memory_principal.organisation_id,
                project_id=parent_memory_principal.project_id,
                team_ids=parent_memory_principal.team_ids,
                task_id=task.task_id,
                parent_task_id=parent.task_id,
                agent_id=owner_agent_id,
                session_id=task.session_id,
            )
            delegated = self.memory_service.capsules.delegate_to_child(
                delegated_capsule_ids,
                parent_principal=parent_memory_principal,
                parent_context=parent_context,
                child_context=child_context,
                correlation_id=trigger_turn_id,
            )
            task.memory_status["delegated_capsules"] = [
                {"capsule_id": item.capsule_id, "revision": item.revision}
                for item in delegated
            ]
        self._record("task.created", task)
        self.save()
        return task

    @taskboard_write
    def update_orchestration(
        self,
        task_id: str,
        *,
        entry_route: str | None = None,
        owning_lane: str | None = None,
        routing_evidence: dict[str, Any] | None = None,
        result_summary: str | None = None,
        verification_status: str | None = None,
        output_artifacts: list[str] | None = None,
        approval_request_ids: list[str] | None = None,
        aggregate_progress: str | None = None,
    ) -> None:
        task = self.get_task(task_id)
        for name, value in (
            ("entry_route", entry_route),
            ("owning_lane", owning_lane),
            ("result_summary", result_summary),
            ("verification_status", verification_status),
            ("aggregate_progress", aggregate_progress),
        ):
            if value is not None:
                setattr(task, name, str(value))
        if routing_evidence is not None:
            task.routing_evidence = dict(routing_evidence)
        if output_artifacts is not None:
            task.output_artifacts = list(output_artifacts)
        if approval_request_ids is not None:
            task.approval_request_ids = list(approval_request_ids)
        task.updated_at = utc_now()
        self._record("task.orchestration_updated", {"task_id": task_id})
        self.save()

    def get_task(self, task_id: str) -> TaskBoardItem:
        if task_id in self.tasks:
            return self.tasks[task_id]
        persisted = self.store.repository.get_task_or_none(task_id)
        if persisted is not None:
            self.tasks[task_id] = persisted
            return persisted
        return self.tasks[task_id]

    def list_tasks(
        self,
        status: TaskStatus | None = None,
        parent_task_id: str | None = None,
        root_task_id: str | None = None,
    ) -> list[TaskBoardItem]:
        """List tasks with optional status, parent, or root filters."""
        items = list(self.tasks.values())
        if status is not None:
            items = [t for t in items if t.status == status]
        if parent_task_id is not None:
            items = [t for t in items if t.parent_task_id == parent_task_id]
        if root_task_id is not None:
            items = [t for t in items if t.root_task_id == root_task_id]
        return items

    @taskboard_write
    def update_task(
        self,
        task_id: str,
        *,
        title: str | None = None,
        description: str | None = None,
        priority: int | None = None,
        progress: str | None = None,
        owner_agent_id: str | None = None,
        plan: list[str] | None = None,
        acceptance_criteria: list[str] | None = None,
        blockers: list[str] | None = None,
        crossed_off: bool | None = None,
        status: TaskStatus | None = None,
        status_reason: str | None = None,
        mode_workflow: dict[str, Any] | None = None,
        task_kind: str | None = None,
        evidence_requirements: list[dict] | None = None,
        evidence_refs: list[dict] | None = None,
        investigation_scope: list[str] | None = None,
        coding_assignment: dict | None = None,
        missing_evidence: list[dict] | None = None,
        forbidden_tools: list[str] | None = None,
        depends_on: list[str] | None = None,
        expected_version: int | None = None,
    ) -> TaskBoardItem:
        """Update task details, progress, or assignment atomically, adding any tool denials."""
        task = self.get_task(task_id)
        from mana_agent.repository_evidence.models import CodingAssignment, EvidenceRequirement, EvidenceRef, MissingEvidenceRequest, relative_source
        from mana_agent.repository_evidence.service import EvidenceConflict
        if expected_version is not None and task.row_version != expected_version:
            raise EvidenceConflict("Task changed before the selected update")
        changes = {}
        if task_kind is not None:
            if task_kind not in {"general", "investigation", "understanding", "implementation", "integration", "verification"}:
                raise ValueError("Unknown task kind")
            changes["task_kind"] = task_kind
        for field_name, value, model in (
            ("evidence_requirements", evidence_requirements, EvidenceRequirement),
            ("evidence_refs", evidence_refs, EvidenceRef),
            ("missing_evidence", missing_evidence, MissingEvidenceRequest),
        ):
            if value is not None:
                changes[field_name] = [model.model_validate(item).model_dump(mode="json") for item in value]
        if investigation_scope is not None:
            changes["investigation_scope"] = [relative_source(path) for path in investigation_scope]
        if forbidden_tools is not None:
            changes["forbidden_tools"] = list(dict.fromkeys([*task.forbidden_tools, *forbidden_tools]))
        if coding_assignment is not None:
            assignment = CodingAssignment.model_validate(coding_assignment)
            if assignment.task_id != task_id:
                raise ValueError("Coding assignment belongs to another task")
            changes["coding_assignment"] = assignment.model_dump(mode="json")
        if depends_on is not None:
            graph = {item.task_id: list(item.depends_on) for item in self.list_tasks()}
            graph[task_id] = list(depends_on)
            def visit(key, ancestors):
                if key in ancestors:
                    raise ValueError("Task dependency graph contains a cycle")
                if key not in graph:
                    raise ValueError("Unknown task dependency")
                for dependency in graph[key]:
                    visit(dependency, ancestors | {key})
            visit(task_id, set())
            changes["depends_on"] = list(dict.fromkeys(depends_on))
        for name, value in changes.items():
            setattr(task, name, value)
        if mode_workflow is not None:
            task.mode_workflow = dict(mode_workflow)
        if title is not None:
            task.title = str(title).strip()
        if description is not None:
            task.user_request = str(description).strip()
            task.normalized_goal = str(description).strip()
        if priority is not None:
            task.priority = int(priority)
        if progress is not None:
            task.aggregate_progress = str(progress)
        if owner_agent_id is not None:
            task.owner_agent_id = str(owner_agent_id)
        if plan is not None:
            task.plan = list(plan)
        if acceptance_criteria is not None:
            task.acceptance_criteria = list(acceptance_criteria)
        if blockers is not None:
            task.blockers = list(blockers)
        if crossed_off is not None:
            task.crossed_off = bool(crossed_off)
        if status is not None and status != task.status:
            self.update_status(task_id, status, reason=status_reason)
        else:
            task.updated_at = utc_now()
            self._record("task.updated", {"task_id": task_id})
            self.save()
        return task

    def delete_task(self, task_id: str, *, cascade: bool = True) -> None:
        """Safely delete a task and clean up dependencies and parent/child links."""
        task = self.tasks.get(task_id) or self.store.repository.get_task_or_none(task_id)
        if task is None:
            return
        if cascade and task.child_task_ids:
            for child_id in list(task.child_task_ids):
                self.delete_task(child_id, cascade=True)
        if task.parent_task_id and task.parent_task_id in self.tasks:
            parent = self.tasks[task.parent_task_id]
            if task_id in parent.child_task_ids:
                parent.child_task_ids.remove(task_id)
                parent.updated_at = utc_now()
        for other_task in self.tasks.values():
            if task_id in other_task.depends_on:
                other_task.depends_on.remove(task_id)
                other_task.updated_at = utc_now()
        if task_id in self.tasks:
            del self.tasks[task_id]
        self.store.repository.delete_task(task_id)
        self._record("task.deleted", {"task_id": task_id})
        self.save()

    def add_subtask(
        self,
        parent_task_id: str,
        title: str = "",
        *,
        description: str = "",
        owner_agent_id: str | None = None,
        acceptance_criteria: list[str] | None = None,
        plan: list[str] | None = None,
        depends_on: list[str] | None = None,
        preferred_parallelism: str = "automatic",
        relation_type: str = "followup",
        integration_role: str = "",
    ) -> TaskBoardItem:
        """Add a subtask under a parent task with acceptance criteria and dependencies."""
        return self.create_child_task(
            parent_task_id,
            title=title,
            user_request=description,
            owner_agent_id=owner_agent_id,
            acceptance_criteria=acceptance_criteria,
            plan=plan,
            depends_on=depends_on,
            preferred_parallelism=preferred_parallelism,
            relation_type=relation_type,
            integration_role=integration_role,
        )

    def add_dependency(self, task_id: str, depends_on_task_id: str) -> None:
        """Add a prerequisite dependency to a task."""
        if task_id == depends_on_task_id:
            raise ValueError(f"Task {task_id} cannot depend on itself")
        task = self.get_task(task_id)
        _append_unique(task.depends_on, [depends_on_task_id])
        task.updated_at = utc_now()
        self._record("task.dependency_added", {"task_id": task_id, "depends_on": depends_on_task_id})
        self.save()

    def remove_dependency(self, task_id: str, depends_on_task_id: str) -> None:
        """Remove a dependency from a task."""
        task = self.get_task(task_id)
        if depends_on_task_id in task.depends_on:
            task.depends_on.remove(depends_on_task_id)
            task.updated_at = utc_now()
            self._record("task.dependency_removed", {"task_id": task_id, "depends_on": depends_on_task_id})
            self.save()

    @taskboard_write
    def update_status(self, task_id: str, status: TaskStatus, *, reason: str | None = None) -> None:
        task = self.get_task(task_id)
        if status == TaskStatus.DONE:
            if not task.wiring_required and task.integration_role != "wiring":
                task.wiring_outcome = "not_required"
            elif task.wiring_outcome not in {"mutation_applied", "already_integrated", "completed"}:
                task.wiring_outcome = "completed"
            self._validate_feature_completion(task)
        validate_transition(task, status, reason=reason)
        task.status = status
        task.updated_at = utc_now()
        if status == TaskStatus.DONE:
            if not task.wiring_required and task.integration_role != "wiring":
                task.wiring_outcome = "not_required"
            elif task.wiring_outcome not in {"mutation_applied", "already_integrated", "completed"}:
                task.wiring_outcome = "completed"
        elif status == TaskStatus.FAILED:
            task.wiring_outcome = "failed"
            if reason and not task.wiring_outcome_reason:
                task.wiring_outcome_reason = str(reason)
            if task.integration_role == "wiring" or (task.parent_task_id and task.parent_task_id in self.tasks):
                parent = self.tasks.get(task.parent_task_id) if task.parent_task_id else None
                if parent is not None and (task.integration_role == "wiring" or task.task_id in parent.required_wiring_task_ids):
                    parent.status = TaskStatus.FAILED
                    parent.wiring_outcome = "failed"
                    parent.wiring_outcome_reason = str(reason or task.wiring_outcome_reason or "")
                    parent.updated_at = utc_now()
                    self._record(
                        "task.updated",
                        {"task_id": parent.task_id, "status": TaskStatus.FAILED.value, "reason": parent.wiring_outcome_reason},
                    )
        elif status == TaskStatus.BLOCKED:
            if reason:
                self.add_blocker(task_id, reason, save=False)
            if task.wiring_outcome not in {"completed", "failed"}:
                task.wiring_outcome = "blocked"
        elif status in {TaskStatus.IN_PROGRESS, TaskStatus.WAITING_FOR_TOOLS, TaskStatus.NEEDS_REVIEW, TaskStatus.VERIFYING}:
            if task.wiring_outcome in {"pending", "incomplete"}:
                task.wiring_outcome = "running"
        elif status in {TaskStatus.CANCELLED, TaskStatus.SKIPPED}:
            if task.wiring_outcome in {"incomplete", "pending", "running"}:
                if not task.wiring_required and task.integration_role != "wiring":
                    task.wiring_outcome = "not_required"
                else:
                    task.wiring_outcome = "failed"
        self._record("task.updated", {"task_id": task_id, "status": status.value, "reason": reason})
        self.save()

    def record_integration_evidence(
        self,
        task_id: str,
        path: list[str],
        *,
        summary: str = "",
        source_references: list[str] | None = None,
        observable_result: str = "",
        verification_source: str = "",
        reviewer: str = "",
    ) -> None:
        task = self.get_task(task_id)
        normalized = [str(item).strip() for item in path if str(item).strip()]
        if len(normalized) < 3:
            raise ValueError("integration evidence requires an entrypoint, reachable capability, and observable result")
        sources = [str(item).strip() for item in (source_references or []) if str(item).strip()]
        if not sources:
            raise ValueError("integration evidence requires repository or tool source references")
        if not str(observable_result or summary).strip():
            raise ValueError("integration evidence requires an observable result")
        task.integration_evidence = normalized
        record = {
            "entrypoint": normalized[0],
            "evidence_path": normalized,
            "path": normalized,
            "summary": summary,
            "source_references": sources,
            "observable_result": str(observable_result or summary).strip(),
            "verification_source": verification_source,
            "reviewer": reviewer,
            "recorded_at": utc_now().isoformat(),
        }
        task.integration_evidence_records.append(record)
        task.integration_verified = True
        task.runtime_reachability_verified = True
        if summary:
            task.evidence.append(f"Integration verification: {summary}")
        task.updated_at = utc_now()
        self._record("task.integration_evidence_recorded", {"task_id": task_id, "record": record})
        self.save()

    def _validate_feature_completion(self, task: TaskBoardItem) -> None:
        """Enforce strict implementation-to-runtime completion invariants."""
        if task.integration_role == "wiring":
            if task.runtime_reachability_verified and task.integration_evidence_records:
                task.integration_verified = True
                task.implementation_verified = True
            if not task.implementation_verified:
                raise InvalidTaskTransition("INCOMPLETE_FEATURE_WIRING: wiring implementation verification is absent")
            if task.wiring_outcome not in {"mutation_applied", "already_integrated", "completed", "running"}:
                raise InvalidTaskTransition("INCOMPLETE_FEATURE_WIRING: wiring outcome is unproven")
            if not task.integration_verified or not task.runtime_reachability_verified:
                raise InvalidTaskTransition("INCOMPLETE_FEATURE_WIRING: wiring runtime reachability evidence is absent")
            if not task.verification_provenance:
                raise InvalidTaskTransition("INCOMPLETE_FEATURE_WIRING: child verification provenance is absent")
            if not task.integration_evidence_records or not all(
                record.get("source_references") and record.get("observable_result")
                for record in task.integration_evidence_records
            ):
                raise InvalidTaskTransition("INCOMPLETE_FEATURE_WIRING: wiring evidence provenance is absent")
        if task.implementation_targets and not str(task.wiring_reason or "").strip():
            raise InvalidTaskTransition(
                "INCOMPLETE_FEATURE_WIRING: planner did not explain why wiring is unnecessary"
            )
        if task.integration_role == "wiring":
            return
        if not task.wiring_required:
            task.wiring_outcome = "not_required"
            return
        if not task.required_wiring_task_ids:
            raise InvalidTaskTransition(
                "INCOMPLETE_FEATURE_WIRING: wiring is required but no integration task exists"
            )
        missing = [
            dependency_id
            for dependency_id in task.required_wiring_task_ids
            if dependency_id not in self.tasks
            or self.tasks[dependency_id].status is not TaskStatus.DONE
        ]
        if missing:
            raise InvalidTaskTransition(
                "INCOMPLETE_FEATURE_WIRING: required integration tasks are incomplete: "
                + ", ".join(missing)
            )
        if not task.implementation_verified:
            raise InvalidTaskTransition("INCOMPLETE_FEATURE_WIRING: implementation verification is absent")
        if not task.integration_verified or not task.runtime_reachability_verified:
            raise InvalidTaskTransition("INCOMPLETE_FEATURE_WIRING: runtime reachability evidence is absent")
        if not task.integration_evidence_records or not all(
            record.get("source_references") and record.get("observable_result")
            for record in task.integration_evidence_records
        ):
            raise InvalidTaskTransition("INCOMPLETE_FEATURE_WIRING: runtime evidence provenance is absent")
        task.wiring_outcome = "completed"

    @taskboard_write
    def project_supervisor_completion(
        self,
        task_id: str,
        *,
        supervisor_task: Any,
        verification_evidence: dict[str, Any],
    ) -> None:
        """Project one already-persisted supervisor completion into TaskBoard."""
        task = self.get_task(task_id)
        raw_state = getattr(supervisor_task, "state", "")
        state = str(getattr(raw_state, "value", raw_state))
        raw_verification = getattr(supervisor_task, "verification_status", "")
        verification = str(getattr(raw_verification, "value", raw_verification))
        if verification in {"succeeded", "completed"}:
            verification = "passed"
        if state != "completed" or verification != "passed":
            raise ValueError("supervisor projection cannot advertise an unverified completion")
        task.supervisor_execution_id = str(
            getattr(supervisor_task, "execution_id", "")
            or getattr(supervisor_task, "task_id", "")
        )
        task.supervisor_state = state
        task.supervisor_state_version = int(getattr(supervisor_task, "state_version", 0))
        task.supervisor_verification_evidence = dict(verification_evidence)
        task.verification_status = verification
        if not task.wiring_required and task.integration_role != "wiring":
            task.wiring_outcome = "not_required"
        elif task.wiring_outcome not in {"mutation_applied", "already_integrated", "completed"}:
            task.wiring_outcome = "completed"
        # Projection repair may replace a stale terminal TaskBoard status after
        # a crash. This is not an independent task transition: the durable
        # supervisor record supplied above is authoritative.
        if task.status is not TaskStatus.VERIFYING:
            task.status = TaskStatus.VERIFYING
        self._validate_feature_completion(task)
        validate_transition(task, TaskStatus.DONE, reason="supervisor completion projected")
        task.status = TaskStatus.DONE
        task.crossed_off = True
        if not task.wiring_required and task.integration_role != "wiring":
            task.wiring_outcome = "not_required"
        elif task.wiring_outcome not in {"mutation_applied", "already_integrated"}:
            task.wiring_outcome = "completed"
        task.updated_at = utc_now()
        self._record(
            "task.supervisor_completion_projected",
            {"task_id": task_id, "supervisor_state_version": task.supervisor_state_version},
        )
        self.save()

    def reopen(self, task_id: str, *, reason: str) -> None:
        """Requeue a stopped task so the same identity can continue incomplete work.

        FAILED, BLOCKED, CANCELLED, and unverified/reopened DONE tasks may reopen
        under a model-directed recovery or replanning decision so the job can restart
        without inventing a new root identity.
        """
        task = self.get_task(task_id)
        if task.status not in {TaskStatus.FAILED, TaskStatus.BLOCKED, TaskStatus.CANCELLED, TaskStatus.DONE}:
            raise ValueError(f"task {task_id} is not in a reopenable state")
        task.status = TaskStatus.QUEUED
        task.crossed_off = False
        task.blockers = []
        task.wiring_outcome = "pending"
        task.wiring_outcome_reason = ""
        task.updated_at = utc_now()
        self._record("task.reopened", {"task_id": task_id, "reason": reason})
        self.save()

    def mark_completed(
        self,
        task_id: str,
        *,
        evidence: str | None = None,
        result_summary: str | None = None,
        cross_off: bool = True,
    ) -> None:
        """Mark a task completed and optionally record completion evidence and checklist cross-off."""
        task = self.get_task(task_id)
        if cross_off:
            task.crossed_off = True
        ev = evidence or result_summary
        if ev:
            self.add_evidence(task_id, str(ev))
        if task.status != TaskStatus.DONE:
            self.update_status(task_id, TaskStatus.DONE, reason=ev or "task marked completed")

    def mark_crossed_off(self, task_id: str, crossed_off: bool = True) -> None:
        """Toggle checklist crossing off without falsely asserting independent verification."""
        task = self.get_task(task_id)
        task.crossed_off = bool(crossed_off)
        task.updated_at = utc_now()
        self._record("task.crossed_off", {"task_id": task_id, "crossed_off": task.crossed_off})
        self.save()

    def verify_task(
        self,
        task_id: str,
        *,
        evidence: dict[str, Any] | str = "",
        verifier: str = "verifier",
        commands_run: list[str] | None = None,
        commands: list[str] | None = None,
        passed: bool = True,
        summary: str = "",
    ) -> VerificationResult:
        """Verify task completion against acceptance criteria and record independent evidence."""
        task = self.get_task(task_id)
        ev_dict = evidence if isinstance(evidence, dict) else {}
        if passed and not (task.supervisor_execution_id and task.supervisor_state == "completed"
                           and task.supervisor_verification_evidence.get("verification")
                           and task.supervisor_verification_evidence.get("result_id")):
            raise InvalidTaskTransition("Passing verification requires a durable supervisor verification result")
        summary_text = summary or (str(evidence) if isinstance(evidence, str) and evidence else str(ev_dict.get("summary") or "verification completed"))
        failures = list(ev_dict.get("failures", [])) if not passed and ev_dict.get("failures") else ([] if passed else [summary_text])
        actual_commands = commands_run or commands or ev_dict.get("commands_run") or []
        v_result = VerificationResult(
            verification_id=f"ver_{task_id}_{len(task.verification_results) + 1}",
            task_id=task_id,
            verified_by_agent_id=verifier,
            commands_run=list(actual_commands),
            passed=bool(passed),
            summary=summary_text,
            failures=failures,
            risks=list(ev_dict.get("risks", [])),
            execution_job_ids=list(ev_dict.get("execution_job_ids", [])),
        )
        task.verification_results.append(v_result)
        task.verification_status = "passed" if passed else "failed"
        task.implementation_verified = bool(passed)
        task.integration_verified = bool(passed)
        if ev_dict:
            task.verification_provenance = dict(ev_dict)
        if passed:
            task.evidence.append(f"Verification passed: {summary_text}")
            if task.status not in {TaskStatus.DONE, TaskStatus.CANCELLED}:
                self.update_status(task_id, TaskStatus.VERIFYING, reason=f"Verification passed: {summary_text}")
                self.update_status(task_id, TaskStatus.DONE, reason=f"Verification passed: {summary_text}")
        else:
            fail_msg = f"Verification failed: {summary_text}"
            _append_unique(task.blockers, [fail_msg])
            task.status = TaskStatus.FAILED
            task.updated_at = utc_now()
            self._record("task.verification_failed", {"task_id": task_id, "summary": summary_text})
            self.save()
        self._record("verification.finished", {"task_id": task_id, "result": serialize(v_result)})
        self.save()
        return v_result

    def mark_blocked(self, task_id: str, *, reason: str) -> None:
        """Mark task blocked with an explanatory reason."""
        self.update_status(task_id, TaskStatus.BLOCKED, reason=reason)

    def mark_skipped(self, task_id: str, *, reason: str = "") -> None:
        """Mark task skipped with an explanatory reason."""
        self.update_status(task_id, TaskStatus.SKIPPED, reason=reason or "skipped by plan")

    def mark_cancelled(self, task_id: str, *, reason: str = "") -> None:
        """Mark task cancelled."""
        self.update_status(task_id, TaskStatus.CANCELLED, reason=reason or "cancelled by user or supervisor")

    def get_progress(self, root_task_id: str | None = None) -> TaskBoardProgress:
        """Return live authoritative task progress metrics and items."""
        target = self.list_tasks(root_task_id=root_task_id) if root_task_id else list(self.tasks.values())
        total = len(target)
        completed = sum(1 for t in target if t.status == TaskStatus.DONE or getattr(t, "crossed_off", False))
        verified = sum(1 for t in target if t.verification_status == "passed")
        crossed_off = sum(1 for t in target if getattr(t, "crossed_off", False))
        in_progress = sum(1 for t in target if t.status in {TaskStatus.IN_PROGRESS, TaskStatus.VERIFYING})
        blocked = sum(1 for t in target if t.status == TaskStatus.BLOCKED)
        pending = sum(1 for t in target if t.status in {TaskStatus.NEW, TaskStatus.QUEUED, TaskStatus.WAITING_FOR_TOOLS})
        percent = round((completed / total) * 100, 1) if total > 0 else 0.0
        return TaskBoardProgress({
            "root_task_id": root_task_id,
            "total_tasks": total,
            "completed_tasks": completed,
            "verified_tasks": verified,
            "crossed_off_tasks": crossed_off,
            "in_progress_tasks": in_progress,
            "blocked_tasks": blocked,
            "pending_tasks": pending,
            "percent_complete": percent,
            "tasks": [
                {
                    "task_id": t.task_id,
                    "title": t.title,
                    "status": t.status.value,
                    "crossed_off": getattr(t, "crossed_off", False),
                    "verification_status": t.verification_status,
                    "implementation_verified": t.implementation_verified,
                    "blockers": list(t.blockers),
                    "depends_on": list(t.depends_on),
                    "child_task_ids": list(t.child_task_ids),
                }
                for t in target
            ],
        })

    @taskboard_write
    def assign(self, task_id: str, agent_id: str) -> None:
        task = self.get_task(task_id)
        _append_unique(task.assigned_agent_ids, [agent_id])
        task.updated_at = utc_now()
        self._record("task.assigned", {"task_id": task_id, "agent_id": agent_id})
        self.save()
        try:
            from mana_agent.multi_agent.communication.broadcast import publish_board_change
            publish_board_change(
                root=self.store.root if hasattr(self.store, "root") else ".",
                producer="taskboard", topic="task", event_type="task.assigned",
                task_id=task_id, root_task_id=task.root_task_id or task_id,
                payload={"agent_id": agent_id},
            )
        except Exception:
            pass

    def assign_subagent(self, task_id: str, subagent_id: str) -> None:
        task = self.get_task(task_id)
        _append_unique(task.assigned_subagent_ids, [subagent_id])
        task.updated_at = utc_now()
        self._record("task.subagent_assigned", {"task_id": task_id, "subagent_id": subagent_id})
        self.save()

    def add_assumption(self, task_id: str, assumption: str) -> None:
        self._add_text(task_id, "assumptions", assumption)

    def add_decision(self, task_id: str, decision: DecisionRecord | str) -> None:
        task = self.get_task(task_id)
        decision_id = decision.decision_id if isinstance(decision, DecisionRecord) else str(decision)
        _append_unique(task.decision_ids, [decision_id])
        task.updated_at = utc_now()
        self._record("decision.recorded", {"task_id": task_id, "decision": serialize(decision)})
        self.save()

    def add_evidence(self, task_id: str, evidence: str) -> None:
        self._add_text(task_id, "evidence", evidence)

    def add_learning_reference(self, task_id: str, memory_id: str) -> None:
        """Associate a GlobalMemory learning record ID with this task without duplicating storage."""
        task = self.get_task(task_id)
        _append_unique(task.learning_references, [memory_id])
        task.updated_at = utc_now()
        self._record("learning.referenced", {"task_id": task_id, "memory_id": memory_id})
        self.save()

    def add_blocker(self, task_id: str, blocker: str, *, save: bool = True) -> None:
        self._add_text(task_id, "blockers", blocker, save=save)

    def add_discussion(self, task_id: str, discussion_id: str) -> None:
        task = self.get_task(task_id)
        _append_unique(task.discussion_ids, [discussion_id])
        task.updated_at = utc_now()
        self._record("discussion.opened", {"task_id": task_id, "discussion_id": discussion_id})
        self.save()

    def add_files_to_inspect(self, task_id: str, files: list[str]) -> None:
        self._add_many(task_id, "files_to_inspect", files)

    def add_files_touched(self, task_id: str, files: list[str]) -> None:
        self._add_many(task_id, "files_touched", files)

    def add_queue_job(self, task_id: str, job_id: str) -> None:
        self._add_many(task_id, "queue_job_ids", [job_id])

    def add_verification_queue_job(self, task_id: str, job_id: str) -> None:
        self._add_many(task_id, "verification_queue_job_ids", [job_id])

    @taskboard_write
    def record_budget(self, task_id: str, record: dict[str, Any]) -> None:
        task = self.get_task(task_id)
        payload = dict(record)
        task.budget_records.append(payload)
        agent_id = str(payload.get("agent_id") or payload.get("requested_by_agent_id") or "")
        queue_job_id = str(payload.get("queue_job_id") or "")
        reserved = int(payload.get("budget_reserved_tokens") or payload.get("budget_reserved") or 0)
        used = int(payload.get("budget_used_tokens") or payload.get("budget_used") or 0)
        if reserved:
            task.budget_reserved_tokens += reserved
            task.budget_remaining_tokens += reserved
        if used:
            task.budget_used_tokens += used
            task.budget_remaining_tokens = max(0, task.budget_reserved_tokens - task.budget_used_tokens)
        if agent_id:
            task.cost_by_agent_id[agent_id] = int(task.cost_by_agent_id.get(agent_id, 0)) + used
        if queue_job_id:
            task.cost_by_queue_job_id[queue_job_id] = int(task.cost_by_queue_job_id.get(queue_job_id, 0)) + used
        task.updated_at = utc_now()
        self._record("budget.recorded", {"task_id": task_id, "record": payload})
        self.save()

    def record_hierarchy_violation(self, task_id: str, violation: dict[str, Any]) -> None:
        task = self.get_task(task_id)
        payload = dict(violation)
        task.hierarchy_violations.append(payload)
        task.status = TaskStatus.BLOCKED
        task.updated_at = utc_now()
        self._record("hierarchy_violation", {"task_id": task_id, **payload})
        self.save()

    def record_tool_event(self, task_id: str, event: dict[str, Any]) -> None:
        task = self.get_task(task_id)
        payload = dict(event)
        event_type = str(payload.get("type") or "tool.event")
        if event_type != "tool.started":
            task.actual_tool_events.append(payload)
            worker_id = str(payload.get("agent_id") or payload.get("executed_by_worker_agent_id") or "")
            if worker_id:
                task.executed_by_worker_agent_id = worker_id
        task.updated_at = utc_now()
        self._record(event_type, {"task_id": task_id, **payload})
        self.save()

    def add_verification_result(self, task_id: str, result: VerificationResult) -> None:
        task = self.get_task(task_id)
        task.verification_results.append(result)
        task.updated_at = utc_now()
        self._record("verification.finished", {"task_id": task_id, "result": serialize(result)})
        self.save()

    def add_handoff(self, task_id: str, handoff: HandoffRecord) -> None:
        task = self.get_task(task_id)
        task.handoff_records.append(handoff)
        task.updated_at = utc_now()
        self._record("handoff.created", handoff)
        self.save()

    def compact_context(self, task_id: str, token_budget: int = 1200) -> str:
        task = self.get_task(task_id)
        lines = [
            f"Task {task.task_id}: {task.title}",
            f"Status: {task.status.value}",
            f"Goal: {task.normalized_goal}",
        ]
        for label, values in (
            ("Plan", task.plan),
            ("Acceptance", task.acceptance_criteria),
            ("Evidence", task.evidence),
            ("Blockers", task.blockers),
            ("Assumptions", task.assumptions),
        ):
            if values:
                lines.append(f"{label}:")
                lines.extend(f"- {item}" for item in values)
        text = "\n".join(lines)
        if estimate_value_tokens(text) <= max(1, int(token_budget)):
            return text
        store = ContextArtifactStore()
        envelope = compress_tool_result(
            text,
            tool_name="taskboard_context",
            store=store,
            session_id=task.session_id,
            repository_id=task.primary_repository_id,
            workspace_id=task.workspace_id,
        )
        task.memory_status["context_compaction"] = {
            "artifact_ref": envelope.artifact_ref.artifact_id,
            "artifact_hash": envelope.content_hash,
            "lossless_source_available": True,
        }
        task.updated_at = utc_now()
        self.save()
        return render_envelope(envelope)

    @taskboard_write
    def save(self) -> None:
        notifications = []
        snapshots = {}
        with self._save_lock:
            for task in self.tasks.values():
                before = json.dumps(serialize(task), sort_keys=True, default=str)
                if self._persisted_snapshots.get(task.task_id) == before:
                    continue
                self.store.repository.save_task(task)
                self._persisted_snapshots[task.task_id] = json.dumps(serialize(task), sort_keys=True, default=str)
                snapshot = (str(task.status), task.aggregate_progress, tuple(task.plan), tuple(task.blockers), task.owner_agent_id, task.row_version)
                if self._activity_snapshots.get(task.task_id) != snapshot:
                    snapshots[task.task_id] = snapshot
                    summary_source = "agent" if task.aggregate_progress or task.blockers else "observable"
                    if summary_source != "observable":
                        evidence_status = "unverified"
                    elif task.verification_status == "passed":
                        evidence_status = "verified"
                    elif task.status in {TaskStatus.DONE, TaskStatus.FAILED, TaskStatus.BLOCKED, TaskStatus.CANCELLED}:
                        evidence_status = "observed"
                    else:
                        evidence_status = "attempted"
                    notifications.append({
                        "type": "task.updated", "task_id": task.task_id,
                        "root_task_id": task.root_task_id or task.task_id, "parent_task_id": task.parent_task_id,
                        "agent_id": task.owner_agent_id or "main", "title": task.title,
                        "status": task.status.value, "summary": "; ".join(task.blockers) if task.blockers else task.aggregate_progress,
                        "operation_id": f"{task.task_id}:taskboard",
                        "metadata": {"summary_source": summary_source,
                                     "evidence_status": evidence_status},
                        "conversation_id": task.session_id or "", "repository_id": task.primary_repository_id or "",
                    })
            self._activity_snapshots.update(snapshots)
        # Emission follows successful storage and is never a new task transition.
        from mana_agent.services.execution_event_hub import get_execution_event_hub
        from mana_agent.services.activity_context import current_activity_context
        context = current_activity_context()
        for notification in notifications:
            try:
                if context is not None:
                    notification["execution_id"] = context.execution_id
                    notification["conversation_id"] = notification["conversation_id"] or context.conversation_id
                    notification["repository_id"] = notification["repository_id"] or context.repository_id
                    notification["attempt_id"] = context.attempt_id
                    notification["attempt_generation"] = context.attempt_generation
                with context.publication() if context else nullcontext():
                    get_execution_event_hub().publish(notification, authoritative=True)
                try:
                    from mana_agent.multi_agent.communication.broadcast import publish_board_change
                    publish_board_change(
                        root=self.store.root if hasattr(self.store, "root") else ".",
                        producer="taskboard", topic="task", event_type="task.updated",
                        task_id=notification["task_id"],
                        root_task_id=notification.get("root_task_id") or notification["task_id"],
                        payload={"status": notification.get("status"), "summary": notification.get("summary")},
                        revision=str(notification.get("metadata") or {}),
                    )
                except Exception:
                    logger.debug("TaskBoard broadcast projection unavailable", exc_info=True)
            except Exception:
                # TaskBoard remains authoritative even if the view is unavailable.
                logger.debug("TaskBoard activity projection unavailable", exc_info=True)

    def load(self) -> None:
        self.tasks = {task.task_id: task for task in self.store.repository.list_tasks()}
        self._persisted_snapshots = {key: json.dumps(serialize(task), sort_keys=True, default=str)
                                     for key, task in self.tasks.items()}

    @taskboard_write
    def _add_text(self, task_id: str, field_name: str, value: str, *, save: bool = True) -> None:
        if not str(value or "").strip():
            return
        task = self.get_task(task_id)
        _append_unique(getattr(task, field_name), [value])
        task.updated_at = utc_now()
        self._record("task.updated", {"task_id": task_id, field_name: value})
        if save:
            self.save()

    @taskboard_write
    def _add_many(self, task_id: str, field_name: str, values: list[str]) -> None:
        task = self.get_task(task_id)
        _append_unique(getattr(task, field_name), values)
        task.updated_at = utc_now()
        self._record("task.updated", {"task_id": task_id, field_name: values})
        self.save()

    def _record(self, event_type: str, payload: Any) -> None:
        self.store.append_history({"event_type": event_type, "payload": serialize(payload), "created_at": utc_now()})
