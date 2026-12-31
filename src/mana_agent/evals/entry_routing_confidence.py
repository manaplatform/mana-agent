"""Score sealed entry decisions against labels authored independently of the router."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from datetime import timedelta
from statistics import mean, median, stdev
from typing import Annotated, Literal, Sequence, get_args

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from mana_agent.gateway.entry_confidence import (
    CalibrationArtifact, CalibrationBinding, CalibrationCurve, Digest, Identity, Probability, QualifiedCalibration,
)
from mana_agent.gateway.entry_routing import EntryRouteName, RequiredSource

Category = Literal["coding", "debugging", "planning", "research", "general", "ambiguous", "multi_intent"]
CATEGORIES = get_args(Category)
Split = Literal["calibration", "held-out"]


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Outcome(_Record):
    route: EntryRouteName
    required_sources: tuple[RequiredSource, ...]
    workflow_mode: Literal["auto", "debug"] | None = None
    requested_effect: Literal["read", "write"] | None = None
    response_kind: Literal["task", "status", "clarification"] = "task"

    @model_validator(mode="after")
    def check_coding_fields(self) -> Outcome:
        if self.route == "coding":
            if self.workflow_mode is None or self.requested_effect is None:
                raise ValueError("Coding outcomes require a mode and requested effect")
        elif self.workflow_mode is not None or self.requested_effect is not None:
            raise ValueError("Only coding outcomes can carry a workflow")
        if not self.required_sources or len(set(self.required_sources)) != len(self.required_sources):
            raise ValueError("An outcome requires distinct source identifiers")
        return self

    def comparison_key(self) -> tuple:
        return (self.route, frozenset(self.required_sources), self.workflow_mode, self.requested_effect, self.response_kind)


class LabeledCase(_Record):
    case_id: Identity
    family: Identity
    split: Split
    category: Category
    prompt: Annotated[str, Field(min_length=1, max_length=12000)]
    acceptable: tuple[Outcome, ...] = Field(min_length=1)


class ClassificationDataset(_Record):
    schema_version: Literal[1]
    cases: tuple[LabeledCase, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_splits(self) -> ClassificationDataset:
        if len({case.case_id for case in self.cases}) != len(self.cases):
            raise ValueError("Dataset case IDs must be unique")
        normalized_prompts = {" ".join(case.prompt.casefold().split()) for case in self.cases}
        if len(normalized_prompts) != len(self.cases):
            raise ValueError("Duplicate prompts cannot support independent evaluation")
        families: dict[str, Split] = {}
        for case in self.cases:
            if families.setdefault(case.family, case.split) != case.split:
                raise ValueError("Prompt families may not cross evaluation splits")
        for split in ("calibration", "held-out"):
            if {case.category for case in self.cases if case.split == split} != set(CATEGORIES):
                raise ValueError(f"{split} must cover every task category")
        return self


class CapturedDecision(_Record):
    case_id: Identity
    binding: CalibrationBinding
    status: Literal["accepted", "score_unavailable", "rejected"] = "accepted"
    outcome: Outcome | None = None
    raw_confidence: Probability | None = None
    decision_latency_seconds: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None = None

    @model_validator(mode="after")
    def validate_observation(self) -> CapturedDecision:
        if (self.outcome is None) != (self.status == "rejected"):
            raise ValueError("Only a rejected capture lacks an accepted route outcome")
        if (self.raw_confidence is not None) != (self.status == "accepted"):
            raise ValueError("Only a usable accepted score can enter calibration")
        return self


class CaptureBundle(_Record):
    schema_version: Literal[1]
    source: Literal["authorized_provider_capture", "scripted_fixture"]
    approval_reference: Identity | None = None
    dataset_digest: Digest
    captured_at: AwareDatetime
    rows: tuple[CapturedDecision, ...]

    @model_validator(mode="after")
    def validate_rows(self) -> CaptureBundle:
        if self.source == "authorized_provider_capture" and not self.approval_reference:
            raise ValueError("Provider captures must cite their scoped collection approval")
        if len({(row.binding, row.case_id) for row in self.rows}) != len(self.rows):
            raise ValueError("A repeated decision cannot increase coverage for a case")
        return self


class EvaluationScope(_Record):
    schema_version: Literal[1]
    dataset_digest: Digest
    frozen_at: AwareDatetime
    required_bindings: tuple[CalibrationBinding, ...] = Field(min_length=1, max_length=128)
    minimum_per_split: int = Field(ge=4)
    minimum_per_category: int = Field(ge=1)
    minimum_per_correctness_outcome: int = Field(ge=2)
    uncertainty_threshold: Probability
    validity_days: int = Field(gt=0)

    @model_validator(mode="after")
    def unique_bindings(self) -> EvaluationScope:
        if len(set(self.required_bindings)) != len(self.required_bindings):
            raise ValueError("Evaluation scope must identify each binding once")
        return self


def _is_correct(case: LabeledCase, outcome: Outcome | None) -> bool:
    return outcome is not None and outcome.comparison_key() in {label.comparison_key() for label in case.acceptable}


def _brier(pairs: Sequence[tuple[float, bool]]) -> float:
    return mean((prediction - correct) ** 2 for prediction, correct in pairs)


def _isotonic(pairs: Sequence[tuple[float, bool]]) -> CalibrationCurve:
    # Pool adjacent violators after coalescing equal model scores.
    counts: dict[float, Counter] = defaultdict(Counter)
    for prediction, correct in pairs:
        counts[prediction][correct] += 1
    blocks: list[tuple[float, float, int, int]] = []
    for score, outcomes in sorted(counts.items()):
        blocks.append((score, score, outcomes[True], sum(outcomes.values())))
        while len(blocks) > 1:
            start, _, left_success, left_count = blocks[-2]
            _, end, right_success, right_count = blocks[-1]
            if left_success * right_count <= right_success * left_count:
                break
            blocks[-2:] = [(start, end, left_success + right_success, left_count + right_count)]
    points = {edge: successes / count for start, end, successes, count in blocks for edge in (start, end)}
    # Bound the exported curve size using the ordered score knots.
    ordered = sorted({0.0: next(iter(points.values())), 1.0: next(reversed(points.values())), **points}.items())
    if len(ordered) > 256:
        ordered = [ordered[index * (len(ordered) - 1) // 255] for index in range(256)]
    return CalibrationCurve(method="isotonic", points=tuple(ordered))


def _fit(method: str, pairs: Sequence[tuple[float, bool]]) -> CalibrationCurve:
    if method == "isotonic":
        return _isotonic(pairs)
    curves = (CalibrationCurve(method="temperature", temperature=value)
              for value in (0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 5.0))
    return min(curves, key=lambda curve: _brier([(curve.predict(raw), correct) for raw, correct in pairs]))


def _choose_curve(rows: Sequence[tuple[LabeledCase, CapturedDecision]]) -> tuple[CalibrationCurve, dict[str, float]]:
    by_family = {family: index % 3 for index, family in enumerate(sorted({case.family for case, _ in rows}))}
    folds = [[] for _ in range(3)]
    for case, row in rows:
        assert row.raw_confidence is not None
        folds[by_family[case.family]].append((row.raw_confidence, _is_correct(case, row.outcome)))
    scores = {}
    for method in ("temperature", "isotonic"):
        predictions = []
        for index, validation in enumerate(folds):
            training = [pair for other, fold in enumerate(folds) if other != index for pair in fold]
            curve = _fit(method, training)
            predictions.extend((curve.predict(raw), correct) for raw, correct in validation)
        scores[method] = _brier(predictions)
    return _fit(min(scores, key=scores.__getitem__), [pair for fold in folds for pair in fold]), scores


def _calibration_metrics(pairs: Sequence[tuple[float, bool]]) -> dict:
    groups: dict[int, list[tuple[float, bool]]] = defaultdict(list)
    for probability, correct in pairs:
        groups[min(9, int(probability * 10))].append((probability, correct))
    high = [correct for probability, correct in pairs if probability >= 0.9]
    return {
        "brier": _brier(pairs),
        "ece": sum(len(group) * abs(mean(p for p, _ in group) - mean(y for _, y in group))
                   for group in groups.values()) / len(pairs),
        "high_confidence_count": len(high),
        "incorrect_high_confidence": high.count(False),
        "bins": {index: len(group) for index, group in sorted(groups.items())},
    }


def summarize(rows: Sequence[tuple[LabeledCase, CapturedDecision]], curve: CalibrationCurve | None = None) -> dict:
    if not rows:
        return {"count": 0}
    correctness = [_is_correct(case, row.outcome) for case, row in rows]
    pairs = [(row.raw_confidence, correct) for (_, row), correct in zip(rows, correctness)
             if row.raw_confidence is not None]
    expected = Counter(case.acceptable[0].route for case, _ in rows)
    predicted = Counter(row.outcome.route for _, row in rows if row.outcome is not None)
    matched = Counter(row.outcome.route for case, row in rows
                      if row.outcome is not None and case.acceptable[0].route == row.outcome.route)
    safe_to_proceed = [row for case, row in rows if all(label.response_kind != "clarification" for label in case.acceptable)]
    unnecessary = sum(row.outcome is not None and row.outcome.response_kind == "clarification" for row in safe_to_proceed)
    latency = sorted(row.decision_latency_seconds for _, row in rows if row.decision_latency_seconds is not None)
    calibrated = [(curve.predict(raw), correct) for raw, correct in pairs] if curve else []
    gains = [(raw - correct) ** 2 - (adjusted - correct) ** 2
             for (raw, correct), (adjusted, _) in zip(pairs, calibrated)]
    return {
        "count": len(rows), "correct": sum(correctness), "accuracy": mean(correctness),
        "capture_status_counts": dict(Counter(row.status for _, row in rows)), "scored_count": len(pairs),
        "macro_f1_preferred_route": mean(2 * matched[route] / (expected[route] + predicted[route])
                                         for route in expected.keys() | predicted.keys()),
        "unnecessary_clarification_count": unnecessary,
        "clarification_denominator": len(safe_to_proceed),
        "unnecessary_clarification_rate": unnecessary / len(safe_to_proceed) if safe_to_proceed else None,
        "latency_count": len(latency), "latency_median_seconds": median(latency) if latency else None,
        "latency_p95_seconds": latency[math.ceil(0.95 * len(latency)) - 1] if latency else None,
        "raw": _calibration_metrics(pairs) if pairs else None,
        "calibrated": _calibration_metrics(calibrated) if calibrated else None,
        "brier_gain_mean": mean(gains) if gains else None,
        "brier_gain_sample_stddev": stdev(gains) if len(gains) > 1 else None,
    }


def evaluate_captures(
    dataset: ClassificationDataset, captures: CaptureBundle, scope: EvaluationScope, *, dataset_digest: str,
    evaluation_digest: str,
) -> tuple[dict, CalibrationArtifact | None]:
    if dataset_digest != captures.dataset_digest or dataset_digest != scope.dataset_digest:
        raise ValueError("Captures and the preregistered scope must match the frozen dataset digest")
    if scope.frozen_at > captures.captured_at:
        raise ValueError("The evaluation scope must be frozen before capture")
    cases = {case.case_id: case for case in dataset.cases}
    by_binding: dict[CalibrationBinding, list] = defaultdict(list)
    for row in captures.rows:
        if row.case_id not in cases or row.binding not in scope.required_bindings:
            raise ValueError("Capture row is outside the frozen case or profile scope")
        by_binding[row.binding].append((cases[row.case_id], row))

    groups, profiles = [], []
    for binding in scope.required_bindings:
        splits = {split: [(case, row) for case, row in by_binding[binding] if case.split == split]
                  for split in ("calibration", "held-out")}
        scored = {split: [(case, row) for case, row in rows if row.raw_confidence is not None]
                  for split, rows in splits.items()}
        gaps = []
        missing = sorted(cases.keys() - {case.case_id for case, _ in by_binding[binding]})
        if missing:
            gaps.append("missing preregistered observations")
        for split, rows in scored.items():
            if len(rows) < scope.minimum_per_split:
                gaps.append(f"{split}: insufficient scored cases")
            strata = Counter(case.category for case, _ in rows)
            gaps.extend(f"{split}/{name}: insufficient cases" for name in CATEGORIES
                        if strata[name] < scope.minimum_per_category)
            outcomes = Counter(_is_correct(case, row.outcome) for case, row in rows)
            if min(outcomes[True], outcomes[False]) < scope.minimum_per_correctness_outcome:
                gaps.append(f"{split}: insufficient correct or incorrect outcomes")
        if len({case.family for case, _ in scored["calibration"]}) < 3:
            gaps.append("calibration: fewer than three prompt families")

        curve, fit_scores = (None, {}) if gaps else _choose_curve(scored["calibration"])
        held_out = summarize(splits["held-out"], curve)
        improved = bool(curve and held_out["calibrated"]["brier"] < held_out["raw"]["brier"])
        if improved and captures.source == "authorized_provider_capture":
            profiles.append(QualifiedCalibration(
                binding=binding, curve=curve, evaluation_digest=evaluation_digest,
                valid_from=captures.captured_at, valid_until=captures.captured_at + timedelta(days=scope.validity_days),
                uncertainty_threshold=scope.uncertainty_threshold,
            ))
        groups.append({
            "binding": binding.model_dump(), "coverage_gaps": gaps, "missing_cases": missing, "fit_scores": fit_scores,
            "selected_method": curve.method if curve else None, "calibration": summarize(splits["calibration"], curve),
            "held_out": held_out, "held_out_brier_improved": improved,
            "held_out_by_category": {name: summarize([(case, row) for case, row in splits["held-out"]
                                                       if case.category == name], curve) for name in CATEGORIES},
        })
    coverage_complete = all(not group["coverage_gaps"] for group in groups)
    report = {"source": captures.source, "coverage_complete": coverage_complete, "bindings": groups,
              "candidate_profiles": len(profiles)}
    artifact = CalibrationArtifact(schema_version=1, profiles=tuple(profiles)) if coverage_complete and profiles else None
    return report, artifact
