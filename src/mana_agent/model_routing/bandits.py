"""Disjoint LinUCB and contextual Thompson sampling over frozen linear posteriors."""

from __future__ import annotations

from collections import Counter
import math
import random
from typing import Literal

from pydantic import Field, model_validator

from mana_agent.model_routing.dataset import RoutingDataset
from mana_agent.model_routing.reward import RewardConfig, score_reward
from mana_agent.model_routing.telemetry import (
    EvidenceModel, EvidenceSource, RoutingContext, fingerprint,
)

Algorithm = Literal["deterministic", "linucb", "contextual_thompson"]
DIMENSIONS = 32


def _dot(left, right) -> float:
    return sum(x * y for x, y in zip(left, right, strict=True))


def features(context: RoutingContext, execution_mode: str) -> tuple[float, ...]:
    vector = [0.0] * DIMENSIONS
    vector[:5] = [
        1.0, min(1.0, math.log1p(context.prompt_tokens + context.retrieved_tokens) / 14),
        min(1.0, math.log1p(context.response_tokens) / 12), float(context.previous_verification_failed),
        min(1.0, math.log1p(context.similar_task_failures + int(context.retry)) / 4),
    ]
    tags = [(key, getattr(context, key)) for key in ("category", "complexity", "risk", "role", "lane")]
    tags.extend((("mode", execution_mode), ("workflow", context.workflow_mode),
                 ("transport", context.transport_mode)))
    for key in ("languages", "frameworks", "required_tools", "required_capabilities", "context_requirements"):
        tags.extend((key, value) for value in getattr(context, key))
    scale = 1 / math.sqrt(len(tags))
    for tag in tags:
        bucket = int(fingerprint(tag)[:8], 16)
        vector[5 + (bucket // 2) % (DIMENSIONS - 5)] += scale if bucket % 2 else -scale
    return tuple(vector)


def _cholesky(matrix: tuple[tuple[float, ...], ...]) -> list[list[float]]:
    factor = [[0.0] * DIMENSIONS for _ in range(DIMENSIONS)]
    for i, row in enumerate(matrix):
        for j in range(i + 1):
            value = row[j] - sum(factor[i][k] * factor[j][k] for k in range(j))
            if i == j:
                if value <= 0:
                    raise ValueError("bandit covariance must be positive definite")
                factor[i][j] = math.sqrt(value)
            else:
                factor[i][j] = value / factor[j][j]
    return factor


class Arm(EvidenceModel):
    mean: tuple[float, ...]
    covariance: tuple[tuple[float, ...], ...]
    evidence: dict[str, int]

    @model_validator(mode="after")
    def validate_matrix(self) -> Arm:
        if len(self.mean) != DIMENSIONS or len(self.covariance) != DIMENSIONS or any(
            len(row) != DIMENSIONS for row in self.covariance
        ):
            raise ValueError("bandit feature dimension mismatch")
        if any(value < 1 for value in self.evidence.values()) or any(
            not math.isclose(self.covariance[i][j], self.covariance[j][i], abs_tol=1e-10)
            for i in range(DIMENSIONS) for j in range(i)
        ):
            raise ValueError("invalid arm statistics")
        _cholesky(self.covariance)
        return self


class BanditPolicy(EvidenceModel):
    schema_version: Literal[1] = 1
    feature_version: Literal[1] = 1
    version: str = Field(min_length=1, max_length=120)
    algorithm: Algorithm
    source: EvidenceSource
    dataset_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    reward: RewardConfig
    minimum_evidence: int = Field(default=10, ge=2)
    exploration: float = Field(default=0.15, ge=0, le=10)
    arms: dict[str, Arm] = Field(default_factory=dict)


class Recommendation(EvidenceModel):
    model: str
    uncertainty: float | None = None
    reason: Literal["deterministic", "insufficient_evidence", "ranked"]


def recommend(
    policy: BanditPolicy, context: RoutingContext, execution_mode: str,
    eligible: tuple[str, ...], baseline: str, *, seed: str,
) -> Recommendation:
    if baseline not in eligible:
        raise ValueError("baseline is outside the admitted candidate set")
    if policy.algorithm == "deterministic":
        return Recommendation(model=baseline, reason="deterministic")
    vector = features(context, execution_mode)
    arms = {
        key: policy.arms[key] for key in eligible
        if key in policy.arms and policy.arms[key].evidence.get(context.category, 0) >= policy.minimum_evidence
    }
    if baseline not in arms or len(arms) < 2:
        return Recommendation(model=baseline, reason="insufficient_evidence")
    scores = []
    for key, arm in arms.items():
        uncertainty = math.sqrt(max(0.0, _dot(vector, [_dot(row, vector) for row in arm.covariance])))
        mean = _dot(vector, arm.mean)
        if policy.algorithm == "linucb":
            score = mean + policy.exploration * uncertainty
        else:
            # Only the scalar projection x·theta is needed for this context.
            draw = random.Random(fingerprint([policy.version, seed, key])).gauss(0, 1)
            score = mean + policy.exploration * uncertainty * draw
        scores.append((score, key == baseline, key, uncertainty))
    _, _, selected, uncertainty = max(scores)
    return Recommendation(model=selected, uncertainty=uncertainty, reason="ranked")


def fit_policy(
    dataset: RoutingDataset, *, version: str, algorithm: Algorithm,
    reward: RewardConfig = RewardConfig(), minimum_evidence: int = 10, exploration: float = 0.15,
) -> BanditPolicy:
    # Sherman–Morrison updates for inverse ridge precision. Fit only observed
    # rewards for the action taken, on the training split.
    inverse: dict[str, list[list[float]]] = {}
    target: dict[str, list[float]] = {}
    counts: dict[str, Counter[str]] = {}
    for row in dataset.examples if algorithm != "deterministic" else ():
        if row.split != "training":
            continue
        key = row.decision.selected_key
        value = score_reward(row.outcome, reward).value
        if key is None or key not in row.decision.eligible or value is None:
            continue
        vector = features(row.decision.context, row.decision.execution_mode)
        if key not in inverse:
            inverse[key] = [[float(i == j) for j in range(DIMENSIONS)] for i in range(DIMENSIONS)]
            target[key] = [0.0] * DIMENSIONS
            counts[key] = Counter()
        matrix = inverse[key]
        product = [_dot(line, vector) for line in matrix]
        denominator = 1 + _dot(vector, product)
        for i in range(DIMENSIONS):
            target[key][i] += value * vector[i]
            for j in range(DIMENSIONS):
                matrix[i][j] -= product[i] * product[j] / denominator
        counts[key][row.decision.context.category] += 1
    arms = {
        key: Arm(mean=tuple(_dot(row, target[key]) for row in matrix),
                 covariance=tuple(tuple(row) for row in matrix), evidence=dict(counts[key]))
        for key, matrix in inverse.items()
    }
    return BanditPolicy(version=version, algorithm=algorithm, source=dataset.source,
                        dataset_digest=dataset.content_digest, reward=reward,
                        minimum_evidence=minimum_evidence, exploration=exploration, arms=arms)
