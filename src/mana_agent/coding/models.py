"""Typed contracts shared by coding backend implementations."""

from __future__ import annotations

from mana_agent.batch.policy import PendingBatchOperation, TaskExecutionPolicy

from datetime import datetime, timezone
from pathlib import Path
import re
from enum import Enum
from typing import Any, Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from mana_agent.coding_research_contracts import CodingDebuggingReport
from mana_agent.config.user_config import DEFAULT_CODING_BACKEND


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


_SECRET_KEY = re.compile(r"(?:api[_-]?key|authorization|password|secret|token|credential)", re.I)
_BEARER = re.compile(r"(?i)\b(Bearer\s+)[A-Za-z0-9._~+/=-]+")
_OUTPUT_LIMIT = 8_000

ISOLATED_CHECK_TOOL = "verify_coding_change"
CODING_RESULT_TOOL = "submit_coding_result"


class CodingActivity(str, Enum):
    INVESTIGATING = "investigating"
    READING = "reading"
    SEARCHING = "searching"
    EDITING = "editing"
    EXECUTING = "executing"
    DEBUGGING = "debugging"
    VERIFYING = "verifying"
    REVIEWING = "reviewing"


def redact_event_value(value: Any, *, key: str = "") -> Any:
    """Redact credentials and bound high-volume provider output at the boundary."""

    if key and _SECRET_KEY.search(key) and key not in {
        "token_usage",
        "input_tokens",
        "output_tokens",
        "cached_tokens",
        "reasoning_tokens",
    }:
        return "[REDACTED]"
    if isinstance(value, dict):
        return {str(k): redact_event_value(v, key=str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_event_value(item) for item in value]
    if isinstance(value, str):
        cleaned = _BEARER.sub(r"\1[REDACTED]", value)
        return cleaned if len(cleaned) <= _OUTPUT_LIMIT else f"{cleaned[:_OUTPUT_LIMIT]}… [truncated]"
    return value


class CodingTask(BaseModel):
    model_config = ConfigDict(frozen=True, extra="allow")

    task_id: str
    goal: str
    allowed_files: list[str] = Field(default_factory=list)
    requirements: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    verification_commands: list[str] = Field(default_factory=list)
    relevant_context: str = ""
    requires_repository_write: bool = True
    task_created_at: datetime | None = None
    execution_mode: str = "auto"
    execution_policy: TaskExecutionPolicy = Field(default_factory=TaskExecutionPolicy)
    context: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _handle_plan_mode(cls, data: Any) -> Any:
        if isinstance(data, dict):
            mode = str(data.get("execution_mode") or "").strip().lower()
            if mode in {"plan", "plan_only"}:
                data.setdefault("requires_repository_write", False)
        return data

    @field_validator("task_id", "goal")
    @classmethod
    def _required_text(cls, value: str) -> str:
        cleaned = str(value or "").strip()
        if not cleaned:
            raise ValueError("value is required")
        return cleaned


class WorkspaceContext(BaseModel):
    model_config = ConfigDict(frozen=True)

    repository_path: Path
    worktree_path: Path
    working_directory: Path | None = None
    branch_name: str = ""
    repository_instructions: str = ""
    sandbox: Literal["readOnly", "workspaceWrite"] = "workspaceWrite"
    approval_policy: Literal["untrusted", "on-request", "never"] = "never"
    allow_in_place_write: bool = False

    @model_validator(mode="after")
    def _validate_paths(self) -> "WorkspaceContext":
        repository = self.repository_path.expanduser().resolve()
        worktree = self.worktree_path.expanduser().resolve()
        working = (
            self.working_directory.expanduser().resolve()
            if self.working_directory is not None
            else worktree
        )
        if not repository.is_dir():
            raise ValueError(f"repository path does not exist: {repository}")
        if not worktree.is_dir():
            raise ValueError(f"worktree path does not exist: {worktree}")
        if not working.is_dir():
            raise ValueError(f"working directory does not exist: {working}")
        try:
            working.relative_to(worktree)
        except ValueError as exc:
            raise ValueError("working directory must be inside the assigned worktree") from exc
        if self.sandbox == "readOnly":
            return self
        if repository == worktree and not self.allow_in_place_write:
            raise ValueError("writing coding tasks require an isolated worktree")
        return self


class AgentEvent(BaseModel):
    """Backend-neutral, persistence-safe live coding event.

    ``visibility`` and ``semantic_kind`` are protocol/state labels. They decide
    whether an event may reach user-facing surfaces; raw model prose is never
    inferred safe from text content.
    """

    event_id: str = Field(default_factory=lambda: f"coding-{uuid.uuid4().hex}")
    event_type: str
    task_id: str
    parent_event_id: str | None = None
    backend: str = "codex"
    sequence: int = Field(default=0, ge=0)
    status: Literal["queued", "running", "waiting", "success", "failed", "cancelled", "waiting_approval", "timed_out", "interrupted"] = "running"
    title: str = ""
    summary: str = ""
    thread_id: str = ""
    turn_id: str = ""
    tool_name: str = ""
    command: str = ""
    path: str = ""
    duration_ms: int | None = Field(default=None, ge=0)
    token_usage: dict[str, Any] | None = None
    cost: float | None = None
    model: str = ""
    error: str = ""
    output_preview: str = ""
    # internal | progress | terminal — see coding.event_visibility
    visibility: Literal["internal", "progress", "terminal"] = "internal"
    # Normalized semantic category (assistant_generation, tool_execution, …)
    semantic_kind: str = ""
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=_utc_now)
    agent_id: str = ""
    subagent_id: str = ""
    parent_agent_id: str = ""
    root_task_id: str = ""
    parent_task_id: str = ""
    attempt_id: str = ""
    attempt_generation: int = 0
    operation_id: str = ""
    operation_attempt_id: str = ""
    producer_sequence: int = 0
    execution_mode: str = ""

    @model_validator(mode="after")
    def _redact_and_bound(self) -> "AgentEvent":
        from mana_agent.coding.event_visibility import classify_coding_event
        kind, visibility = classify_coding_event(self.event_type, tool_name=self.tool_name)
        if "visibility" not in self.model_fields_set:
            object.__setattr__(self, "visibility", visibility.value)
        if not self.semantic_kind:
            object.__setattr__(self, "semantic_kind", kind.value)
        object.__setattr__(self, "summary", redact_event_value(self.summary))
        object.__setattr__(self, "error", redact_event_value(self.error))
        object.__setattr__(self, "output_preview", redact_event_value(self.output_preview))
        object.__setattr__(self, "payload", redact_event_value(self.payload))
        return self


class CodingTaskResult(BaseModel):
    task_id: str
    worker_id: str
    backend: str
    status: Literal["completed", "failed", "cancelled", "waiting"]
    pending_operation: PendingBatchOperation | None = None
    human_input: dict[str, str] = Field(default_factory=dict)
    debugging_report: CodingDebuggingReport | None = None
    continuation_context: dict[str, Any] = Field(default_factory=dict)
    summary: str = ""
    adaptive_result: dict[str, Any] | None = None
    investigation_result: dict[str, Any] | None = None
    missing_evidence: list[dict[str, Any]] = Field(default_factory=list)
    patch_proposal: str = Field(default="", exclude=True, repr=False)
    changed_files: list[str] = Field(default_factory=list)
    commands_run: list[str] = Field(default_factory=list)
    tests_run: list[str] = Field(default_factory=list)
    tests_passed: bool = False
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    branch_name: str = ""
    commit_sha: str | None = None
    token_usage: dict[str, int] | None = None
    thread_id: str = ""
    turn_id: str = ""
    task_created_at: datetime | None = None
    scheduled_at: datetime | None = None
    worker_claimed_at: datetime | None = None
    provider_started_at: datetime | None = None
    provider_completed_at: datetime | None = None
    task_completed_at: datetime | None = None
    duration_breakdown: dict[str, int] = Field(default_factory=dict)
    # Provider-owned lifecycle evidence is forwarded unchanged to the
    # execution supervisor and durable result escrow.
    codex_metadata: Any | None = None


def compute_duration_breakdown(
    *,
    task_created_at: datetime | str | None = None,
    scheduled_at: datetime | str | None = None,
    worker_claimed_at: datetime | str | None = None,
    provider_started_at: datetime | str | None = None,
    provider_completed_at: datetime | str | None = None,
    task_completed_at: datetime | str | None = None,
) -> dict[str, int]:
    """Compute separated durations in milliseconds across lifecycle milestones."""
    def _to_dt(val: datetime | str | None) -> datetime | None:
        if isinstance(val, datetime):
            return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
        if isinstance(val, str) and val.strip():
            try:
                parsed = datetime.fromisoformat(val.replace("Z", "+00:00"))
                return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
            except Exception:
                return None
        return None

    t_created = _to_dt(task_created_at)
    t_scheduled = _to_dt(scheduled_at)
    t_claimed = _to_dt(worker_claimed_at)
    t_p_start = _to_dt(provider_started_at)
    t_p_done = _to_dt(provider_completed_at)
    t_done = _to_dt(task_completed_at)

    def _diff_ms(start: datetime | None, end: datetime | None) -> int:
        if start is not None and end is not None:
            return max(0, int((end - start).total_seconds() * 1000))
        return 0

    breakdown: dict[str, int] = {}
    if t_created and t_scheduled:
        breakdown["queue_delay_ms"] = _diff_ms(t_created, t_scheduled)
    if t_scheduled and t_claimed:
        breakdown["worker_acquisition_delay_ms"] = _diff_ms(t_scheduled, t_claimed)
    if t_claimed and t_p_start:
        breakdown["provider_startup_delay_ms"] = _diff_ms(t_claimed, t_p_start)
    if t_p_start and t_p_done:
        breakdown["provider_execution_time_ms"] = _diff_ms(t_p_start, t_p_done)
    if t_p_done and t_done:
        breakdown["finalization_time_ms"] = _diff_ms(t_p_done, t_done)
    if t_created and t_done:
        breakdown["total_task_duration_ms"] = _diff_ms(t_created, t_done)
    return breakdown


class CodingBackendDecision(BaseModel):
    """Model-produced backend selection. There is deliberately no fallback field."""

    decision_id: str
    coding_required: bool
    selected_backend: str | None = None
    parallelizable: bool = False
    estimated_complexity: Literal["low", "medium", "high"]
    requires_repository_write: bool
    required_verification: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(min_length=1)
    safe_to_continue: bool

    @model_validator(mode="after")
    def _validate_selection(self) -> "CodingBackendDecision":
        if self.coding_required and not str(self.selected_backend or "").strip():
            raise ValueError("selected_backend is required for coding tasks")
        if self.coding_required and self.selected_backend not in {"codex", "external", "internal"}:
            raise ValueError(
                f"Invalid backend '{self.selected_backend}'. "
                "Allowed backends: 'external', 'internal', 'codex'."
            )
        if not self.safe_to_continue and self.selected_backend:
            raise ValueError("an unsafe decision must not select a backend")
        return self


CodingEngineMode = Literal["internal", "external"]


class InternalCodingEngineConfig(BaseModel):
    model_config = ConfigDict(frozen=True, populate_by_name=True)

    enabled: bool = True
    programmatic_tool_calling: bool = True
    use_registered_tools: bool = True
    max_tool_calls_per_program: int = Field(default=50, ge=1, alias="max_tool_calls")
    program_timeout_seconds: int = Field(default=300, ge=1)
    max_parallel_tool_calls: int = Field(default=10, ge=1)

    # Parallel scheduling and batch execution configuration
    batch_operations_enabled: bool = True
    max_batch_size: int = Field(default=50, ge=1)
    max_batch_bytes: int = Field(default=2_000_000, ge=1000)
    max_concurrency: int = Field(default=10, ge=1)
    parallel_scheduling_enabled: bool = True
    cache_enabled: bool = True
    cache_ttl_seconds: int = Field(default=300, ge=0)
    rollback_on_batch_failure: bool = True
    tool_utility_mode: Literal["disabled", "shadow", "advisory"] = "shadow"

    @property
    def max_tool_calls(self) -> int:
        return self.max_tool_calls_per_program


class ExternalCodingEngineConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    provider: str = "codex"
    enabled: bool = True


class CodingEngineSettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    mode: CodingEngineMode = DEFAULT_CODING_BACKEND
    internal: InternalCodingEngineConfig = Field(default_factory=InternalCodingEngineConfig)
    external: ExternalCodingEngineConfig = Field(default_factory=ExternalCodingEngineConfig)


class CodingStatus(BaseModel):
    model_config = ConfigDict(frozen=True)

    task_id: str
    status: Literal["queued", "running", "waiting", "completed", "failed", "cancelled"]
    backend: str
    duration_ms: int | None = None
    changed_files: list[str] = Field(default_factory=list)
    error: str = ""


__all__ = [
    "AgentEvent",
    "CodingBackendDecision",
    "CodingEngineMode",
    "CodingEngineSettings",
    "CodingStatus",
    "CodingTask",
    "CodingTaskResult",
    "CodingDebuggingReport",
    "ExternalCodingEngineConfig",
    "InternalCodingEngineConfig",
    "WorkspaceContext",
    "compute_duration_breakdown",
    "redact_event_value",
]
