"""Versioned, bounded stdio protocol for the local desktop runtime."""

from __future__ import annotations

import json
import struct
from typing import Annotated, BinaryIO, Literal

from pydantic import BaseModel, ConfigDict, Field
from mana_agent.config.user_config import DEFAULT_CODING_BACKEND, DEFAULT_TEAM_RUNTIME
from mana_agent.mcp.management import ImportFormat, ServerDefinition

PROTOCOL_VERSION = 2
MAX_FRAME_BYTES = 8 * 1024 * 1024
Identifier = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")]


class InvalidFrame(ValueError):
    """The stream no longer contains a complete, valid protocol message."""


class Parameters(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Request(Parameters):
    id: Identifier
    method: Annotated[str, Field(pattern=r"^[a-z]+(?:\.[a-z]+(?:_[a-z]+)*)+$")]
    params: dict


class Hello(Parameters):
    protocol: int


class RuntimePreferences(Parameters):
    activity: Literal["minimal", "normal", "verbose"]
    provider: Identifier
    model: str = Field(max_length=250)
    coding_model: str = Field(max_length=250)
    fast_model: str = Field(max_length=250)
    adaptive_routing: bool
    lane_workers: int = Field(ge=1, le=50)
    adaptive_multi_agent: bool = DEFAULT_TEAM_RUNTIME["MANA_ADAPTIVE_MULTI_AGENT_ENABLED"]
    consultation: bool = DEFAULT_TEAM_RUNTIME["MANA_AGENT_CONSULTATION_ENABLED"]
    broadcast: bool = DEFAULT_TEAM_RUNTIME["MANA_AGENT_BROADCAST_ENABLED"]
    coding_slots: int = Field(default=DEFAULT_TEAM_RUNTIME["MANA_CODING_SLOTS"], ge=1, le=4)
    tools_slots: int = Field(default=DEFAULT_TEAM_RUNTIME["MANA_TOOLS_MODEL_SLOTS"], ge=0, le=8)
    engine: Literal["internal", "external"] = DEFAULT_CODING_BACKEND
    tool_limit: int = Field(ge=1, le=200)
    approval: Literal["default", "auto_approve_safe", "full_access"]
    memory_timeout: int = Field(ge=1, le=300)
    log_retention: int = Field(ge=1, le=3650)


class Credential(Parameters):
    provider: Identifier
    key: str = Field(min_length=1, max_length=4096, repr=False)


class ProviderURL(Parameters):
    provider: Identifier
    base_url: str = Field(min_length=1, max_length=2048, repr=False)
    previous_base_url: str = Field(max_length=2048, repr=False)


Revision = Annotated[str, Field(pattern=r"^(?:[a-f0-9]{64})?$")]
CredentialKind = Literal["provider", "web", "external", "mcp"]
GitHubSource = Literal["token", "gh_cli", "environment", "reference"]


class McpSave(Parameters):
    definition: ServerDefinition
    version: Revision


class McpTarget(Parameters):
    server: Identifier
    version: Revision


class McpState(McpTarget):
    action: Literal["enable", "disable", "remove"]


class McpImport(Parameters):
    source: ImportFormat
    text: str = Field(min_length=1, max_length=262_144, repr=False)


class IntegrationJob(Parameters):
    job: Identifier


class CredentialTarget(Parameters):
    kind: CredentialKind
    id: Identifier


class CredentialChange(CredentialTarget):
    value: str | None = Field(default=None, max_length=4096, repr=False)


class ApiCredential(Parameters):
    action: Literal["generate", "rotate", "revoke"]
    value: str = Field(default="", pattern=r"^(?:[A-Za-z0-9_-]{43})?$", repr=False)


class GitHubConnect(Parameters):
    source: GitHubSource
    reference: str = Field(default="", max_length=128)
    value: str = Field(default="", max_length=4096, repr=False)


class ModelCatalogRequest(Parameters):
    provider: Identifier


class ModelCapabilitiesRequest(ModelCatalogRequest):
    model: str = Field(default="", max_length=250)
    coding_model: str = Field(default="", max_length=250)
    fast_model: str = Field(default="", max_length=250)
    engine: Literal["internal", "external"]
    force: bool = False


class OpenProject(Parameters):
    directory: str = Field(min_length=1, max_length=4096)


class Workspace(Parameters):
    project: Identifier


class ProjectView(Workspace):
    view: Literal["evidence", "memory", "automations", "observability", "connectors", "fleet", "processes", "reports", "skills"]
    query: str = Field(default="", max_length=1000)


class Telegram(Workspace):
    token: str = Field(min_length=1, max_length=512, repr=False)
    transport: Literal["auto", "polling", "webhook"]
    users: list[int] = Field(default_factory=list, max_length=100)
    chats: list[int] = Field(default_factory=list, max_length=100)
    webhook: str = Field(default="", max_length=2048)


class ComputerConfiguration(Parameters):
    enabled: bool
    allow_remote_control: bool
    require_local_confirmation_for_high_risk: bool
    audit_enabled: bool
    audit_retention_days: int = Field(ge=1, le=3650)
    allowed_paths: list[str] = Field(max_length=50)
    permissions: dict[str, Literal["denied", "ask", "always"]] = Field(max_length=60)


class ProjectAction(Workspace):
    operation: Literal["automation.delete", "automation.run", "process.stop", "process.restart", "skill.install", "report.generate"]
    target: str = Field(default="", max_length=250)
    digest: str = Field(default="", max_length=128)
    text: str = Field(default="", max_length=50_000)


class Session(Workspace):
    session: Identifier


class ComputerApproval(Session):
    request: Identifier
    decision: Literal["deny", "allow_once", "allow_session", "always_allow", "confirm"]


class InboxResponse(Session):
    item: Identifier
    version: int = Field(ge=0)
    operation: Literal["approve", "deny", "answer", "cancel"]
    answers: dict[str, str] = Field(default_factory=dict, max_length=20)


class Start(Session):
    turn: Identifier
    text: str = Field(max_length=100_000)
    mode: Literal["auto", "debug", "plan"] = "auto"
    model: str = Field(default="", max_length=250)
    provider: Identifier | Literal[""] = ""
    permission: Literal["default", "auto_approve_safe", "full_access"] = "default"
    attachments: list[Identifier] = Field(default_factory=list, max_length=10)


class Execution(Session):
    turn: Identifier


class Steer(Execution):
    instruction: str = Field(min_length=1, max_length=10_000)
    request_id: Identifier


class Task(Session):
    task: Identifier


class Approval(Session):
    request: Identifier
    kind: Literal["transactional", "server", "api"]
    approve: bool


class ModeResponse(Task):
    request: Identifier
    digest: str = Field(max_length=128)
    operation: Literal["approve", "deny", "answer"]
    answers: dict[str, str] = Field(default_factory=dict, max_length=20)


class Operation(Session):
    turn: Identifier
    operation: str = Field(min_length=1, max_length=200)
    attempt: Identifier
    operation_attempt: str = Field(default="", max_length=200)
    channel: Literal["stdout", "stderr", "combined", "diff", "result"]
    offset: int = Field(default=0, ge=0)


class Events(Session):
    after: int = Field(default=0, ge=0)


class CanvasAction(Session):
    surface: Annotated[str, Field(min_length=1, max_length=160)]
    component: Annotated[str, Field(min_length=1, max_length=128)]
    name: Annotated[str, Field(min_length=1, max_length=128)]
    action: Identifier
    context: dict[str, str | int | float | bool | None | list | dict] = Field(default_factory=dict, max_length=30)


class CanvasClose(Session):
    surface: Annotated[str, Field(min_length=1, max_length=160)]
    request: Identifier


class Attachment(Session):
    path: str = Field(min_length=1, max_length=4096)


class GitPreview(Workspace):
    operation: Literal["create_branch", "switch_branch", "commit"]
    value: str = Field(min_length=1, max_length=2000)


class GitApply(Workspace):
    action: Identifier
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")


class Diff(Workspace):
    path: str = Field(min_length=1, max_length=4096)
    staged: bool = False


METHODS = {
    "runtime.hello": Hello,
    "runtime.health": Parameters,
    "project.list": Parameters,
    "project.open": OpenProject,
    "project.view": ProjectView,
    "project.action": ProjectAction,
    "inbox.list": Session,
    "connector.telegram": Telegram,
    "computer.read": Session,
    "computer.configure": ComputerConfiguration,
    "computer.approve": ComputerApproval,
    "inbox.respond": InboxResponse,
    "session.list": Workspace,
    "session.create": Workspace,
    "session.describe": Session,
    "session.read": Session,
    "session.watch": Session,
    "session.delete": Session,
    "session.events": Events,
    "session.attach": Attachment,
    "canvas.surfaces": Session,
    "canvas.action": CanvasAction,
    "canvas.close": CanvasClose,
    "execution.start": Start,
    "execution.inspect": Session,
    "execution.steer": Steer,
    "execution.cancel": Execution,
    "execution.preview": Execution,
    "execution.pause": Task,
    "execution.resume": Task,
    "execution.approve": Approval,
    "execution.respond": ModeResponse,
    "execution.content": Operation,
    "taskboard.read": Workspace,
    "git.status": Workspace,
    "git.diff": Diff,
    "git.preview": GitPreview,
    "git.apply": GitApply,
    "settings.read": Parameters,
    "settings.models": ModelCatalogRequest,
    "settings.model_capabilities": ModelCapabilitiesRequest,
    "settings.credential": Credential,
    "settings.provider_url": ProviderURL,
    "settings.preferences": Parameters,
    "settings.configure": RuntimePreferences,
    "tools.catalog": Parameters,
    "mcp.read": Parameters,
    "mcp.save": McpSave,
    "mcp.state": McpState,
    "mcp.probe": McpTarget,
    "mcp.import": McpImport,
    "mcp.importcommit": IntegrationJob,
    "mcp.export": Parameters,
    "credentials.read": Parameters,
    "credentials.change": CredentialChange,
    "credentials.probe": CredentialTarget,
    "credentials.api": ApiCredential,
    "github.read": Parameters,
    "github.probe": Parameters,
    "github.connect": GitHubConnect,
    "github.disconnect": Parameters,
    "integrations.job": IntegrationJob,
    "integrations.cancel": IntegrationJob,
}


def read_frame(stream: BinaryIO) -> bytes | None:
    header = stream.read(4)
    if not header:
        return None
    if len(header) != 4:
        raise InvalidFrame("Incomplete frame header")
    size = struct.unpack(">I", header)[0]
    if not 0 < size <= MAX_FRAME_BYTES:
        raise InvalidFrame("Invalid frame size")
    data = stream.read(size)
    if len(data) != size:
        raise InvalidFrame("Incomplete frame body")
    return data


def encode_frame(payload: dict) -> bytes:
    data = json.dumps(payload, ensure_ascii=True, allow_nan=False).encode("ascii")
    if not 0 < len(data) <= MAX_FRAME_BYTES:
        raise InvalidFrame("Response exceeds the frame limit")
    return struct.pack(">I", len(data)) + data
