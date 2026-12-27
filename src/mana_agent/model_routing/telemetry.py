"""Allowlisted routing evidence. Never serialize a routing request or model reply."""

from __future__ import annotations

from datetime import datetime
from hashlib import sha256
import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from mana_agent.model_routing.models import RoutingRequest

SCHEMA_VERSION = 1
BASELINE = "deterministic-v1"
MODEL_DIRECTED = "model-directed-v1"
EvidenceSource = Literal["observed", "synthetic"]

_TASK_TYPES = frozenset({
    "artifact", "coding", "multi_task_child", "multi_task_root", "orchestration",
    "research", "routing", "routine", "verification", "role_assignment", "planning",
    "debug", "auto", "conversation", "tool",
})
_FAILURE_KINDS = frozenset({
    "provider_error", "authentication", "rate_limit", "invalid_tool_call",
    "unsupported_parameter", "malformed_output", "verification_failure", "timeout",
    "authorization_violation", "security_violation", "invalid_routing_decision", "unknown",
})
_LABEL = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_./:@+\-]{0,159}\Z")
_SECRET = re.compile(r"(?:sk-|ghp_|github_pat_|xox[baprs]-|AKIA)[A-Za-z0-9_-]{8,}|://", re.I)


def fingerprint(value: Any) -> str:
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def safe_label(value: str) -> str:
    return value if _LABEL.fullmatch(value) and not _SECRET.search(value) else ""


def safe_id(value: str) -> str:
    return safe_label(value) or (f"id_{fingerprint(value)}" if value else "")


def known_failure(value: str) -> str:
    return value if value in _FAILURE_KINDS else "unknown"


def labels(values) -> tuple[str, ...]:
    return tuple(sorted({label for value in values if (label := safe_label(value))}))[:128]


def rejection_codes(reasons: tuple[str, ...]) -> tuple[str, ...]:
    prefixes = {
        "model is unavailable": "model_unavailable",
        "role ": "role_unsupported",
        "context/output limits": "context_unknown",
        "Text or token-limit": "context_unknown",
        "model capabilities are unknown": "capability_unknown",
        "Text capability": "capability_unsupported",
        "model cannot call tools": "tools_unsupported",
        "required tools": "tools_unsupported",
        "required capabilities": "capability_unsupported",
        "latency class": "latency_limit",
        "provider/model circuit": "circuit_open",
        "pricing is UNKNOWN": "pricing_unknown",
        "model pricing is unknown": "pricing_unknown",
        "estimated implementation cost": "spend_limit",
        "estimated tokens": "token_limit",
        "confidence ": "confidence_below_minimum",
    }
    return tuple(sorted({
        next((code for prefix, code in prefixes.items() if reason.startswith(prefix)), "eligibility_gate")
        for reason in reasons
    }))


class EvidenceModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class RoutingContext(EvidenceModel):
    category: str
    complexity: str
    risk: str
    role: str
    lane: str
    workflow_mode: str = ""
    transport_mode: str = ""
    languages: tuple[str, ...] = ()
    frameworks: tuple[str, ...] = ()
    required_tools: tuple[str, ...] = ()
    required_capabilities: tuple[str, ...] = ()
    context_requirements: tuple[str, ...] = ()
    prompt_tokens: int = Field(default=0, ge=0)
    retrieved_tokens: int = Field(default=0, ge=0)
    response_tokens: int = Field(default=0, ge=0)
    previous_verification_failed: bool = False
    similar_task_failures: int = Field(default=0, ge=0)
    retry: bool = False

    @classmethod
    def from_request(cls, request: RoutingRequest, *, retry: bool = False) -> RoutingContext:
        return cls(
            category=request.task_type if request.task_type in _TASK_TYPES else "other",
            complexity=request.complexity.value, risk=request.risk.value,
            role=safe_label(request.role), lane=safe_label(request.execution_lane),
            workflow_mode=request.workflow_mode if request.workflow_mode in {"auto", "debug", "plan"} else "",
            transport_mode=request.transport_mode if request.transport_mode in {"auto", "realtime", "batch"} else "",
            languages=labels(request.repository.languages), frameworks=labels(request.repository.frameworks),
            required_tools=labels(request.required_tools), required_capabilities=labels(request.required_capabilities),
            context_requirements=labels(request.context_requirements),
            prompt_tokens=request.expected_prompt_tokens, retrieved_tokens=request.retrieved_context_tokens,
            response_tokens=request.expected_response_tokens,
            previous_verification_failed=request.previous_verification_failed,
            similar_task_failures=request.similar_task_failures, retry=retry,
        )


class RejectedCandidate(EvidenceModel):
    model: str
    reasons: tuple[str, ...]


class RolloutAudit(EvidenceModel):
    mode: Literal["disabled", "shadow", "canary", "active"] = "disabled"
    policy_version: str = ""
    activation: str = ""
    bucket: int | None = Field(default=None, ge=0, lt=10_000)
    recommendation: str | None = None
    uncertainty: float | None = Field(default=None, ge=0)
    reason: str = "disabled"
    applied: bool = False


class DecisionEvidence(EvidenceModel):
    schema_version: Literal[1] = SCHEMA_VERSION
    source: EvidenceSource = "observed"
    created_at: datetime
    decision_id: str
    request_id: str
    task_id: str = ""
    session_id: str = ""
    group_id: str = ""
    spirit_id: str = ""
    spirit_version: int | None = Field(default=None, ge=1)
    context: RoutingContext
    policy_version: str
    baseline_policy: str
    baseline_revision: str = ""
    baseline_model: str | None = None
    eligible: tuple[str, ...] = ()
    rejected: tuple[RejectedCandidate, ...] = ()
    provider: str | None = None
    selected_model: str | None = None
    execution_mode: str = ""
    confidence: float | None = Field(default=None, ge=0, le=1)
    estimated_input_tokens: int | None = Field(default=None, ge=0)
    estimated_output_tokens: int | None = Field(default=None, ge=0)
    context_window: int | None = Field(default=None, gt=0)
    propensity: float | None = Field(default=None, gt=0, le=1)
    propensity_design: Literal["none", "deterministic", "stable_bucket"] = "none"
    assignment_group: str = ""
    fallback_of_decision_id: str = ""
    previous_failure: str = ""
    failure: str = ""
    rollout: RolloutAudit = RolloutAudit()

    @property
    def guard_scope(self) -> str:
        return "/".join((
            self.context.category, self.context.lane, self.context.workflow_mode,
            self.context.transport_mode, self.execution_mode, self.baseline_revision,
        ))

    @property
    def selected_key(self) -> str | None:
        if self.provider is None or self.selected_model is None:
            return None
        return f"{self.provider}/{self.selected_model}"


class ExecutionObservation(EvidenceModel):
    schema_version: Literal[1] = SCHEMA_VERSION
    source: EvidenceSource = "observed"
    recorded_at: datetime
    decision_id: str
    task_id: str
    attempt_id: str
    result_id: str
    verification_id: str | None = None
    verification_receipts: tuple[str, ...] = ()
    provider: str
    model: str
    status: Literal["completed", "verification_failed", "failed", "cancelled", "budget_exhausted"]
    correctness: bool | None = None
    verification_quality: Literal["contract", "scoped", "runtime", "independent"] | None = None
    provider_failures: int | None = Field(default=None, ge=0)
    invalid_decisions: int | None = Field(default=None, ge=0)
    safety_violation: bool = False
    authorization_violation: bool = False
    observed_model_call: bool = False
    recovered: bool | None = None
    tool_calls: int | None = Field(default=None, ge=0)
    latency_seconds: float | None = Field(default=None, ge=0)
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    cost: float | None = Field(default=None, ge=0)
    retries: int | None = Field(default=None, ge=0)

    @field_validator("task_id", "attempt_id", "result_id", "decision_id")
    @classmethod
    def identity_required(cls, value: str) -> str:
        if not value:
            raise ValueError("execution evidence requires a durable identity")
        return value

    @model_validator(mode="after")
    def validate_receipt(self) -> ExecutionObservation:
        if self.correctness is not None and (not self.verification_id or self.verification_quality is None):
            raise ValueError("correctness requires a qualifying verification receipt")
        if self.correctness is True and self.status != "completed":
            raise ValueError("verified success requires a completed execution")
        return self
