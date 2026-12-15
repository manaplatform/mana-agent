"""Typed model tools for the dedicated automation chat route."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any, Literal

from mana_agent.llm.tools import ToolBinding
from mana_agent.tool_runtime.registry import ToolRegistration
from pydantic import BaseModel, Field

from .service import (
    AgentPromptJob,
    AutomationService,
    AutomationValidationError,
    CommandJob,
    ConnectorActionJob,
    CronTrigger,
    IntervalTrigger,
    MisfirePolicy,
    OnceTrigger,
    RetryPolicy,
    TeachFlowJob,
    ToolActionJob,
)


_CreateTrigger = Annotated[
    CronTrigger | IntervalTrigger | OnceTrigger,
    Field(discriminator="type"),
]
_CreateJob = Annotated[
    AgentPromptJob | ConnectorActionJob | ToolActionJob | TeachFlowJob | CommandJob,
    Field(discriminator="type"),
]


class _Decision(BaseModel):
    source_decision_id: str = Field(
        min_length=1, description="ID of the structured model decision selecting this operation."
    )


class _Create(_Decision):
    name: str = Field(min_length=1, max_length=160)
    description: str = ""
    trigger: _CreateTrigger
    job: _CreateJob
    timezone: str
    target_runtime: Literal["local", "github"] = "local"
    permission_references: list[str] = Field(default_factory=list)
    retry_policy: RetryPolicy = Field(default_factory=RetryPolicy)
    misfire_policy: MisfirePolicy = Field(default_factory=MisfirePolicy)
    idempotency_key: str = ""


class _Id(_Decision):
    automation_id: str


class _Update(_Id):
    changes: dict[str, Any]


def _result(operation) -> str:
    try:
        value = operation()
        if hasattr(value, "to_dict"):
            value = value.to_dict()
        return json.dumps({"ok": True, "persisted": value}, ensure_ascii=False, default=str)
    except (AutomationValidationError, ValueError) as exc:
        return json.dumps({
            "ok": False,
            "error_code": "automation_definition_invalid",
            "message": str(exc),
            "no_automation_created": True,
        })


def build_automation_tools(root: str | Path) -> list[Any]:
    service = AutomationService(root)
    return [
        ToolBinding.registered(
            name='automation_create',
            metadata={"transactional_adapter": "automation_create"},
            func=lambda name, description, trigger, job, timezone, target_runtime,
            permission_references, retry_policy, misfire_policy, idempotency_key,
            source_decision_id: _result(lambda: service.create(
                name=name, description=description,
                source="teach" if job.type == "teach_flow" else "chat",
                trigger=trigger, job=job, timezone_name=timezone,
                target_runtime=target_runtime, permission_references=permission_references,
                retry_policy=retry_policy, misfire_policy=misfire_policy,
                idempotency_key=idempotency_key,
            )),
        ),
        ToolBinding.registered(
            name='automation_get',
            func=lambda automation_id, source_decision_id: _result(lambda: service.get(automation_id)),
        ),
        ToolBinding.registered(
            name='automation_list',
            func=lambda source_decision_id: _result(
                lambda: [item.to_dict() for item in service.list()]
            ),
        ),
        ToolBinding.registered(
            name='automation_status',
            func=lambda automation_id, source_decision_id: _result(lambda: service.status(automation_id)),
        ),
        ToolBinding.registered(
            name='automation_update',
            func=lambda automation_id, changes, source_decision_id: _result(
                lambda: service.update(automation_id, changes)
            ),
        ),
        ToolBinding.registered(
            name='automation_delete',
            func=lambda automation_id, source_decision_id: _result(lambda: service.delete(automation_id)),
        ),
        ToolBinding.registered(
            name='automation_enable',
            func=lambda automation_id, source_decision_id: _result(
                lambda: service.update(automation_id, {"enabled": True})
            ),
        ),
        ToolBinding.registered(
            name='automation_disable',
            func=lambda automation_id, source_decision_id: _result(
                lambda: service.update(automation_id, {"enabled": False})
            ),
        ),
        ToolBinding.registered(
            name='automation_run_now',
            func=lambda automation_id, source_decision_id: _result(
                lambda: service.execute(automation_id, force=True)
            ),
        ),
    ]




AUTOMATION_OPERATION_TOOLS: dict[str, tuple[str, ...]] = {
    "create": ("automation_create",),
    "get": ("automation_get",),
    "list": ("automation_list",),
    "status": ("automation_status",),
    "update": ("automation_update",),
    "delete": ("automation_delete",),
    "enable": ("automation_enable",),
    "disable": ("automation_disable",),
    "run_now": ("automation_run_now",),
}


TOOL_REGISTRATIONS = (
    ToolRegistration(
        name='automation_create',
        description='Create and deploy a durable automation from a complete typed semantic trigger and job. Call this directly when the validated operation is create; do not list existing automations first. Use interval/every_seconds for exact elapsed intervals, cron only for calendar schedules, and once/run_at for one-time jobs. Returns the persisted record and truthful deployment.',
        lane_capabilities=('automation',), provider='automation', category='automation', capability='automation', effect='external',
        schema=_Create, surfaces=frozenset(('chat_catalog',)),
    ),
    ToolRegistration(
        name='automation_get',
        description='Get one canonical persisted automation definition.',
        lane_capabilities=('automation',), provider='automation', category='automation', capability='automation', effect='read_only',
        schema=_Id,
    ),
    ToolRegistration(
        name='automation_list',
        description='List canonical persisted automations only when the validated operation is list. Never use this as discovery or a prerequisite for automation creation.',
        lane_capabilities=('automation',), provider='automation', category='automation', capability='automation', effect='read_only',
        schema=_Decision, surfaces=frozenset(('chat_catalog',)),
    ),
    ToolRegistration(
        name='automation_status',
        description='Inspect deployment health and recent persisted runs.',
        lane_capabilities=('automation',), provider='automation', category='automation', capability='automation', effect='read_only',
        schema=_Id, surfaces=frozenset(('chat_catalog',)),
    ),
    ToolRegistration(
        name='automation_update',
        description='Explicitly update a canonical automation and reconcile its persistent deployment.',
        lane_capabilities=('automation',), provider='automation', category='automation', capability='automation', effect='external',
        schema=_Update, surfaces=frozenset(('chat_catalog',)),
    ),
    ToolRegistration(
        name='automation_delete',
        description='Delete an automation and every managed scheduler artifact.',
        lane_capabilities=('automation',), provider='automation', category='automation', capability='automation', effect='external',
        schema=_Id, surfaces=frozenset(('chat_catalog',)),
    ),
    ToolRegistration(
        name='automation_enable',
        description='Enable and redeploy a persisted automation.',
        lane_capabilities=('automation',), provider='automation', category='automation', capability='automation', effect='external',
        schema=_Id, surfaces=frozenset(('chat_catalog',)),
    ),
    ToolRegistration(
        name='automation_disable',
        description='Disable a persisted automation and remove its active wakeup.',
        lane_capabilities=('automation',), provider='automation', category='automation', capability='automation', effect='external',
        schema=_Id, surfaces=frozenset(('chat_catalog',)),
    ),
    ToolRegistration(
        name='automation_run_now',
        description='Claim and execute one persisted automation immediately.',
        lane_capabilities=('automation',), provider='automation', category='automation', capability='automation', effect='external',
        schema=_Id, surfaces=frozenset(('chat_catalog',)),
    ),
)


AUTOMATION_TOOL_NAMES = tuple(tool.name for tool in TOOL_REGISTRATIONS)
