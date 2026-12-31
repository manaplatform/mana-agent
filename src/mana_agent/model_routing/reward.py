"""Quality-gated reward. Optional measurements remain nullable."""

from __future__ import annotations

from pydantic import Field, model_validator

from mana_agent.model_routing.telemetry import EvidenceModel, ExecutionObservation


class RewardConfig(EvidenceModel):
    version: str = "quality-first-v1"
    verification_weight: float = Field(default=2, ge=0)
    reliability_weight: float = Field(default=1, ge=0)
    recovery_weight: float = Field(default=1, ge=0)
    tool_weight: float = Field(default=1, ge=0)
    latency_weight: float = Field(default=1, ge=0)
    token_weight: float = Field(default=1, ge=0)
    cost_weight: float = Field(default=1, ge=0)
    tool_scale: float = Field(default=20, gt=0)
    latency_scale: float = Field(default=60, gt=0)
    token_scale: float = Field(default=20_000, gt=0)
    cost_scale: float = Field(default=0.5, gt=0)

    @model_validator(mode="after")
    def keep_verification_primary(self) -> RewardConfig:
        if self.verification_weight < max(self.tool_weight, self.latency_weight, self.token_weight, self.cost_weight):
            raise ValueError("verification weight must dominate each efficiency weight")
        return self


class Reward(EvidenceModel):
    value: float | None
    components: dict[str, float | None]


def score_reward(row: ExecutionObservation, config: RewardConfig) -> Reward:
    if row.safety_violation or row.authorization_violation:
        return Reward(value=0, components={"safety": 0})
    if row.correctness is False:
        return Reward(value=0, components={"correctness": 0})
    if row.correctness is not True or row.status != "completed":
        return Reward(value=None, components={"correctness": None})

    quality = {"scoped": 0.5, "runtime": 0.75, "independent": 1.0}
    if row.verification_quality not in quality:
        return Reward(value=None, components={"correctness": None})
    total_tokens = (
        row.input_tokens + row.output_tokens
        if row.input_tokens is not None and row.output_tokens is not None else None
    )

    def efficiency(value: float | None, scale: float) -> float | None:
        return None if value is None else 1 / (1 + value / scale)

    components = {
        "verification": quality[row.verification_quality],
        "reliability": efficiency(row.provider_failures, 1),
        "recovery": None if row.recovered is None else float(row.recovered),
        "tool": efficiency(row.tool_calls, config.tool_scale),
        "latency": efficiency(row.latency_seconds, config.latency_scale),
        "token": efficiency(total_tokens, config.token_scale),
        "cost": efficiency(row.cost, config.cost_scale),
    }
    weighted = {
        name: (value, getattr(config, f"{name}_weight")) for name, value in components.items()
    }
    total_weight = sum(weight for _, weight in weighted.values())
    bonus = sum(value * weight for value, weight in weighted.values() if value is not None)
    # Quality tiers are disjoint. Efficiency contributes only within a tier.
    return Reward(value=0.55 + 0.30 * components["verification"] + 0.06 * bonus / max(1, total_weight),
                  components={"correctness": 1, **components})
