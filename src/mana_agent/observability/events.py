"""Shared metadata-only telemetry for runtime events and evaluation artifacts."""

from __future__ import annotations

import contextvars
import hashlib
import math
import re
import threading
import time
from collections import deque
from contextlib import contextmanager
from datetime import datetime, timezone
from enum import Enum
from typing import Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class EventType(str, Enum):
    TASK_STARTED = "task.started"
    TASK_COMPLETED = "task.completed"
    TASK_FAILED = "task.failed"
    TASK_CANCELLED = "task.cancelled"
    TASK_DELEGATED = "task.delegated"
    MODEL_REQUESTED = "model.requested"
    MODEL_COMPLETED = "model.completed"
    MODEL_FAILED = "model.failed"
    ROUTE_DECIDED = "route.decision"
    TOOL_SELECTED = "tool.selected"
    TOOL_DECISION = "tool.decision"
    TOOL_STARTED = "tool.started"
    TOOL_COMPLETED = "tool.completed"
    TOOL_FAILED = "tool.failed"
    TOOL_ADMISSION_REJECTED = "tool.admission_rejected"
    EVIDENCE_DISCOVERED = "evidence.discovered"
    CODING_EVIDENCE = "coding.evidence"
    CODING_SOURCE_READ = "coding.source_read"
    CODING_INVESTIGATION = "coding.investigation"
    CODING_FIRST_EDIT = "coding.first_edit"
    CODING_FIRST_MUTATION = "coding.first_mutation"
    REPOSITORY_RETRIEVAL = "repository.retrieval"
    CONTEXT_UPDATED = "context.updated"
    PROGRESS_DETECTED = "progress.detected"
    PROGRESS_ASSESSED = "progress.assessed"
    PROGRESS_STALLED = "progress.stalled"
    PLAN_REVISED = "plan.revised"
    PLAN_STARTED = "plan.started"
    CHECKPOINT_RESUME_QUEUED = "checkpoint.resume_queued"
    RECOVERY_STARTED = "recovery.started"
    RECOVERY_COMPLETED = "recovery.completed"
    VERIFICATION_STARTED = "verification.started"
    VERIFICATION_COMPLETED = "verification.completed"
    SCHEDULING_GRAPH = "scheduling.graph"
    SCHEDULING_REPAIR = "scheduling.repair"
    BUDGET_EXHAUSTED = "budget.exhausted"


class FailureCategory(str, Enum):
    TOOL_FAILURE = "TOOL_FAILURE"
    MODEL_FAILURE = "MODEL_FAILURE"
    PROVIDER_FAILURE = "PROVIDER_FAILURE"
    CONTEXT_OVERFLOW = "CONTEXT_OVERFLOW"
    REPETITIVE_ACTION = "REPETITIVE_ACTION"
    NO_PROGRESS = "NO_PROGRESS"
    EVIDENCE_NOT_FOUND = "EVIDENCE_NOT_FOUND"
    INVALID_PATCH = "INVALID_PATCH"
    VERIFICATION_FAILED = "VERIFICATION_FAILED"
    PLANNING_FAILURE = "PLANNING_FAILURE"
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
    ENVIRONMENT_FAILURE = "ENVIRONMENT_FAILURE"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    RECOVERY_EXHAUSTED = "RECOVERY_EXHAUSTED"


class TelemetryEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False, hide_input_in_errors=True)
    schema_version: Literal[1] = 1
    event_type: EventType
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    trace_id: str
    span_id: str
    parent_span_id: str | None = None
    run_id: str | None = None
    task_id: str | None = None
    session_id: str | None = None
    attempt_id: str | None = None
    engine: Literal["internal", "external", "scripted"] | None = None
    provider: str | None = None
    model: str | None = None
    tool: str | None = None
    action_id: str | None = None
    evidence_fingerprint: str | None = None
    action_fingerprint: str | None = None
    prompt_fingerprint: str | None = None
    tools_fingerprint: str | None = None
    duration_seconds: float | None = Field(default=None, ge=0)
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    billed_cost_usd: float | None = Field(default=None, ge=0)
    status: str | None = None
    failure: FailureCategory | None = None
    stage: str | None = None
    cause_code: str | None = None
    cause_confidence: Literal["confirmed", "suspected", "unknown"] = "unknown"
    prior_action_ids: tuple[str, ...] = ()
    recovery_strategy: str | None = None
    recovery_attempt: int | None = Field(default=None, ge=1)
    recovery_outcome: str | None = None
    completion_impact: str | None = None
    progress_classification: str | None = None
    progress_score: float | None = Field(default=None, ge=0, le=1)
    progress_confidence: float | None = Field(default=None, ge=0, le=1)
    progress_reason: str | None = None
    progress_policy: str | None = None
    repetition_detected: bool | None = None
    regression_detected: bool | None = None
    retrieval: dict[str, int | float | bool | str | None] | None = None
    coding: dict[str, int | float | bool | str | None] | None = None
    invocation_mode: Literal["direct", "programmatic", "delegated"] | None = None
    utility_policy: str | None = None
    utility_mode: Literal["disabled", "shadow", "advisory"] | None = None
    recommended_tool: str | None = None
    selected_tool: str | None = None
    missing_signals: tuple[str, ...] = ()
    redundancy_class: str | None = None
    evidence_gain: str | None = None
    utility_overhead_ms: float | None = Field(default=None, ge=0)
    scheduling: dict[str, int | float | bool | str | None] | None = None

    @field_validator("trace_id", "span_id", "parent_span_id", "run_id", "task_id", "session_id",
                     "attempt_id", "provider", "model", "tool", "action_id", "status", "stage",
                     "cause_code", "recovery_strategy", "recovery_outcome", "completion_impact",
                     "progress_classification", "progress_reason", "progress_policy",
                     "utility_policy", "recommended_tool", "selected_tool", "redundancy_class",
                     "evidence_gain")
    @classmethod
    def validate_identifier(cls, value):
        if value is not None and safe_identifier(value) is None:
            raise ValueError("telemetry identifiers must contain only metadata-safe characters")
        return value

    @field_validator("prior_action_ids")
    @classmethod
    def validate_prior_actions(cls, value):
        if len(value) > 32 or any(safe_identifier(item) is None for item in value):
            raise ValueError("telemetry action references are invalid")
        return value

    @field_validator("missing_signals")
    @classmethod
    def validate_missing_signals(cls, value):
        if len(value) > 16 or any(safe_identifier(item) is None for item in value):
            raise ValueError("telemetry missing-signal references are invalid")
        return value

    @field_validator("action_fingerprint", "evidence_fingerprint", "prompt_fingerprint", "tools_fingerprint")
    @classmethod
    def validate_digest(cls, value):
        if value is not None and _digest(value) is None:
            raise ValueError("telemetry fingerprint must be a SHA-256 digest")
        return value


_ALIASES = {
    "run.started": EventType.TASK_STARTED, "turn.started": EventType.TASK_STARTED,
    "run.finished": EventType.TASK_COMPLETED, "run.failed": EventType.TASK_FAILED,
    "turn.finished": EventType.TASK_COMPLETED, "turn.cancelled": EventType.TASK_CANCELLED,
    "model.started": EventType.MODEL_REQUESTED, "model.call.failed": EventType.MODEL_FAILED,
    "verification.finished": EventType.VERIFICATION_COMPLETED,
    "tool.finished": EventType.TOOL_COMPLETED, "tool.requested": EventType.TOOL_SELECTED,
    "tool.decision": EventType.TOOL_DECISION,
    "tool.cancelled": EventType.TOOL_FAILED, "tool.interrupted": EventType.TOOL_FAILED,
    "command.started": EventType.TOOL_STARTED, "command.completed": EventType.TOOL_COMPLETED,
    "tool.call.started": EventType.TOOL_STARTED, "tool.call.completed": EventType.TOOL_COMPLETED,
    "tool.call.failed": EventType.TOOL_FAILED,
    "plan.step.completed": EventType.PLAN_REVISED, "context.compacted": EventType.CONTEXT_UPDATED,
    "codex.turn.started": EventType.TASK_STARTED, "codex.turn.completed": EventType.TASK_COMPLETED,
    "codex.turn.cancelled": EventType.TASK_CANCELLED, "codex.turn.failed": EventType.TASK_FAILED,
    "codex.usage": EventType.MODEL_COMPLETED,
}
_CODES = {
    **dict.fromkeys(("permission_denied", "approval_required", "tool_not_authorized", "invalid_approval",
                     "sandbox_violation", "execution_authority_rejected", "execution_authority_required",
                     "unknown_tool", "tool_unavailable"), FailureCategory.PERMISSION_DENIED),
    **dict.fromkeys(("context_length_exceeded", "context_overflow", "context_budget_exceeded"), FailureCategory.CONTEXT_OVERFLOW),
    **dict.fromkeys(("repeated_search", "repetitive_action", "repeated_action"), FailureCategory.REPETITIVE_ACTION),
    **dict.fromkeys(("no_matches", "file_not_found", "evidence_not_found"), FailureCategory.EVIDENCE_NOT_FOUND),
    **dict.fromkeys(("patch_context_mismatch", "patch_context_not_found", "invalid_patch_format",
                     "stale_patch_source"), FailureCategory.INVALID_PATCH),
    **dict.fromkeys(("test_failed", "verification_failed", "unchanged_failed_check"), FailureCategory.VERIFICATION_FAILED),
    **dict.fromkeys(("budget_exceeded", "budget_exhausted"), FailureCategory.BUDGET_EXHAUSTED),
    **dict.fromkeys(("missing_dependency", "prerequisite_failed", "timeout", "lease_loss"), FailureCategory.ENVIRONMENT_FAILURE),
    **dict.fromkeys(("provider_error", "inference_timeout", "rate_limited", "authentication_failed"), FailureCategory.PROVIDER_FAILURE),
    "no_progress": FailureCategory.NO_PROGRESS,
    "no_engineering_progress": FailureCategory.NO_PROGRESS,
    "planning_failure": FailureCategory.PLANNING_FAILURE,
    "recovery_exhausted": FailureCategory.RECOVERY_EXHAUSTED,
}
_STAGE_FAILURES = {
    EventType.MODEL_FAILED: FailureCategory.MODEL_FAILURE,
    EventType.TOOL_FAILED: FailureCategory.TOOL_FAILURE,
    EventType.PROGRESS_STALLED: FailureCategory.NO_PROGRESS,
    EventType.BUDGET_EXHAUSTED: FailureCategory.BUDGET_EXHAUSTED,
}
_SAFE = re.compile(r"^[a-zA-Z0-9_.:/@+-]{1,160}$")
_SECRET_PREFIX = re.compile(r"(?i)(?:sk-|sk_|gh[pousr]_|github_pat_|xox[baprs]-|akia|aiza|eyj[a-z0-9])")


def _retrieval_measurements(value):
    if not isinstance(value, dict):
        return None
    fields = {key: _number(value.get(key)) for key in (
        "candidates", "files_examined", "indexed_files", "input_bytes", "cache_hits", "files_parsed",
        "index_ms", "fusion_ms", "deduplicated", "stale_rejected", "invalidated_entries",
    )}
    for channel in ("lexical", "bm25", "structure", "graph", "embedding"):
        fields[f"{channel}_ms"] = _number(value.get(f"{channel}_ms"))
        fields[f"{channel}_status"] = safe_identifier(value.get(f"{channel}_status"))
    fields["coverage_complete"] = value.get("coverage_complete") if type(value.get("coverage_complete")) is bool else None
    fields["scope_kind"] = value.get("scope_kind") if value.get("scope_kind") in ("literal", "filtered", "repository") else None
    fields["outcome"] = value.get("outcome") if value.get("outcome") in (
        "matches", "no_matches", "partial", "stale", "failed") else None
    return fields


def _scheduling_measurements(value):
    if not isinstance(value, dict):
        return None
    fields = {key: _number(value.get(key), integer=True) for key in (
        "node_count", "dependency_count", "ready_queue_size", "peak_concurrency",
        "reused_count", "invalidated_count", "makespan_ms", "repair_ms", "queue_wait_ms",
    )}
    fields["ready_policy"] = safe_identifier(value.get("ready_policy"))
    fields["serialization_reason"] = safe_identifier(value.get("serialization_reason"))
    return fields


def _coding_measurements(value):
    fields = {}
    for key in ("evidence_needed", "evidence_cache_hit"):
        if type(value.get(key)) is bool:
            fields[key] = value[key]
    for key in ("evidence_lookup_ms", "evidence_refresh_ms", "time_to_first_edit_ms",
                "time_to_first_successful_mutation_ms", "evidence_processing_ms", "recovery_processing_ms",
                "host_context_ms", "model_wait_ms", "tool_execution_ms"):
        if (measurement := _number(value.get(key))) is not None:
            fields[key] = measurement
    for key in ("evidence_files_reused", "evidence_files_refreshed", "redundant_reads_avoided",
                "investigation_calls", "model_requests_before_first_edit", "source_ranges_reused"):
        if (measurement := _number(value.get(key), integer=True)) is not None:
            fields[key] = measurement
    for key in ("source_read", "source_read_reason", "producer_task_id", "producer_actor_id", "producer_worker_id",
                "producer_job_id", "producer_operation_id", "producer_attempt_id"):
        if (identifier := safe_identifier(value.get(key))) is not None:
            fields[key] = identifier
    for key in ("claim_time", "producer_generation", "lines", "retained_lines"):
        if (measurement := _number(value.get(key))) is not None:
            fields[key] = measurement
    reason = value.get("evidence_reason")
    if reason in ("current", "missing_or_invalid", "revision_changed", "agent_mutation", "stale",
                  "source_unavailable", "mixed", "deleted", "conflict"):
        fields["evidence_reason"] = reason
    return fields or None


_DIGEST = re.compile(r"^[a-f0-9]{64}$")


def safe_identifier(value) -> str | None:
    if isinstance(value, str) and _SAFE.fullmatch(value) and not any(_SECRET_PREFIX.match(part) for part in re.split(r"[/@:]", value)):
        return value
    return None


def _digest(value) -> str | None:
    return value if isinstance(value, str) and _DIGEST.fullmatch(value) else None


def _number(value, *, integer=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value < 0 or not math.isfinite(value) or (integer and not isinstance(value, int)):
        return None
    return value


def _fraction(value):
    number = _number(value)
    return number if number is not None and number <= 1 else None


def project_event(event_type: str, payload: dict, *, defaults: dict | None = None) -> TelemetryEvent | None:
    """Project existing events without retaining prompts, arguments, output or error prose."""
    kind = _ALIASES.get(event_type)
    if kind is None:
        try:
            kind = EventType(event_type)
        except ValueError:
            return None
    fields = {**(defaults or {}), **payload}
    for key in ("run_id", "task_id", "session_id", "attempt_id", "trace_id", "parent_task_id"):
        if not fields.get(key) and (defaults or {}).get(key):
            fields[key] = defaults[key]
    nested = payload.get("metadata")
    if isinstance(nested, dict):
        fields = {**nested, **fields}
    status = safe_identifier(fields.get("status"))
    cancelled = status in {"cancelled", "canceled", "interrupted"}
    failed = status in {"failed", "error", "denied", "rejected", "timeout", "timed_out"} or fields.get("ok") is False
    if kind == EventType.TASK_COMPLETED:
        kind = EventType.TASK_CANCELLED if cancelled else EventType.TASK_FAILED if failed else kind
    if kind == EventType.TOOL_COMPLETED and failed:
        kind = EventType.TOOL_FAILED
    task = safe_identifier(fields.get("task_id"))
    session = safe_identifier(fields.get("session_id"))
    run = safe_identifier(fields.get("run_id"))
    trace = safe_identifier(fields.get("trace_id")) or run or session or task
    if not trace:
        return None
    operation = safe_identifier(fields.get("operation_id") or fields.get("request_id") or fields.get("call_id"))
    base = (task if kind.value.startswith("task.") else operation or safe_identifier(fields.get("event_id"))) or task or trace
    family = kind.value.partition(".")[0]
    attempt = safe_identifier(fields.get("attempt_id"))
    scope = trace if family == "task" else f"{trace}:{task or ''}:{attempt or ''}"
    if family == "recovery" and fields.get("recovery_strategy") == "native_replan" and (
        operation and re.fullmatch(r"coding-recovery-[0-9a-f]{32}", operation)
    ):
        # Native recovery IDs are unique and persisted across supervised attempts.
        scope = f"{trace}:{task or ''}"
    span = hashlib.sha256(f"{scope}:{family}:{base}".encode()).hexdigest()[:32]
    parent = safe_identifier(fields.get("parent_span_id") or fields.get("parent_event_id"))
    parent_task = safe_identifier(fields.get("parent_task_id")) if family == "task" else task
    if parent is None and parent_task:
        parent = hashlib.sha256(f"{trace}:task:{parent_task}".encode()).hexdigest()[:32]
    code = safe_identifier(fields.get("reason_code") or fields.get("error_code") or fields.get("cause_code"))
    code = code.lower() if code else None
    category = _CODES.get(code) if code else None
    if kind == EventType.VERIFICATION_COMPLETED and (failed or fields.get("passed") is False):
        category = category or FailureCategory.VERIFICATION_FAILED
    usage = fields.get("usage")
    if not isinstance(usage, dict) or usage.get("estimated") or usage.get("status") == "estimated":
        usage = {}
    latency = _number(fields.get("latency_seconds", fields.get("duration_seconds")))
    if latency is None and (milliseconds := _number(fields.get("duration_ms"))) is not None:
        latency = milliseconds / 1000
    engine = fields.get("engine") or fields.get("backend")
    strategy = safe_identifier(fields.get("recovery_strategy"))
    prior = fields.get("prior_action_ids")
    return TelemetryEvent(
        event_type=kind, trace_id=trace, span_id=span, parent_span_id=parent,
        run_id=run, task_id=task, session_id=session, attempt_id=attempt,
        engine={"codex": "external", "native": "internal", "local": "internal"}.get(engine, engine)
        if engine in {"codex", "native", "local", "internal", "external", "scripted"} else None,
        provider=safe_identifier(fields.get("provider")), model=safe_identifier(fields.get("model")),
        tool=safe_identifier(fields.get("tool_name") or fields.get("tool")), action_id=operation,
        action_fingerprint=_digest(fields.get("action_fingerprint")),
        evidence_fingerprint=_digest(fields.get("evidence_fingerprint")),
        prompt_fingerprint=_digest(fields.get("prompt_fingerprint")),
        tools_fingerprint=_digest(fields.get("tools_fingerprint")), duration_seconds=latency,
        input_tokens=_number(usage.get("input_tokens"), integer=True),
        output_tokens=_number(usage.get("output_tokens"), integer=True),
        billed_cost_usd=_number(usage.get("billed_cost_usd")), status=status,
        failure=category or (None if cancelled else _STAGE_FAILURES.get(kind)),
        stage=family, cause_code=code if category else None,
        cause_confidence="confirmed" if category else "unknown",
        prior_action_ids=tuple(filter(None, map(safe_identifier, prior[:32]))) if isinstance(prior, (list, tuple)) else (),
        recovery_strategy=strategy,
        recovery_attempt=_number(fields.get("recovery_attempt"), integer=True) or None,
        recovery_outcome=safe_identifier(fields.get("recovery_outcome")),
        completion_impact=safe_identifier(fields.get("completion_impact")),
        progress_classification=safe_identifier(fields.get("progress_classification")),
        progress_score=_fraction(fields.get("progress_score")),
        progress_confidence=_fraction(fields.get("progress_confidence")),
        progress_reason=safe_identifier(fields.get("progress_reason")),
        progress_policy=safe_identifier(fields.get("progress_policy")),
        repetition_detected=fields.get("repetition_detected") if type(fields.get("repetition_detected")) is bool else None,
        regression_detected=fields.get("regression_detected") if type(fields.get("regression_detected")) is bool else None,
        retrieval=_retrieval_measurements(fields.get("retrieval")) if kind == EventType.REPOSITORY_RETRIEVAL else None,
        coding=_coding_measurements(fields) if family == "coding" else None,
        scheduling=_scheduling_measurements(fields.get("scheduling"))
        if kind in {EventType.SCHEDULING_GRAPH, EventType.SCHEDULING_REPAIR} else None,
        invocation_mode=fields.get("invocation_mode") if kind == EventType.REPOSITORY_RETRIEVAL
        and fields.get("invocation_mode") in ("direct", "programmatic", "delegated") else None,
        utility_policy=safe_identifier(fields.get("utility_policy")),
        utility_mode=fields.get("utility_mode") if fields.get("utility_mode") in ("disabled", "shadow", "advisory") else None,
        recommended_tool=safe_identifier(fields.get("recommended_tool")),
        selected_tool=safe_identifier(fields.get("selected_tool")),
        missing_signals=tuple(filter(None, map(safe_identifier, fields.get("missing_signals") or ())))[:16]
        if isinstance(fields.get("missing_signals"), (list, tuple)) else (),
        redundancy_class=safe_identifier(fields.get("redundancy_class")),
        evidence_gain=safe_identifier(fields.get("evidence_gain")),
        utility_overhead_ms=_number(fields.get("utility_overhead_ms")),
    )


class BufferedTelemetry:
    """One bounded producer queue. Slow or broken sinks never block emitters."""

    def __init__(self, write: Callable, *, capacity: int = 1024):
        self.write = write
        self.capacity = capacity
        self._items = deque()
        self._condition = threading.Condition()
        self._worker: threading.Thread | None = None
        self._writing = False
        self._closed = False
        self.dropped = 0
        self.errors = 0
        self.peak_queued = 0

    def submit(self, item) -> None:
        with self._condition:
            if self._closed or len(self._items) >= self.capacity:
                self.dropped += 1
                return
            if self._worker is None:
                self._worker = threading.Thread(target=self._drain, name="mana-telemetry", daemon=True)
                self._worker.start()
            self._items.append(item)
            self.peak_queued = max(self.peak_queued, len(self._items))
            self._condition.notify()

    def _drain(self) -> None:
        with self._condition:
            while True:
                if not self._items:
                    if self._closed or not self._condition.wait(2):
                        self._worker = None
                        return
                    continue
                item = self._items.popleft()
                self._writing = True
                self._condition.release()
                try:
                    self.write(item)
                except Exception:
                    with self._condition:
                        self.errors += 1
                finally:
                    self._condition.acquire()
                    self._writing = False
                    self._condition.notify_all()

    def flush(self, timeout: float = 2, *, close: bool = False) -> dict[str, int | bool]:
        deadline = time.monotonic() + timeout
        with self._condition:
            if close:
                self._closed = True
                self._condition.notify_all()
            while self._items or self._writing:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._condition.wait(remaining)
            return {"dropped": self.dropped, "sink_errors": self.errors,
                    "drained": not self._items and not self._writing}


_SINK: contextvars.ContextVar = contextvars.ContextVar("mana_telemetry_sink", default=None)


@contextmanager
def telemetry_scope(sink: Callable, **defaults):
    token = _SINK.set((sink, defaults))
    try:
        yield
    finally:
        _SINK.reset(token)


def emit(event_type: str, **payload) -> None:
    scope = _SINK.get()
    try:
        from mana_agent.services.activity_context import current_activity_context
        activity = current_activity_context()
        repository_id = payload.pop("repository_id", None) or (activity.repository_id if activity else None)
        if scope is None and not repository_id:
            return
        sink, defaults = scope or (None, {})
        if activity:
            defaults = {**defaults, **activity.identity(), "session_id": activity.conversation_id,
                        "trace_id": defaults.get("trace_id") or activity.execution_id}
        if event := project_event(event_type, payload, defaults=defaults):
            if sink is not None:
                sink(event)
            elif repository_id:
                from .service import queue_telemetry
                queue_telemetry(repository_id, event)
    except Exception:
        # Telemetry has no execution authority, including when a sink is faulty.
        return
