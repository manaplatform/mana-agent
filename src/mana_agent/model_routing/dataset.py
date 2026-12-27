"""Build reproducible splits from observed actions and their exact outcomes."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from mana_agent.model_routing.telemetry import (
    DecisionEvidence, EvidenceModel, EvidenceSource, ExecutionObservation, fingerprint,
)

Split = Literal["calibration", "training", "held_out"]


class RoutingExample(EvidenceModel):
    split: Split
    decision: DecisionEvidence
    outcome: ExecutionObservation

    @model_validator(mode="after")
    def check_join(self) -> RoutingExample:
        if (
            self.decision.decision_id != self.outcome.decision_id
            or self.decision.selected_key != f"{self.outcome.provider}/{self.outcome.model}"
            or self.decision.source != self.outcome.source
            or self.outcome.recorded_at < self.decision.created_at
        ):
            raise ValueError("routing example lacks matching decision provenance")
        return self


class RoutingDataset(EvidenceModel):
    schema_version: Literal[1] = 1
    split_version: Literal[1] = 1
    source: EvidenceSource
    since: datetime
    examples: tuple[RoutingExample, ...]
    content_digest: str = Field(pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def check_split(self) -> RoutingDataset:
        if self.content_digest != fingerprint(self.model_dump(mode="json", exclude={"content_digest"})):
            raise ValueError("routing dataset digest mismatch")
        identities = set()
        attempts = set()
        for row in self.examples:
            if (
                row.decision.source != self.source or row.outcome.recorded_at < self.since
                or row.split != _split(row.decision)
                or row.outcome.result_id in identities
                or (row.outcome.task_id, row.outcome.attempt_id) in attempts
            ):
                raise ValueError("routing dataset has invalid source, split or duplicate attempt")
            identities.add(row.outcome.result_id)
            attempts.add((row.outcome.task_id, row.outcome.attempt_id))
        return self


def _split(decision: DecisionEvidence) -> Split:
    group = decision.group_id or decision.session_id or decision.task_id or decision.request_id
    bucket = int(fingerprint(["routing-dataset-v1", group])[:8], 16) % 100
    return "calibration" if bucket < 20 else "training" if bucket < 80 else "held_out"


def build_dataset(
    pairs: Iterable[tuple[DecisionEvidence, ExecutionObservation]],
    *, since: datetime, source: EvidenceSource = "observed",
) -> RoutingDataset:
    examples = tuple(
        RoutingExample(split=_split(decision), decision=decision, outcome=outcome)
        for decision, outcome in sorted(pairs, key=lambda pair: (
            pair[1].recorded_at, pair[1].result_id,
        ))
        if decision.source == source and outcome.recorded_at >= since
    )
    fields = dict(schema_version=1, split_version=1, source=source, since=since, examples=examples)
    unsigned = {**fields, "since": since.isoformat().replace("+00:00", "Z"),
                "examples": [row.model_dump(mode="json") for row in examples]}
    return RoutingDataset(**fields, content_digest=fingerprint(unsigned))
