"""Structured decomposition and bounded DAG execution for compound gateway turns."""

from __future__ import annotations

import contextvars
import json
import time
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from threading import Event
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

from mana_agent.llm.messages import UserMessage, SystemMessage
from pydantic import BaseModel, ConfigDict, Field, GetJsonSchemaHandler, model_validator
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import CoreSchema

from mana_agent.coding.scheduler import repository_scopes_overlap
from mana_agent.evals.ids import stable_hash
from mana_agent.evals.recorder import record_current
from mana_agent.multi_agent.core.types import TaskStatus
from mana_agent.multi_agent.taskboard.taskboard import TaskBoard
from mana_agent.repository_evidence.models import EvidenceRequirement, relative_source
from mana_agent.utils.text import extract_model_text


MAX_MULTI_TASK_CHILDREN = 12
_EVIDENCE_TASK_KINDS = ("investigation", "understanding")


def _verified_completion(task) -> bool:
    evidence = task.supervisor_verification_evidence
    return (task.status == TaskStatus.DONE and task.supervisor_state == "completed"
            and task.verification_status == "passed" and bool(evidence.get("result_id"))
            and bool(evidence.get("verification")))


def _parallel_reads(left: MultiTaskItem, right: MultiTaskItem) -> bool:
    # Only these child kinds enter the host's read-only investigation route.
    # Other children have unknown effects before their own admission.
    return (left.task_kind in _EVIDENCE_TASK_KINDS and right.task_kind in _EVIDENCE_TASK_KINDS
            and "sequential" not in {left.preferred_parallelism, right.preferred_parallelism}
            and not repository_scopes_overlap(left.investigation_scope, right.investigation_scope))


@contextmanager
def taskboard_wakeup(root_task_id):
    """Wake the existing executor on relevant task/evidence events, coalescing updates."""
    from mana_agent.services.execution_event_hub import get_execution_event_hub
    wakeup = Event()
    def changed(event):
        if root_task_id in (event.get("root_task_id"), event.get("parent_task_id"), event.get("task_id")):
            kind = event.get("type") or event.get("event_type")
            if kind in {"task.updated", "task.created", "task.cancelled"} or (event.get("metadata") or {}).get("evidence_id"):
                wakeup.set()
    unsubscribe = get_execution_event_hub().subscribe_all(changed)
    try:
        yield wakeup
    finally:
        unsubscribe()


class MultiTaskError(RuntimeError):
    """A compound-task model decision was missing, invalid, or unsafe."""


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class MultiTaskItem(_StrictModel):
    local_id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=200)
    request: str = Field(min_length=1)
    depends_on: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(min_length=1)
    preferred_parallelism: Literal["parallel", "sequential", "automatic"] = "automatic"
    reason: str = Field(min_length=1)
    task_kind: Literal["general", "investigation", "understanding", "implementation", "integration", "verification"] = "general"
    investigation_scope: list[str] = Field(default_factory=list)
    evidence_requirements: list[EvidenceRequirement] = Field(default_factory=list)

    @classmethod
    def __get_pydantic_json_schema__(
        cls, schema: CoreSchema, handler: GetJsonSchemaHandler,
    ) -> JsonSchemaValue:
        child = handler.resolve_ref_schema(handler(schema))
        if handler.mode != "validation":
            return child

        # Express the same condition as local validation in provider-compatible branches.
        fields = child["properties"]
        kind = fields["task_kind"]
        ordinary = {
            **child,
            "properties": {
                **fields,
                "task_kind": {**kind, "enum": [value for value in kind["enum"] if value not in _EVIDENCE_TASK_KINDS]},
            },
        }
        read_only = {
            **child,
            "properties": {
                **fields,
                "task_kind": {"type": "string", "enum": list(_EVIDENCE_TASK_KINDS)},
                "investigation_scope": {**fields["investigation_scope"], "minItems": 1},
                "evidence_requirements": {**fields["evidence_requirements"], "minItems": 1},
            },
            "required": [*child["required"], "task_kind", "investigation_scope", "evidence_requirements"],
        }
        return {"anyOf": [ordinary, read_only]}

    @model_validator(mode="after")
    def validate_item(self) -> "MultiTaskItem":
        self.local_id = self.local_id.strip()
        self.title = self.title.strip()
        self.request = self.request.strip()
        self.reason = self.reason.strip()
        self.depends_on = [item.strip() for item in self.depends_on]
        self.acceptance_criteria = [item.strip() for item in self.acceptance_criteria if item.strip()]
        if not all((self.local_id, self.title, self.request, self.reason)) or not self.acceptance_criteria:
            raise ValueError("child fields and acceptance criteria must be meaningful")
        self.investigation_scope = [relative_source(path) for path in self.investigation_scope]
        if self.task_kind in _EVIDENCE_TASK_KINDS and (not self.investigation_scope or not self.evidence_requirements):
            raise ValueError("Investigation and understanding tasks need bounded scope and evidence requirements")
        if len(set(self.depends_on)) != len(self.depends_on):
            raise ValueError(f"task {self.local_id!r} contains duplicate dependencies")
        if self.local_id in self.depends_on:
            raise ValueError(f"task {self.local_id!r} cannot depend on itself")
        return self


class MultiTaskPlan(_StrictModel):
    goal: str = Field(min_length=1)
    tasks: list[MultiTaskItem] = Field(min_length=2, max_length=MAX_MULTI_TASK_CHILDREN)
    final_acceptance_criteria: list[str] = Field(min_length=1)
    reason: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_graph(self) -> "MultiTaskPlan":
        identifiers = [task.local_id for task in self.tasks]
        if len(set(identifiers)) != len(identifiers):
            raise ValueError("multi-task local IDs must be unique")
        known = set(identifiers)
        for task in self.tasks:
            unknown = set(task.depends_on) - known
            if unknown:
                raise ValueError(
                    f"task {task.local_id!r} references unknown dependencies: {', '.join(sorted(unknown))}"
                )
        visiting: set[str] = set()
        visited: set[str] = set()
        graph = {task.local_id: task.depends_on for task in self.tasks}

        def visit(node: str) -> None:
            if node in visiting:
                raise ValueError("multi-task dependency graph contains a cycle")
            if node in visited:
                return
            visiting.add(node)
            for dependency in graph[node]:
                visit(dependency)
            visiting.remove(node)
            visited.add(node)

        for identifier in identifiers:
            visit(identifier)
        self.goal = self.goal.strip()
        self.reason = self.reason.strip()
        self.final_acceptance_criteria = [
            item.strip() for item in self.final_acceptance_criteria if item.strip()
        ]
        if not self.goal or not self.reason or not self.final_acceptance_criteria:
            raise ValueError("goal, reason, and final acceptance criteria are required")
        return self


MULTI_TASK_DECOMPOSITION_PROMPT = """You are Mana-Agent's compound-task planner.
Return only a strict MultiTaskPlan for the complete user request. Create two to twelve meaningful
children, each with its own execution lifecycle and acceptance criteria. Preserve every user
constraint. Dependencies must reference local_id values and require successful prerequisites. Keep
independent work independent. Do not combine unrelated operations. Do not invent credentials,
recipients, URLs, repositories, approvals, destructive actions, or missing values. Each child will
be independently entry-routed and capability-checked after this decision; do not choose routes or
tools here. Documentation inspection, integration persistence, and execution against that same API
form one atomic child rather than independently completable children. A child is complete only when
its acceptance criteria are met; a prose explanation that an intended action was not executed is a
blocker, not completion. Use investigation and understanding only for standalone read-only deliverables
requested by the user. For either kind, provide a nonempty investigation_scope of canonical repository-relative
paths and at least one evidence_requirements record with a requirement_id, objective, and acceptance_criteria.
Set the evidence field inside a requirement to [] when there are no existing evidence references.
Keep the diagnosis, reads, and searches needed to fix a reported bug in the implementation child for that fix.
Coding owns its own scoped inspection, including reads needed for wiring. Avoid equivalent child
objectives and overlapping independent investigations unless each has different acceptance evidence.
This is decomposition only, never execution or a prose answer.
"""


@dataclass(slots=True)
class MultiTaskChildResult:
    local_id: str
    task_id: str
    title: str
    route: str
    status: str
    result: str = ""
    blocker: str = ""
    verification_status: str = ""
    changed_files: list[str] = field(default_factory=list)
    artifacts: list[str] = field(default_factory=list)
    approval_request_ids: list[str] = field(default_factory=list)
    payload: dict[str, Any] = field(default_factory=dict)


class MultiTaskOrchestrator:
    """Uses the existing TaskBoard and a bounded executor to run a validated DAG."""

    def __init__(self, *, llm: Any, taskboard: TaskBoard, maximum_concurrency: int = 4) -> None:
        self.llm = llm
        self.taskboard = taskboard
        self.maximum_concurrency = max(1, int(maximum_concurrency))

    def decompose(self, *, user_prompt: str, context: dict[str, Any]) -> MultiTaskPlan:
        if self.llm is None or not callable(getattr(self.llm, "generate_sync", None)):
            raise MultiTaskError(
                "Model decision failed: multi_task_decomposition. No fallback action was executed. "
                "Reason: decomposition model is unavailable."
            )
        request = {"user_prompt": user_prompt, "context": context, "maximum_children": MAX_MULTI_TASK_CHILDREN}
        messages = [
            SystemMessage(content=MULTI_TASK_DECOMPOSITION_PROMPT),
            UserMessage(content=json.dumps(request, ensure_ascii=False, sort_keys=True)),
        ]
        started = time.perf_counter()
        try:
            plan = self.llm.decide_sync(messages, MultiTaskPlan)
        except Exception as exc:
            record_current(
                "model.call.failed",
                {"boundary": "multi_task_decomposition", "error_type": type(exc).__name__, "error": str(exc)},
            )
            raise MultiTaskError(
                "Model decision failed: multi_task_decomposition. No fallback action was executed. "
                f"Reason: {exc}"
            ) from exc
        record_current(
            "model.decision",
            {
                "boundary": "multi_task_decomposition",
                "prompt_template": "MULTI_TASK_DECOMPOSITION_PROMPT",
                "prompt_hash": stable_hash(MULTI_TASK_DECOMPOSITION_PROMPT),
                "request_hash": stable_hash(request),
                "response": plan.model_dump(mode="json"),
                "usage": None,
                "latency_seconds": time.perf_counter() - started,
            },
        )
        return plan

    def create_children(self, *, root_task_id: str, plan: MultiTaskPlan) -> dict[str, str]:
        with self.taskboard.transaction():
            self.taskboard.refresh()
            mapping = self._persist_children(root_task_id, plan)
        record_current(
            "multi_task.children_persisted",
            {"root_task_id": root_task_id, "local_id_map": mapping,
             "duplicate_investigations": len(mapping) - len(set(mapping.values()))},
        )
        return mapping

    def _persist_children(self, root_task_id: str, plan: MultiTaskPlan) -> dict[str, str]:
        root = self.taskboard.get_task(root_task_id)
        plan_payload = plan.model_dump(mode="json")
        reusing_plan = root.routing_evidence.get("compound_plan") == plan_payload
        existing = dict(root.decomposition_id_map)
        for child in self.taskboard.list_tasks(parent_task_id=root_task_id):
            if child.decomposition_local_id:
                existing.setdefault(child.decomposition_local_id, child.task_id)
        mapping: dict[str, str] = {}
        items = {item.local_id: item for item in plan.tasks}
        equivalent: dict[str, str] = {}

        def persist(item: MultiTaskItem) -> str:
            if item.local_id in mapping:
                return mapping[item.local_id]
            dependencies = list(dict.fromkeys(persist(items[key]) for key in item.depends_on))
            requirements = [entry.model_dump(mode="json") for entry in item.evidence_requirements]
            key = stable_hash([item.request, item.task_kind, sorted(item.investigation_scope), item.acceptance_criteria,
                               requirements, sorted(dependencies), item.preferred_parallelism])
            existing_id = existing.get(item.local_id)
            if existing_id and existing_id in self.taskboard.tasks:
                current = self.taskboard.get_task(existing_id)
                if (current.parent_task_id != root_task_id or current.user_request != item.request
                        or current.acceptance_criteria != item.acceptance_criteria
                        or (not reusing_plan and current.depends_on != dependencies)
                        or current.preferred_parallelism != item.preferred_parallelism):
                    raise MultiTaskError("Saved child identity conflicts with its admitted request or prerequisites")
                if current.status == TaskStatus.NEW and current.task_kind == "general" and not current.evidence_requirements:
                    self._configure_child(existing_id, item)
                else:
                    # A running investigation can bind fresh evidence to its
                    # requirements. The requirement definitions stay fixed.
                    current_requirements = [EvidenceRequirement.model_validate(row).model_dump(mode="json", exclude={"evidence"})
                                            for row in current.evidence_requirements]
                    planned_requirements = [entry.model_dump(mode="json", exclude={"evidence"})
                                            for entry in item.evidence_requirements]
                    if (current.task_kind != item.task_kind or current.investigation_scope != item.investigation_scope
                            or current_requirements != planned_requirements):
                        raise MultiTaskError("Saved child identity conflicts with its admitted effect or scope")
                mapping[item.local_id] = existing_id
                if item.task_kind in _EVIDENCE_TASK_KINDS:
                    equivalent.setdefault(key, existing_id)
                return existing_id
            if item.task_kind in _EVIDENCE_TASK_KINDS and key in equivalent:
                mapping[item.local_id] = equivalent[key]
                return equivalent[key]
            child = self.taskboard.create_child_task(
                root_task_id,
                title=item.title,
                user_request=item.request,
                owner_agent_id=root.owner_agent_id,
                acceptance_criteria=item.acceptance_criteria,
                plan=[item.reason],
                decomposition_local_id=item.local_id,
                preferred_parallelism=item.preferred_parallelism,
                depends_on=dependencies,
            )
            self._configure_child(child.task_id, item)
            mapping[item.local_id] = child.task_id
            if item.task_kind in _EVIDENCE_TASK_KINDS:
                equivalent[key] = child.task_id
            return child.task_id

        for item in plan.tasks:
            persist(item)
        root = self.taskboard.get_task(root_task_id)
        root.acceptance_criteria = list(plan.final_acceptance_criteria)
        root.plan = [plan.reason]
        root.routing_evidence["compound_plan"] = plan_payload
        root.decomposition_id_map.update(mapping)
        root.child_task_ids = list(dict.fromkeys([*root.child_task_ids, *mapping.values()]))
        self.taskboard.save()
        return mapping

    def _configure_child(self, child_id: str, item: MultiTaskItem) -> None:
        self.taskboard.update_task(
            child_id, task_kind=item.task_kind, investigation_scope=item.investigation_scope,
            evidence_requirements=[requirement.model_dump(mode="json") for requirement in item.evidence_requirements],
        )

    def execute(
        self,
        *,
        root_task_id: str,
        plan: MultiTaskPlan,
        execute_child: Callable[[MultiTaskItem, str], MultiTaskChildResult],
        is_cancelled: Callable[[], bool] | None = None,
        cancel_investigation: Callable[[str], bool] | None = None,
    ) -> list[MultiTaskChildResult]:
        mapping = self.create_children(root_task_id=root_task_id, plan=plan)
        by_id = {item.local_id: item.model_copy(deep=True) for item in plan.tasks
                 if item.local_id == self.taskboard.get_task(mapping[item.local_id]).decomposition_local_id}
        mapping = {local_id: mapping[local_id] for local_id in by_id}
        results: dict[str, MultiTaskChildResult] = {}
        running: dict[Future[MultiTaskChildResult], str] = {}
        pending = set(by_id)
        cancellation_sent = set()
        persisted_statuses = {
            TaskStatus.DONE: "completed",
            TaskStatus.SKIPPED: "skipped",
            TaskStatus.CANCELLED: "cancelled",
            TaskStatus.FAILED: "failed",
            TaskStatus.BLOCKED: "blocked",
            TaskStatus.WAITING_FOR_TOOLS: "awaiting_approval",
        }
        with taskboard_wakeup(root_task_id) as wakeup, ThreadPoolExecutor(max_workers=self.maximum_concurrency, thread_name_prefix="mana-multi-task") as pool:
            while True:
                wakeup.clear()
                self.taskboard.refresh()
                current_tasks = self.taskboard.list_tasks(parent_task_id=root_task_id)
                reverse = {task_id: local_id for local_id, task_id in mapping.items()}
                for task in current_tasks:
                    if task.task_id in reverse:
                        continue
                    local_id = task.decomposition_local_id
                    # TaskBoard evidence keys can exceed the model's local ID
                    # limit. The durable child ID also disambiguates reused keys.
                    if not local_id or len(local_id) > 64 or local_id in by_id:
                        local_id = task.task_id
                    if local_id in by_id:
                        raise MultiTaskError("A TaskBoard child conflicts with an admitted execution identity")
                    mapping[local_id] = task.task_id
                    reverse[task.task_id] = local_id
                    try:
                        by_id[local_id] = MultiTaskItem(local_id=local_id, title=task.title, request=task.user_request,
                            acceptance_criteria=task.acceptance_criteria, reason="Model-directed TaskBoard update",
                            task_kind=task.task_kind, investigation_scope=task.investigation_scope,
                            evidence_requirements=task.evidence_requirements,
                            preferred_parallelism=task.preferred_parallelism)
                    except ValueError as exc:
                        raise MultiTaskError(f"TaskBoard child {task.task_id} needs a valid scope and acceptance contract") from exc
                    pending.add(local_id)
                # A settling child may have published a new ready sibling.
                # Always refresh once more before concluding the graph is done.
                if not pending and not running:
                    break
                for local_id in list(pending):
                    task = self.taskboard.get_task(mapping[local_id])
                    unknown = [dep for dep in task.depends_on if dep not in reverse]
                    if unknown:
                        raise MultiTaskError("A dynamic task dependency is outside this admitted task graph")
                    by_id[local_id].depends_on = [reverse[dep] for dep in task.depends_on]
                    status = persisted_statuses.get(task.status)
                    if status is not None:
                        blocker = "; ".join(task.blockers)
                        if status == "completed" and not _verified_completion(task):
                            status, blocker = "blocked", "Saved task lacks durable supervisor verification"
                        results[local_id] = MultiTaskChildResult(
                            local_id, task.task_id, task.title, task.entry_route, status,
                            result=task.result_summary, blocker=blocker, verification_status=task.verification_status,
                            changed_files=list(task.files_touched), artifacts=list(task.output_artifacts),
                            approval_request_ids=list(task.approval_request_ids),
                        )
                        pending.remove(local_id)
                if is_cancelled and is_cancelled():
                    if cancel_investigation:
                        for local_id in running.values():
                            if (by_id[local_id].task_kind in _EVIDENCE_TASK_KINDS
                                    and local_id not in cancellation_sent and cancel_investigation(mapping[local_id])):
                                cancellation_sent.add(local_id)
                    for local_id in sorted(pending):
                        task_id = mapping[local_id]
                        task = self.taskboard.get_task(task_id)
                        if task.status not in {TaskStatus.CANCELLED, TaskStatus.DONE}:
                            self.taskboard.update_status(task_id, TaskStatus.CANCELLED)
                        results[local_id] = MultiTaskChildResult(
                            local_id, task_id, by_id[local_id].title, task.entry_route, "cancelled",
                            blocker="root task was cancelled",
                        )
                    pending.clear()
                made_progress = False
                for local_id in [key for key in by_id if key in pending]:
                    item = by_id[local_id]
                    # If any dependency is still in flight or not yet evaluated, wait
                    if any(dependency not in results for dependency in item.depends_on):
                        continue
                    # If an explicit cancellation occurred, mark cancelled
                    cancelled_deps = [
                        dep for dep in item.depends_on
                        if dep in results and results[dep].status == "cancelled"
                    ]
                    if cancelled_deps:
                        reason = "cancelled by prerequisite(s): " + ", ".join(cancelled_deps)
                        task_id = mapping[local_id]
                        self.taskboard.update_status(task_id, TaskStatus.CANCELLED, reason=reason)
                        results[local_id] = MultiTaskChildResult(
                            local_id, task_id, item.title, "", "cancelled", blocker=reason
                        )
                        pending.remove(local_id)
                        made_progress = True
                        continue
                    failed_deps = [
                        dep for dep in item.depends_on
                        if dep in results and results[dep].status in {"failed", "blocked", "skipped"}
                    ]
                    if failed_deps:
                        reason = "blocked by prerequisite failure(s): " + ", ".join(failed_deps)
                        task_id = mapping[local_id]
                        self.taskboard.update_status(task_id, TaskStatus.BLOCKED, reason=reason)
                        results[local_id] = MultiTaskChildResult(
                            local_id, task_id, item.title, "", "blocked", blocker=reason
                        )
                        pending.remove(local_id)
                        made_progress = True
                        continue
                    if any(results[dep].status != "completed" for dep in item.depends_on):
                        continue
                    if len(running) >= self.maximum_concurrency:
                        break
                    if any(not _parallel_reads(item, by_id[active]) for active in running.values()):
                        continue
                    if is_cancelled and is_cancelled():
                        break
                    # ThreadPoolExecutor workers do not inherit ContextVars.
                    # Propagate the parent turn context so authenticated
                    # computer-client identity, evals, event sinks, and other
                    # process-local scopes remain available to child routes.
                    parent_context = contextvars.copy_context()
                    future = pool.submit(
                        parent_context.run,
                        execute_child,
                        item,
                        mapping[local_id],
                    )
                    future.add_done_callback(lambda _: wakeup.set())
                    running[future] = local_id
                    pending.remove(local_id)
                    made_progress = True
                if running:
                    if not any(future.done() for future in running):
                        wakeup.wait(timeout=30)
                    done = {future for future in running if future.done()}
                    if done:
                        self.taskboard.refresh()
                    for future in done:
                        local_id = running.pop(future)
                        try:
                            result = future.result()
                            task = self.taskboard.get_task(mapping[local_id])
                            if result.status == "completed" and not _verified_completion(task):
                                result.status = "blocked"
                                result.blocker = "Worker completion lacks TaskBoard and supervisor verification"
                            results[local_id] = result
                        except Exception as exc:
                            task_id = mapping[local_id]
                            task = self.taskboard.get_task(task_id)
                            if task.status not in {TaskStatus.FAILED, TaskStatus.BLOCKED, TaskStatus.CANCELLED}:
                                self.taskboard.update_status(task_id, TaskStatus.FAILED, reason=str(exc))
                            results[local_id] = MultiTaskChildResult(
                                local_id, task_id, by_id[local_id].title, task.entry_route, "failed",
                                blocker=str(exc),
                            )
                elif pending and not made_progress:
                    # The only valid no-progress state is a prerequisite that is
                    # intentionally waiting for a child-scoped approval. Persist
                    # dependents as queued so a resume can execute them without
                    # recreating or prematurely blocking the child.
                    for local_id in sorted(pending):
                        task_id = mapping[local_id]
                        task = self.taskboard.get_task(task_id)
                        if task.status == TaskStatus.NEW:
                            self.taskboard.update_status(task_id, TaskStatus.ROUTED)
                            self.taskboard.update_status(task_id, TaskStatus.QUEUED)
                        results[local_id] = MultiTaskChildResult(
                            local_id=local_id,
                            task_id=task_id,
                            title=by_id[local_id].title,
                            route=task.entry_route,
                            status="queued",
                            blocker="waiting for prerequisite approval or completion",
                        )
                    pending.clear()
                complete = sum(result.status in {"completed", "skipped"} for result in results.values())
                progress = f"{complete}/{len(by_id)} completed"
                if self.taskboard.get_task(root_task_id).aggregate_progress != progress:
                    self.taskboard.update_orchestration(root_task_id, aggregate_progress=progress)
        return [results[local_id] for local_id in by_id if local_id in results]


__all__ = [
    "MAX_MULTI_TASK_CHILDREN",
    "MULTI_TASK_DECOMPOSITION_PROMPT",
    "MultiTaskChildResult",
    "MultiTaskError",
    "MultiTaskItem",
    "MultiTaskOrchestrator",
    "MultiTaskPlan",
]
