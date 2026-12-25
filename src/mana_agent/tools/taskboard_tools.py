"""Model-directed TaskBoard tools for Autonomous Loop agents.

Exposes controlled task management operations to the model during execution turns,
keeping TaskBoard as the authoritative state workspace for task progress.
"""

from __future__ import annotations

from functools import lru_cache, partial
from typing import Any

from mana_agent.llm.tools import ToolBinding, callable_input_model
from mana_agent.tool_runtime.registry import ToolRegistration

from mana_agent.multi_agent.taskboard.operations import (
    CreateTaskParams,
    DeleteTaskParams,
    MarkCompletedParams,
    ReopenTaskParams,
    TaskBoardOperationsHandler,
    UpdateTaskParams,
    VerifyTaskParams,
)
from mana_agent.multi_agent.taskboard.taskboard import TaskBoard


def _create_task(handler: TaskBoardOperationsHandler,
    title: str,
    description: str = "",
    priority: int = 100,
    parent_task_id: str | None = None,
    depends_on: list[str] | None = None,
    acceptance_criteria: list[str] | None = None,
    plan: list[str] | None = None,
) -> dict[str, Any]:
    return handler.create_task(
        CreateTaskParams(
            title=title,
            description=description,
            priority=priority,
            parent_task_id=parent_task_id,
            depends_on=depends_on or [],
            acceptance_criteria=acceptance_criteria or [],
            plan=plan or [],
        )
    )

def _update_task(handler: TaskBoardOperationsHandler,
    task_id: str,
    title: str | None = None,
    description: str | None = None,
    priority: int | None = None,
    progress: str | None = None,
    plan: list[str] | None = None,
    acceptance_criteria: list[str] | None = None,
    blockers: list[str] | None = None,
    crossed_off: bool | None = None,
) -> dict[str, Any]:
    return handler.update_task(
        UpdateTaskParams(
            task_id=task_id,
            title=title,
            description=description,
            priority=priority,
            progress=progress,
            plan=plan,
            acceptance_criteria=acceptance_criteria,
            blockers=blockers,
            crossed_off=crossed_off,
        )
    )

def _delete_task(handler: TaskBoardOperationsHandler, task_id: str, cascade: bool = True) -> dict[str, Any]:
    return handler.delete_task(DeleteTaskParams(task_id=task_id, cascade=cascade))

def _add_subtask(handler: TaskBoardOperationsHandler,
    parent_task_id: str,
    title: str,
    description: str = "",
    acceptance_criteria: list[str] | None = None,
    depends_on: list[str] | None = None,
) -> dict[str, Any]:
    return handler.add_subtask(
        parent_task_id=parent_task_id,
        title=title,
        description=description,
        acceptance_criteria=acceptance_criteria,
        depends_on=depends_on,
    )

def _mark_completed(handler: TaskBoardOperationsHandler, task_id: str, evidence: str = "", cross_off: bool = True) -> dict[str, Any]:
    return handler.mark_completed(MarkCompletedParams(task_id=task_id, evidence=evidence, cross_off=cross_off))

def _verify_task(handler: TaskBoardOperationsHandler,
    task_id: str,
    evidence: str,
    passed: bool = True,
    commands_run: list[str] | None = None,
) -> dict[str, Any]:
    return handler.verify_task(
        VerifyTaskParams(
            task_id=task_id,
            evidence=evidence,
            passed=passed,
            commands_run=commands_run or [],
        )
    )

def _reopen_task(handler: TaskBoardOperationsHandler, task_id: str, reason: str) -> dict[str, Any]:
    return handler.reopen_task(ReopenTaskParams(task_id=task_id, reason=reason))

def _list_tasks(handler: TaskBoardOperationsHandler, status: str | None = None, parent_task_id: str | None = None) -> list[dict[str, Any]]:
    return handler.list_tasks(status=status, parent_task_id=parent_task_id)

def _get_progress(handler: TaskBoardOperationsHandler, root_task_id: str | None = None) -> dict[str, Any]:
    return handler.get_progress(root_task_id=root_task_id)


_TASKBOARD_ACTIONS = (
    (_create_task, 'taskboard_create_task', 'Create a new task or subtask on the authoritative TaskBoard workspace.', 'mutation'),
    (_update_task, 'taskboard_update_task', "Update an existing task's description, priority, progress, plan, acceptance criteria, or checklist state.", 'mutation'),
    (_delete_task, 'taskboard_delete_task', 'Safely remove an obsolete or superseded task from the TaskBoard.', 'mutation'),
    (_add_subtask, 'taskboard_add_subtask', 'Decompose a task by adding a subtask with specific acceptance criteria and dependencies.', 'mutation'),
    (_mark_completed, 'taskboard_mark_completed', 'Mark a task as completed or crossed off with completion evidence.', 'mutation'),
    (_verify_task, 'taskboard_verify_task', 'Verify task completion with independent evidence against acceptance criteria. Reopens or marks failed if verification fails.', 'mutation'),
    (_reopen_task, 'taskboard_reopen_task', 'Reopen a failed, blocked, or incomplete task for autonomous replanning and continued work.', 'mutation'),
    (_list_tasks, 'taskboard_list_tasks', 'Query the authoritative TaskBoard to inspect active, pending, or completed tasks.', 'read_only'),
    (_get_progress, 'taskboard_get_progress', 'Inspect overall live TaskBoard progress metrics and item statuses.', 'read_only'),
)


@lru_cache
def _taskboard_input(handler, name):
    return callable_input_model(handler, name, ("handler",))


def taskboard_tool_registrations() -> tuple[ToolRegistration, ...]:
    return tuple(ToolRegistration(
        name=name, description=description, provider="taskboard", category="taskboard",
        capability="taskboard", effect=effect, surfaces=frozenset({"chat_catalog"}),
        schema=lambda handler=handler, name=name: _taskboard_input(handler, name).model_json_schema(),
    ) for handler, name, description, effect in _TASKBOARD_ACTIONS)


def build_taskboard_tools(taskboard: TaskBoard) -> list[ToolBinding]:
    handler = TaskBoardOperationsHandler(taskboard)
    return [ToolBinding.registered(name=name, func=partial(implementation, handler),
                                   input_model=_taskboard_input(implementation, name))
            for implementation, name, _, _ in _TASKBOARD_ACTIONS]
