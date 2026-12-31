from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

import pytest
from pydantic import ValidationError

from mana_agent.evals.entry_routing_confidence import (
    CaptureBundle, CapturedDecision, ClassificationDataset, EvaluationScope, Outcome, evaluate_captures,
)
from mana_agent.gateway.entry_confidence import CalibrationBinding


def _inputs(source="scripted_fixture", missing_provider=False):
    raw = (Path(__file__).resolve().parents[2] / "evals/fixtures/p2-e0-v1.json").read_bytes()
    dataset = ClassificationDataset.model_validate_json(raw)
    digest = sha256(raw).hexdigest()
    binding = CalibrationBinding(provider="fixture", requested_model="alias", served_model="version-1",
                                 transport="responses", strategy="native_schema", configuration="1" * 64,
                                 routing_contract="2" * 64)
    rows = tuple(CapturedDecision(
        case_id=case.case_id, binding=binding,
        outcome=case.acceptable[0] if index % 2 else Outcome(
            route="conversation" if case.acceptable[0].route != "conversation" else "search",
            required_sources=("none",) if case.acceptable[0].route != "conversation" else ("search",),
        ), raw_confidence=0.97,
    ) for index, case in enumerate(dataset.cases))
    captures = CaptureBundle(schema_version=1, source=source, approval_reference="test-only-receipt",
                             dataset_digest=digest, captured_at=datetime.now(timezone.utc), rows=rows)
    bindings = (binding, binding.model_copy(update={"provider": "missing"})) if missing_provider else (binding,)
    scope = EvaluationScope(schema_version=1, dataset_digest=digest, frozen_at=captures.captured_at, required_bindings=bindings,
                            minimum_per_split=14, minimum_per_category=2, minimum_per_correctness_outcome=2,
                            uncertainty_threshold=0.8, validity_days=30)
    return dataset, captures, scope, digest


@pytest.mark.parametrize(("source", "missing_provider", "artifact_expected"), [
    ("scripted_fixture", False, False),
    ("authorized_provider_capture", True, False),
    ("authorized_provider_capture", False, True),
])
def test_fit_distinguishes_coverage_and_fixture_evidence(source, missing_provider, artifact_expected):
    dataset, captures, scope, digest = _inputs(source, missing_provider)
    report, artifact = evaluate_captures(dataset, captures, scope, dataset_digest=digest, evaluation_digest="3" * 64)
    assert report["coverage_complete"] is (not missing_provider)
    assert report["bindings"][0]["held_out_brier_improved"]
    assert report["bindings"][0]["held_out"]["latency_count"] == 0
    assert (artifact is not None) is artifact_expected


def test_holdout_cannot_change_method_choice_or_fit():
    dataset, captures, scope, digest = _inputs("authorized_provider_capture")
    held_out_ids = {case.case_id for case in dataset.cases if case.split == "held-out"}
    modified = captures.model_copy(update={"rows": tuple(
        row.model_copy(update={"raw_confidence": 0.01}) if row.case_id in held_out_ids else row for row in captures.rows
    )})
    before, _ = evaluate_captures(dataset, captures, scope, dataset_digest=digest, evaluation_digest="3" * 64)
    after, _ = evaluate_captures(dataset, modified, scope, dataset_digest=digest, evaluation_digest="3" * 64)
    assert before["bindings"][0]["fit_scores"] == after["bindings"][0]["fit_scores"]
    assert before["bindings"][0]["calibration"] == after["bindings"][0]["calibration"]
    assert before["bindings"][0]["held_out"] != after["bindings"][0]["held_out"]


def test_capture_rejects_repeated_observation_and_unknown_scope():
    dataset, captures, scope, digest = _inputs()
    duplicate = captures.model_dump()
    duplicate["rows"] += (duplicate["rows"][0],)
    with pytest.raises(ValidationError, match="repeated decision"):
        CaptureBundle.model_validate(duplicate)
    with pytest.raises(ValueError, match="frozen dataset digest"):
        evaluate_captures(dataset, captures, scope, dataset_digest="0" * 64, evaluation_digest="3" * 64)


def test_missing_and_rejected_decisions_are_visible():
    dataset, captures, scope, digest = _inputs("authorized_provider_capture")
    rejected = captures.rows[-1].model_copy(update={"status": "rejected", "raw_confidence": None, "outcome": None})
    observations = captures.model_copy(update={"rows": (*captures.rows[1:-1], rejected)})
    report, artifact = evaluate_captures(dataset, observations, scope, dataset_digest=digest, evaluation_digest="3" * 64)
    assert not report["coverage_complete"] and artifact is None
    binding = report["bindings"][0]
    assert binding["missing_cases"] == [captures.rows[0].case_id]
    assert binding["held_out"]["capture_status_counts"]["rejected"] == 1
    assert binding["held_out"]["scored_count"] < binding["held_out"]["count"]
