"""Advisory confidence for an already validated entry routing decision."""

from __future__ import annotations

import logging
import math
from bisect import bisect_left
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, model_validator

from mana_agent.llm.types import DecisionResponseEvidence

logger = logging.getLogger(__name__)
Probability = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Identity = Annotated[str, Field(min_length=1, max_length=256)]
_MAX_ARTIFACT_BYTES = 256 * 1024


class CalibrationBinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: Identity
    requested_model: Identity
    served_model: Identity
    transport: Identity
    strategy: Literal["native_schema", "tool_call", "text_json"]
    configuration: Digest
    routing_contract: Digest

    @classmethod
    def from_response(cls, evidence: DecisionResponseEvidence, contract: str) -> CalibrationBinding | None:
        if evidence.repaired or not evidence.served_model or not evidence.configuration:
            return None
        try:
            return cls(
                provider=evidence.provider, requested_model=evidence.requested_model,
                served_model=evidence.served_model, transport=evidence.transport,
                strategy=evidence.strategy, configuration=evidence.configuration, routing_contract=contract,
            )
        except ValidationError:
            return None


class CalibrationCurve(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    method: Literal["temperature", "isotonic"]
    temperature: Annotated[float, Field(gt=0, allow_inf_nan=False)] | None = None
    points: tuple[tuple[Probability, Probability], ...] = Field(default=(), max_length=256)

    @model_validator(mode="after")
    def check_method(self) -> CalibrationCurve:
        if self.method == "temperature":
            if self.temperature is None or self.points:
                raise ValueError("Temperature scaling requires only a positive temperature")
        elif self.temperature is not None or len(self.points) < 2 or any(
            left[0] >= right[0] or left[1] > right[1] for left, right in zip(self.points, self.points[1:])
        ):
            raise ValueError("Isotonic points must have ordered inputs and nondecreasing probabilities")
        return self

    def predict(self, raw: float) -> float:
        if self.temperature is not None:
            # Bound the input for finite log odds and evaluate the logistic
            # function on the numerically stable side of zero.
            bounded = min(1 - 1e-7, max(1e-7, raw))
            scaled = math.log(bounded / (1 - bounded)) / self.temperature
            inverse = math.exp(-abs(scaled))
            return 1 / (1 + inverse) if scaled >= 0 else inverse / (1 + inverse)
        index = bisect_left(self.points, (raw, -1.0))
        if index == 0:
            return self.points[0][1]
        if index == len(self.points):
            return self.points[-1][1]
        (left_x, left_y), (right_x, right_y) = self.points[index - 1:index + 1]
        return left_y + (right_y - left_y) * (raw - left_x) / (right_x - left_x)


class QualifiedCalibration(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    binding: CalibrationBinding
    curve: CalibrationCurve
    evaluation_digest: Digest
    valid_from: AwareDatetime
    valid_until: AwareDatetime
    uncertainty_threshold: Probability

    @model_validator(mode="after")
    def check_validity(self) -> QualifiedCalibration:
        if self.valid_until <= self.valid_from:
            raise ValueError("Calibration validity must have a positive duration")
        return self


class CalibrationArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1]
    profiles: tuple[QualifiedCalibration, ...] = Field(max_length=128)

    @model_validator(mode="after")
    def unique_bindings(self) -> CalibrationArtifact:
        if len({profile.binding for profile in self.profiles}) != len(self.profiles):
            raise ValueError("Calibration profiles must have unique bindings")
        return self

    @classmethod
    def load(cls, path: Path) -> CalibrationArtifact | None:
        try:
            with path.open("rb") as handle:
                data = handle.read(_MAX_ARTIFACT_BYTES + 1)
            if len(data) > _MAX_ARTIFACT_BYTES:
                raise ValueError("Calibration artifact exceeds its size limit")
            return cls.model_validate_json(data)
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            logger.warning("Ignoring unreadable or invalid entry routing calibration")
            return None

    def lookup(self, binding: CalibrationBinding, now: datetime | None = None) -> QualifiedCalibration | None:
        current = now or datetime.now(timezone.utc)
        return next((profile for profile in self.profiles
                     if profile.binding == binding and profile.valid_from <= current < profile.valid_until), None)
