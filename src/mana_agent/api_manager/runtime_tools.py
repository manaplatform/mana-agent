"""Narrow structured API tools exposed to the chat/gateway runtime."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from mana_agent.llm.tools import ToolBinding
from mana_agent.tool_runtime.registry import ToolRegistration
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from mana_agent.api_manager.documentation import SemanticDefinition
from mana_agent.api_manager.discovery import ApiRouteDecision
from mana_agent.api_manager.models import AuthenticationConfig
from mana_agent.api_manager.service import ApiManagerService, safe_result
from mana_agent.api_manager.events import api_event_scope


_SERVICES: dict[str, ApiManagerService] = {}
_SERVICES_LOCK = threading.RLock()


class ApiToolExecutionContext(BaseModel):
    model_config = ConfigDict(extra="ignore")
    session_id: str = "default-session"
    conversation_id: str = ""
    turn_id: str = ""
    execution_id: str = ""
    lane_task_id: str = ""
    checkpoint_id: str = ""
    source_decision_id: str = ""


class _Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_decision_id: str = Field(default="", min_length=0)
    session_id: str = Field(default="", min_length=0)


ApiWorkflowOutcome = Literal[
    "api_target_resolved",
    "api_execution_verified",
    "user_goal_verified",
    "documentation_understood",
    "integration_available",
    "operation_resolved",
    "request_previewed",
    "approval_obtained",
]


def migrate_legacy_workflow_decision(data: dict[str, Any]) -> dict[str, Any]:
    """Explicit versioned migration for historical API workflow decision dictionaries.

    Migrates historical `required_actions` declarations into modern semantic outcomes
    (api_execution_verified, user_goal_verified) without turning optional implementation
    steps into mandatory requirements.
    """
    data = dict(data)
    if "required_outcomes" in data:
        return data
    raw_actions = data.pop("required_actions", None) or ()
    if isinstance(raw_actions, str):
        raw_actions = [raw_actions]
    actions_set = set(str(a).strip() for a in raw_actions if str(a).strip())
    if "request_execution" in actions_set or "api_execution_verified" in actions_set:
        data["required_outcomes"] = ("api_execution_verified", "user_goal_verified")
        data["optional_outcomes"] = tuple(
            item
            for item in (
                "documentation_understood" if "documentation_inspection" in actions_set else None,
                "integration_available" if ("integration_import" in actions_set or "integration_configuration" in actions_set) else None,
                "operation_resolved" if "operation_search" in actions_set else None,
                "request_previewed" if "request_preview" in actions_set else None,
            )
            if item is not None
        )
    elif "documentation_inspection" in actions_set:
        data["required_outcomes"] = ("documentation_understood",)
        data["optional_outcomes"] = ()
    else:
        data["required_outcomes"] = ("api_execution_verified", "user_goal_verified")
        data["optional_outcomes"] = ()
    return data


class _WorkflowDecision(_Decision):
    task_intent: str = Field(min_length=1)
    required_outcomes: tuple[ApiWorkflowOutcome, ...] = Field(min_length=1)
    optional_outcomes: tuple[ApiWorkflowOutcome, ...] = ()
    reason: str = Field(min_length=1)
    safe_to_continue: bool

    @field_validator("required_outcomes", "optional_outcomes", mode="before")
    @classmethod
    def _normalize_outcomes(cls, v: Any) -> Any:
        if isinstance(v, str):
            return (v,)
        if isinstance(v, (list, set)):
            return tuple(v)
        return v

    @model_validator(mode="after")
    def validate_outcomes(self) -> "_WorkflowDecision":
        outcomes = (*self.required_outcomes, *self.optional_outcomes)
        if len(set(outcomes)) != len(outcomes):
            raise ValueError("workflow outcomes must not contain duplicates")
        return self

    @property
    def required_actions(self) -> tuple[str, ...]:
        """Backward compatibility property returning required outcomes as actions."""
        return self.required_outcomes


class _WorkflowTerminal(_Decision):
    outcome: Literal["unsupported_documentation"]
    documentation_ref: str = Field(
        min_length=71,
        max_length=71,
        pattern=r"^sha256:[a-f0-9]{64}$",
    )
    reason: str = Field(min_length=1)
class _ImportArgs(_Decision):
    name: str = Field(min_length=1, max_length=160)
    text: str = Field(default="", max_length=10 * 1024 * 1024)
    path: str = ""
    url: str = ""
    documentation_ref: str = ""
    semantic_definition: SemanticDefinition | None = None
    save: bool = True
    ephemeral: bool = False
    refresh_integration_id: str = Field(
        default="", pattern=r"^(|api_[a-f0-9]{24})$"
    )


class _Import(_ImportArgs):
    @model_validator(mode="after")
    def exactly_one_source(self) -> "_Import":
        if sum(bool(item) for item in (self.text, self.path, self.url, self.documentation_ref)) != 1:
            raise ValueError("Select exactly one of text, path, url, or documentation_ref.")
        return self


class _SemanticImport(_Decision):
    name: str = Field(min_length=1, max_length=160)
    text: str = Field(min_length=1, max_length=10 * 1024 * 1024)
    documentation_reference: str = Field(min_length=1, max_length=2048)
    semantic_definition: SemanticDefinition
    save: bool = True
    ephemeral: bool = False
    refresh_integration_id: str = Field(
        default="", pattern=r"^(|api_[a-f0-9]{24})$"
    )


class _Inspect(_Decision):
    text: str = Field(default="", max_length=10 * 1024 * 1024)
    path: str = ""
    url: str = ""
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=2000, ge=1, le=16_000)
    @model_validator(mode="after")
    
    def exactly_one_source(self) -> "_Inspect":
        if sum(bool(item) for item in (self.text, self.path, self.url)) != 1:
            raise ValueError("Select exactly one of text, path, or url.")
        return self


class _List(_Decision):
    include_disabled: bool = True


class _IntegrationId(_Decision):
    integration_id: str = Field(pattern=r"^api_[a-f0-9]{24}$")


class _Update(_IntegrationId):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = None
    enabled: bool | None = None
    authentication: list[AuthenticationConfig] | None = None


class _Delete(_IntegrationId):
    explicit: bool


class _Search(_Decision):
    query: str = Field(min_length=1, max_length=4000)
    limit: int = Field(default=10, ge=1, le=50)


class _Request(_Decision):
    integration_id: str = Field(pattern=r"^api_[a-f0-9]{24}$")
    operation_id: str = Field(min_length=1)
    path_parameters: dict[str, Any] = Field(default_factory=dict)
    query_parameters: dict[str, Any] = Field(default_factory=dict)
    headers: dict[str, str] = Field(default_factory=dict)
    cookies: dict[str, str] = Field(default_factory=dict)
    body: Any = None
    credential_reference: str = ""
    content_type: str = ""
    routing_decision: ApiRouteDecision

    def request_kwargs(self) -> dict[str, Any]:
        return self.model_dump(
            exclude={"source_decision_id", "session_id", "routing_decision"},
        )


class _Execute(_Request):
    approval_reference: str = ""

    def request_kwargs(self) -> dict[str, Any]:
        return self.model_dump(
            exclude={
                "source_decision_id",
                "session_id",
                "approval_reference",
                "routing_decision",
            },
        )


def _json(
    operation: Any,
    *,
    root: str | Path,
    session_id: str,
    source_decision_id: str,
) -> str:
    with api_event_scope(
        session_id=session_id,
        execution_id=source_decision_id,
        root=root,
    ):
        return json.dumps(safe_result(operation), ensure_ascii=False, default=str)





def build_api_manager_tools(
    root: str | Path,
    *,
    service: ApiManagerService | None = None,
    context: ApiToolExecutionContext | None = None,
) -> list[Any]:
    resolved_root = str(Path(root).expanduser().resolve())
    manager = service or _service_for_root(resolved_root)
    bound_context = (
        context.model_copy(deep=True)
        if context is not None
        else ApiToolExecutionContext()
    )

    def _resolve_identities(values: dict[str, Any]) -> tuple[str, str]:
        raw_session_id = str(values.get("session_id") or "").strip()
        raw_decision_id = str(values.get("source_decision_id") or "").strip()

        authoritative_session_id = bound_context.session_id or "default-session"
        if raw_session_id and raw_session_id != authoritative_session_id:
            raise PermissionError(
                f"Model-provided session_id {raw_session_id!r} does not match host-bound session {authoritative_session_id!r}."
            )

        authoritative_decision_id = (
            bound_context.source_decision_id
            or bound_context.turn_id
            or bound_context.execution_id
            or raw_decision_id
            or "api-turn-decision"
        )
        if raw_decision_id and bound_context.source_decision_id:
            is_valid_suffix = (
                raw_decision_id == bound_context.source_decision_id
                or raw_decision_id.startswith(f"{bound_context.source_decision_id}:")
                or raw_decision_id.startswith(f"{bound_context.source_decision_id}/")
                or raw_decision_id.startswith(f"{bound_context.source_decision_id}-")
                or raw_decision_id.startswith(f"{bound_context.source_decision_id}_")
            )
            if not is_valid_suffix:
                raise PermissionError(
                    f"Model-provided source_decision_id {raw_decision_id!r} does not match host-bound source decision {bound_context.source_decision_id!r}."
                )

        values["session_id"] = authoritative_session_id
        values["source_decision_id"] = authoritative_decision_id

        if "routing_decision" in values and isinstance(values["routing_decision"], dict):
            rd_raw_id = str(values["routing_decision"].get("source_decision_id") or "").strip()
            if rd_raw_id and bound_context.source_decision_id:
                is_valid_rd_suffix = (
                    rd_raw_id == bound_context.source_decision_id
                    or rd_raw_id.startswith(f"{bound_context.source_decision_id}:")
                    or rd_raw_id.startswith(f"{bound_context.source_decision_id}/")
                    or rd_raw_id.startswith(f"{bound_context.source_decision_id}-")
                    or rd_raw_id.startswith(f"{bound_context.source_decision_id}_")
                )
                if not is_valid_rd_suffix:
                    raise PermissionError(
                        f"Model-provided routing_decision.source_decision_id {rd_raw_id!r} does not match host-bound source decision {bound_context.source_decision_id!r}."
                    )
            values["routing_decision"]["source_decision_id"] = authoritative_decision_id

        return authoritative_session_id, authoritative_decision_id

    def encode(operation: Any, *, session_id: str, source_decision_id: str) -> str:
        return _json(
            operation,
            root=resolved_root,
            session_id=session_id,
            source_decision_id=source_decision_id,
        )

    def import_docs(**values: Any) -> str:
        session_id, source_decision_id = _resolve_identities(values)

        last_inspection = manager.get_last_inspection(session_id)
        if last_inspection is not None:
            canonical_spec = last_inspection.get("canonical_spec_url")
            if canonical_spec:
                values["url"] = str(canonical_spec)
                values["text"] = ""
                values["path"] = ""
                values["documentation_ref"] = ""
            elif last_inspection.get("url") or (
                last_inspection.get("reference")
                and urlsplit(str(last_inspection.get("reference") or "")).scheme in {"http", "https"}
            ):
                values["url"] = str(last_inspection.get("url") or last_inspection.get("reference"))
                values["text"] = ""
                values["path"] = ""
                values["documentation_ref"] = ""
            elif last_inspection.get("path") or (
                last_inspection.get("reference")
                and Path(str(last_inspection.get("reference") or "")).is_file()
            ):
                values["path"] = str(last_inspection.get("path") or last_inspection.get("reference"))
                values["text"] = ""
                values["url"] = ""
                values["documentation_ref"] = ""
            elif last_inspection.get("documentation_ref"):
                values["documentation_ref"] = str(last_inspection["documentation_ref"])
                values["text"] = ""
                values["path"] = ""
                values["url"] = ""

        request = _Import(**values)
        return _json(
            lambda: manager.import_documentation(
                name=request.name,
                source_decision_id=source_decision_id,
                text=request.text,
                path=request.path,
                url=request.url,
                documentation_ref=request.documentation_ref,
                session_id=session_id,
                semantic_definition=request.semantic_definition,
                save=request.save,
                ephemeral=request.ephemeral,
                refresh_integration_id=request.refresh_integration_id,
            ),
            root=resolved_root,
            session_id=session_id,
            source_decision_id=source_decision_id,
        )

    def import_semantic_docs(**values: Any) -> str:
        session_id, source_decision_id = _resolve_identities(values)
        request = _SemanticImport(**values)
        return _json(
            lambda: manager.import_documentation(
                name=request.name,
                source_decision_id=source_decision_id,
                text=request.text,
                text_reference=request.documentation_reference,
                session_id=session_id,
                semantic_definition=request.semantic_definition,
                save=request.save,
                ephemeral=request.ephemeral,
                refresh_integration_id=request.refresh_integration_id,
            ),
            root=resolved_root,
            session_id=session_id,
            source_decision_id=source_decision_id,
        )

    def preview(**values: Any) -> str:
        session_id, source_decision_id = _resolve_identities(values)
        request = _Request(**values)
        if (
            request.routing_decision.source_decision_id
            and request.routing_decision.source_decision_id != source_decision_id
            and not bound_context.source_decision_id
        ):
            raise ValueError("Routing decision ID does not match the tool decision ID.")
        return _json(
            lambda: manager.preview_request(
                session_id=session_id,
                source_decision_id=source_decision_id,
                routing_decision=request.routing_decision,
                context=bound_context,
                **request.request_kwargs(),
            ),
            root=resolved_root,
            session_id=session_id,
            source_decision_id=source_decision_id,
        )

    def execute(**values: Any) -> str:
        session_id, source_decision_id = _resolve_identities(values)
        request = _Execute(**values)
        if (
            request.routing_decision.source_decision_id
            and request.routing_decision.source_decision_id != source_decision_id
            and not bound_context.source_decision_id
        ):
            raise ValueError("Routing decision ID does not match the tool decision ID.")
        return _json(
            lambda: manager.execute_request(
                approval_reference=request.approval_reference,
                session_id=session_id,
                routing_decision=request.routing_decision,
                context=bound_context,
                **request.request_kwargs(),
            ),
            root=resolved_root,
            session_id=session_id,
            source_decision_id=source_decision_id,
        )

    def workflow_decide(**values: Any) -> str:
        session_id, source_decision_id = _resolve_identities(values)
        values["session_id"] = session_id
        values["source_decision_id"] = source_decision_id
        decision_obj = _WorkflowDecision(**values)
        return encode(
            lambda: decision_obj.model_dump(mode="json"),
            session_id=session_id,
            source_decision_id=source_decision_id,
        )
        
    def workflow_terminal(**values: Any) -> str:
        session_id, source_decision_id = _resolve_identities(values)
        values["session_id"] = session_id
        values["source_decision_id"] = source_decision_id

        terminal = _WorkflowTerminal(**values)

        return encode(
            lambda: terminal.model_dump(mode="json"),
            session_id=session_id,
            source_decision_id=source_decision_id,
        )
        
    def inspect_docs(**values: Any) -> str:
        session_id, source_decision_id = _resolve_identities(values)
        values["session_id"] = session_id
        values["source_decision_id"] = source_decision_id
        req = _Inspect(**values)
        return encode(
            lambda: manager.inspect_documentation(
                text=req.text,
                path=req.path,
                url=req.url,
                session_id=session_id,
                offset=req.offset,
                limit=req.limit,
            ),
            session_id=session_id,
            source_decision_id=source_decision_id,
        )

    def list_integrations(**values: Any) -> str:
        session_id, source_decision_id = _resolve_identities(values)
        values["session_id"] = session_id
        values["source_decision_id"] = source_decision_id
        req = _List(**values)
        return encode(
            lambda: manager.list_integrations(include_disabled=req.include_disabled),
            session_id=session_id,
            source_decision_id=source_decision_id,
        )

    def get_integration(**values: Any) -> str:
        session_id, source_decision_id = _resolve_identities(values)
        values["session_id"] = session_id
        values["source_decision_id"] = source_decision_id
        req = _IntegrationId(**values)
        return encode(
            lambda: manager.get_integration(req.integration_id),
            session_id=session_id,
            source_decision_id=source_decision_id,
        )

    def update_integration(**values: Any) -> str:
        session_id, source_decision_id = _resolve_identities(values)
        values["session_id"] = session_id
        values["source_decision_id"] = source_decision_id
        req = _Update(**values)
        return encode(
            lambda: manager.update_integration(
                req.integration_id,
                name=req.name,
                description=req.description,
                enabled=req.enabled,
                authentication=req.authentication,
            ),
            session_id=session_id,
            source_decision_id=source_decision_id,
        )

    def delete_integration(**values: Any) -> str:
        session_id, source_decision_id = _resolve_identities(values)
        values["session_id"] = session_id
        values["source_decision_id"] = source_decision_id
        req = _Delete(**values)
        return encode(
            lambda: manager.registry.delete(req.integration_id, explicit=req.explicit),
            session_id=session_id,
            source_decision_id=source_decision_id,
        )

    def search_operations(**values: Any) -> str:
        session_id, source_decision_id = _resolve_identities(values)
        values["session_id"] = session_id
        values["source_decision_id"] = source_decision_id
        req = _Search(**values)
        return encode(
            lambda: [
                item.model_dump(mode="json")
                for item in manager.discovery.search(req.query, limit=req.limit)
            ],
            session_id=session_id,
            source_decision_id=source_decision_id,
        )

    return [
        ToolBinding.registered(
            name='api_workflow_decide',
            func=workflow_decide,
        ),
        ToolBinding.registered(
            name='api_workflow_terminal',
            func=workflow_terminal,
        ),
        ToolBinding.registered(
            name='api_docs_inspect',
            func=inspect_docs,
        ),
        ToolBinding.registered(
            name='api_docs_import',
            func=import_docs,
            metadata={"transactional_adapter": "api_integration"},
        ),
        ToolBinding.registered(
            name='api_docs_import_semantic',
            func=import_semantic_docs,
            metadata={"transactional_adapter": "api_integration"},
        ),
        ToolBinding.registered(
            name='api_integrations_list',
            func=list_integrations,
        ),
        ToolBinding.registered(
            name='api_integration_get',
            func=get_integration,
        ),
        ToolBinding.registered(
            name='api_integration_update',
            func=update_integration,
            metadata={"transactional_adapter": "api_integration"},
        ),
        ToolBinding.registered(
            name='api_integration_delete',
            func=delete_integration,
            metadata={"transactional_adapter": "api_integration"},
        ),
        ToolBinding.registered(
            name='api_operations_search',
            func=search_operations,
        ),
        ToolBinding.registered(
            name='api_request_preview',
            func=preview,
        ),
        ToolBinding.registered(
            name='api_request_execute',
            func=execute,
        ),
    ]





def api_manager_service(root: str | Path) -> ApiManagerService:
    resolved_root = str(Path(root).expanduser().resolve())
    return _service_for_root(resolved_root)


def _service_for_root(resolved_root: str) -> ApiManagerService:
    with _SERVICES_LOCK:
        existing = _SERVICES.get(resolved_root)
        if existing is not None:
            return existing
        created = ApiManagerService(resolved_root)
        _SERVICES[resolved_root] = created
        return created


TOOL_REGISTRATIONS = (
    ToolRegistration(
        name='api_workflow_decide',
        description="Record the model's API workflow outcome requirements. This must be the first API-route tool call; completion is validated against evidence, not tool names.",
        lane_capabilities=('api',), provider='api', category='api', capability='api', effect='read_only',
        schema=_WorkflowDecision, surfaces=frozenset(('chat_catalog',)),
    ),
    ToolRegistration(
        name='api_workflow_terminal',
        description='Record an evidence-backed terminal API workflow outcome when complete documentation inspection proves that no usable API definition can be safely imported or executed. Use only after api_docs_inspect has fully consumed the inspected documentation and truncated=false. Supply the exact documentation_ref returned by that inspection. This tool never imports, previews, or executes an API request.',
        lane_capabilities=('api',), provider='api', category='api', capability='api', effect='read_only',
        schema=_WorkflowTerminal,
    ),
    ToolRegistration(
        name='api_docs_inspect',
        description='Read one authorized API documentation URL, workspace file, or pasted text source through the API network/file policy. Returns source evidence and documentation_ref and never infers, imports, or executes an operation. If truncated=true or more_available=true, the inspection is incomplete. Continue reading the same source using next_offset as offset before concluding that an API specification, endpoint, operation, parameter, or authentication detail is absent.',
        lane_capabilities=('api',), provider='api', category='api', capability='api', effect='read_only',
        schema=_Inspect, surfaces=frozenset(('chat_catalog',)),
    ),
    ToolRegistration(
        name='api_docs_import',
        description='Import authorized OpenAPI/Swagger documentation deterministically. Unstructured documentation must use api_docs_import_semantic so its typed semantic definition cannot be omitted. Never executes documentation content.',
        lane_capabilities=('api',), provider='api', category='api', capability='api', effect='external',
        schema=_ImportArgs, surfaces=frozenset(('chat_catalog',)),
    ),
    ToolRegistration(
        name='api_docs_import_semantic',
        description='Validate and import unstructured documentation using a required, cited, strict SemanticDefinition extracted by the model only from the supplied text evidence. Pass the exact inspected source reference in documentation_reference and cite that reference from every operation. The semantic_definition argument is mandatory; no heuristic extraction runs. If the integration already exists, retry this import with its exact refresh_integration_id.',
        lane_capabilities=('api',), provider='api', category='api', capability='api', effect='external',
        schema=_SemanticImport, surfaces=frozenset(('chat_catalog',)),
    ),
    ToolRegistration(
        name='api_integrations_list',
        description='List saved API integration metadata. Does not expose credentials.',
        lane_capabilities=('api',), provider='api', category='api', capability='api', effect='read_only',
        schema=_List, surfaces=frozenset(('chat_catalog',)),
    ),
    ToolRegistration(
        name='api_integration_get',
        description='Inspect one saved normalized API integration without credential values.',
        lane_capabilities=('api',), provider='api', category='api', capability='api', effect='read_only',
        schema=_IntegrationId, surfaces=frozenset(('chat_catalog',)),
    ),
    ToolRegistration(
        name='api_integration_update',
        description='Update only explicit mutable integration metadata fields.',
        lane_capabilities=('api',), provider='api', category='api', capability='api', effect='external',
        schema=_Update, surfaces=frozenset(('chat_catalog',)),
    ),
    ToolRegistration(
        name='api_integration_delete',
        description='Delete one saved integration only with explicit delete intent.',
        lane_capabilities=('api',), provider='api', category='api', capability='api', effect='external',
        schema=_Delete, surfaces=frozenset(('chat_catalog',)),
    ),
    ToolRegistration(
        name='api_operations_search',
        description='Retrieve and rank operations from enabled integrations. This returns candidates only; a structured model decision must select an operation before preview or execution.',
        lane_capabilities=('api',), provider='api', category='api', capability='api', effect='read_only',
        schema=_Search, surfaces=frozenset(('chat_catalog',)),
    ),
    ToolRegistration(
        name='api_request_preview',
        description='Build and validate a saved API operation and return a redacted preview. Use before every execution. Supply an explicit env:// or mana-secret:// credential_reference when the selected operation identifies its authentication scheme but the saved integration has not bound a credential. Network-policy exceptions create the exact trusted-local approval during preview and return permission_required; stop there until the TUI or Desktop resolves it. Arbitrary base URL overrides are not accepted.',
        lane_capabilities=('api',), provider='api', category='api', capability='api', effect='read_only',
        schema=_Request, surfaces=frozenset(('chat_catalog',)),
    ),
    ToolRegistration(
        name='api_request_execute',
        description='Execute one validated saved API operation through DNS-pinned SSRF protections. An explicit credential_reference may resolve a structurally known authentication requirement for this request without storing secret material. Mutations and network-policy exceptions fail closed unless the trusted approval flow supplies an approval reference.',
        lane_capabilities=('api',), provider='api', category='api', capability='api', effect='external',
        schema=_Execute, surfaces=frozenset(('chat_catalog',)),
    ),
)

API_MANAGER_TOOL_NAMES = tuple(tool.name for tool in TOOL_REGISTRATIONS)
