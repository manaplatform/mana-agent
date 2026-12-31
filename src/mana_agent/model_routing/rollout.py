"""Explicitly approved policy rollout and evidence-based rollback."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from statistics import fmean
from typing import Literal

from pydantic import Field, model_validator

from mana_agent.model_routing.bandits import BanditPolicy, recommend
from mana_agent.model_routing.telemetry import (
    BASELINE, DecisionEvidence, EvidenceModel, ExecutionObservation, RolloutAudit, fingerprint,
)

Mode = Literal["disabled", "shadow", "canary", "active"]
_MAX_ARTIFACT_BYTES = 4 * 1024 * 1024


class GuardConfig(EvidenceModel):
    minimum: int = Field(default=20, ge=2)
    window: int = Field(default=200, ge=2, le=2000)
    success_drop: float = Field(default=0.05, ge=0, le=1)
    verification_increase: float = Field(default=0.05, ge=0, le=1)
    provider_failure_increase: float = Field(default=0.10, ge=0, le=1)
    latency_ratio: float = Field(default=1.5, ge=1)
    retry_increase: float = Field(default=0.5, ge=0)
    invalid_limit: int = Field(default=1, ge=1)

    @model_validator(mode="after")
    def check_window(self) -> GuardConfig:
        if self.minimum > self.window:
            raise ValueError("guard window is smaller than its minimum evidence")
        return self


class BaselineMetrics(EvidenceModel):
    verified_samples: int = Field(ge=0)
    success_rate: float = Field(ge=0, le=1)
    verification_failure_rate: float = Field(ge=0, le=1)
    provider_failure_rate: float = Field(ge=0, le=1)
    latency_seconds: float = Field(gt=0)
    retries: float = Field(ge=0)


class Qualification(EvidenceModel):
    policy_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    dataset_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    report_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    baselines: dict[str, BaselineMetrics]


class PolicyArtifact(EvidenceModel):
    schema_version: Literal[1] = 1
    policy: BanditPolicy
    qualification: Qualification | None = None

    @model_validator(mode="after")
    def validate_binding(self) -> PolicyArtifact:
        if self.qualification and (
            self.qualification.policy_digest != fingerprint(self.policy.model_dump(mode="json"))
            or self.qualification.dataset_digest != self.policy.dataset_digest
            or self.policy.source != "observed"
        ):
            raise ValueError("qualification must bind the exact observed-data policy")
        return self


class RolloutConfig(EvidenceModel):
    mode: Mode = "disabled"
    artifact_path: Path | None = None
    activation_id: str = Field(default="", pattern=r"^[a-zA-Z0-9_.-]{0,80}$")
    approved_digest: str = Field(default="", pattern=r"^([a-f0-9]{64})?$")
    basis_points: int = Field(default=0, ge=0, le=10_000)
    assignment_unit: Literal["task", "session"] = "session"
    categories: tuple[str, ...] = ()
    eligible_providers: tuple[str, ...] = ()
    eligible_models: tuple[str, ...] = ()
    guard: GuardConfig = GuardConfig()


@dataclass(frozen=True)
class RolloutChoice:
    audit: RolloutAudit
    selected: str
    propensity: float | None
    propensity_design: Literal["none", "deterministic", "stable_bucket"]
    rollback_reason: str = ""
    assignment_group: str = ""


class RoutingRollout:
    def __init__(self, config: RolloutConfig) -> None:
        self.config = config
        self._snapshot: tuple[tuple[int, int, int], PolicyArtifact, str] | None = None

    @property
    def activation(self) -> str:
        if self.config.mode not in {"canary", "active"} or not (
            self.config.activation_id and self.config.approved_digest
        ):
            return ""
        # Scope a rollback to the approved artifact and operator activation.
        # Percentage/mode changes cannot silently clear a rollback.
        return fingerprint([self.config.activation_id, self.config.approved_digest])

    def load(self) -> tuple[PolicyArtifact, str]:
        path = self.config.artifact_path
        if path is None:
            raise ValueError("policy artifact path is required")
        stat = path.stat()
        if stat.st_size > _MAX_ARTIFACT_BYTES:
            raise ValueError("routing policy artifact exceeds the configured format limit")
        identity = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
        cached = self._snapshot
        if cached is not None and identity == cached[0]:
            return cached[1], cached[2]
        with path.open("rb") as handle:
            artifact = PolicyArtifact.model_validate_json(handle.read(_MAX_ARTIFACT_BYTES + 1))
        digest = fingerprint(artifact.model_dump(mode="json"))
        self._snapshot = (identity, artifact, digest)
        return artifact, digest

    def choose(
        self, row: DecisionEvidence, *, can_apply: bool, reserved_verifier: str | None = None,
    ) -> RolloutChoice:
        config = self.config
        baseline = row.baseline_model
        if baseline is None:
            raise ValueError("rollout requires an existing baseline selection")
        known = row.baseline_policy == BASELINE
        propensity, design = (1.0, "deterministic") if known else (None, "none")

        def unchanged(audit: RolloutAudit, rollback_reason: str = "") -> RolloutChoice:
            return RolloutChoice(audit, baseline, propensity, design, rollback_reason)

        audit = RolloutAudit(mode=config.mode, activation=self.activation)
        if config.mode == "disabled":
            return unchanged(audit)
        if config.mode != "shadow" and not self.activation:
            return unchanged(audit.model_copy(update={"reason": "activation_required"}))
        try:
            artifact, digest = self.load()
        except (OSError, ValueError):
            return unchanged(audit.model_copy(update={"reason": "policy_unavailable"}), "corrupt_policy_evidence")
        policy = artifact.policy
        audit = audit.model_copy(update={"policy_version": policy.version})
        allowed = tuple(
            key for key in row.eligible
            if (not config.eligible_providers or key.partition("/")[0] in config.eligible_providers)
            and (not config.eligible_models or key in config.eligible_models)
            and (key == baseline or key != reserved_verifier)
        )
        if (
            baseline not in allowed
            or (config.categories and row.context.category not in config.categories)
            or len(allowed) < 2
        ):
            return unchanged(audit.model_copy(update={"reason": "outside_scope"}))
        assignment = row.task_id if config.assignment_unit == "task" else row.session_id
        recommendation = recommend(policy, row.context, row.execution_mode, allowed, baseline,
                                   seed=assignment or row.request_id)
        audit = audit.model_copy(update={"recommendation": recommendation.model,
                                        "uncertainty": recommendation.uncertainty,
                                        "reason": recommendation.reason})
        if config.mode == "shadow":
            return unchanged(audit)
        qualification = artifact.qualification
        if digest != config.approved_digest or qualification is None:
            return unchanged(audit.model_copy(update={"reason": "unqualified_artifact"}), "insufficient_policy_evidence")
        metrics = qualification.baselines.get(row.guard_scope)
        if metrics is None or metrics.verified_samples < config.guard.minimum:
            return unchanged(audit.model_copy(update={"reason": "unqualified_scope"}))
        if not (
            can_apply and known and assignment and config.categories
            and config.eligible_providers and config.eligible_models
        ):
            return unchanged(audit.model_copy(update={"reason": "existing_authority"}))
        if recommendation.model == baseline:
            return unchanged(audit)
        bucket = int(fingerprint([self.activation, assignment])[:16], 16) % 10_000
        percentage = config.basis_points if config.mode == "canary" else 10_000
        enrolled = bucket < percentage
        probability = percentage / 10_000
        selected = recommendation.model if enrolled else baseline
        audit = audit.model_copy(update={"bucket": bucket, "applied": enrolled,
                                        "reason": "enrolled" if enrolled else "control"})
        # Task buckets can be correlated across logged routes. The probability
        # applies to the assignment unit and needs clustered evaluation.
        return RolloutChoice(audit, selected, probability if enrolled else 1 - probability,
                             "stable_bucket", assignment_group=fingerprint(assignment))

    def guard(self, decision: DecisionEvidence, rows: list[ExecutionObservation]) -> str | None:
        if any(row.safety_violation or row.authorization_violation for row in rows):
            return "security_or_authorization_violation"
        config = self.config.guard
        if sum(row.invalid_decisions or 0 for row in rows) >= config.invalid_limit:
            return "invalid_routing_decisions"
        try:
            artifact, digest = self.load()
        except (OSError, ValueError):
            return "corrupt_policy_evidence"
        if digest != self.config.approved_digest or artifact.qualification is None:
            return "insufficient_policy_evidence"
        baseline = artifact.qualification.baselines.get(decision.guard_scope)
        if baseline is None or baseline.verified_samples < config.minimum:
            return "insufficient_policy_evidence"
        verified = [row.correctness for row in rows if row.correctness is not None]
        verification = [
            row.status == "verification_failed" for row in rows
            if row.status == "verification_failed" or row.correctness is True
        ]
        failures = [row.provider_failures > 0 for row in rows if row.provider_failures is not None]
        latency = [row.latency_seconds for row in rows if row.latency_seconds is not None]
        retries = [row.retries for row in rows if row.retries is not None]
        if len(verified) >= config.minimum and fmean(verified) < baseline.success_rate - config.success_drop:
            return "verified_success_decreased"
        if len(verification) >= config.minimum and fmean(verification) > baseline.verification_failure_rate + config.verification_increase:
            return "verification_failures_increased"
        if len(failures) >= config.minimum and fmean(failures) > baseline.provider_failure_rate + config.provider_failure_increase:
            return "provider_failures_increased"
        if len(latency) >= config.minimum and fmean(latency) > baseline.latency_seconds * config.latency_ratio:
            return "latency_increased"
        if len(retries) >= config.minimum and fmean(retries) > baseline.retries + config.retry_increase:
            return "retries_increased"
        if len(rows) >= config.window and min(map(len, (verified, verification, failures, latency, retries))) < config.minimum:
            return "insufficient_policy_evidence"
        return None
