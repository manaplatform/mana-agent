from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace

import pytest

from mana_agent.evals.recorder import SimpleEvaluationRecorder, use_eval_context
from mana_agent.gateway.entry_confidence import CalibrationArtifact, CalibrationBinding, CalibrationCurve, QualifiedCalibration
from mana_agent.gateway.entry_routing import (
    EntryRouteContext, EntryRouteRegistry, EntryRouter, EntryRoutingDecision, RouteAvailability, RouteRegistration,
    entry_routing_contract,
)
from mana_agent.llm.capabilities import ModelProfile, observation
from mana_agent.llm.engine import NativeLLMEngine
from mana_agent.llm.types import ModelResponse


def binding() -> CalibrationBinding:
    return CalibrationBinding(provider="openai", requested_model="fixture-alias", served_model="fixture-revision",
                              transport="responses", strategy="native_schema", configuration="a" * 64,
                              routing_contract=entry_routing_contract())


def _artifact(now: datetime, *, expired: bool = False) -> CalibrationArtifact:
    return CalibrationArtifact(schema_version=1, profiles=(QualifiedCalibration(
        binding=binding(), curve=CalibrationCurve(method="temperature", temperature=2.0),
        evaluation_digest="b" * 64, uncertainty_threshold=0.9,
        valid_from=now - timedelta(days=2), valid_until=now + timedelta(days=-1 if expired else 1),
    ),))


def _registry() -> EntryRouteRegistry:
    registry = EntryRouteRegistry()
    registry.register(RouteRegistration("conversation", "Direct reply", lambda: RouteAvailability(True)))
    return registry


@pytest.mark.parametrize("scenario", ["matched", "changed_revision", "expired", "repaired", "unknown_revision"])
def test_native_entry_router_keeps_calibration_advisory(monkeypatch, scenario):
    calls = []
    now = datetime.now(timezone.utc)
    payload = {"route": "conversation", "confidence": 0.6, "required_sources": ["none"],
               "reason": "PRIVATE FIXTURE REASON"}

    class OfflineAdapter:
        async def generate(self, request):
            calls.append(request)
            if scenario == "repaired" and len(calls) == 1:
                return ModelResponse(content=json.dumps({"route": "conversation"}))
            served = {"changed_revision": "different-revision", "unknown_revision": None}.get(scenario, binding().served_model)
            return ModelResponse(content=json.dumps(payload), configuration_observation={"served_model": served})

    model = NativeLLMEngine(provider=binding().provider, model=binding().requested_model,
                            endpoint="responses", api_key="offline", base_url="https://fixture.invalid",
                            adapter=OfflineAdapter())
    facts = dict.fromkeys(("input_text", "output_text", "native_structured_output"), True)
    facts.update(context_window=32768, max_output_tokens=4096)
    profile = ModelProfile(provider=binding().provider, model_id=binding().requested_model,
                           configuration_fingerprint=binding().configuration,
                           facts={key: observation(value, source="fixture", confidence=1) for key, value in facts.items()})
    monkeypatch.setattr(model, "profile", lambda *_args, **_kwargs: profile)
    router = EntryRouter(llm=model, registry=_registry(), calibration=_artifact(now, expired=scenario == "expired"))
    recorder = SimpleEvaluationRecorder()
    with use_eval_context(recorder):
        result = router.route(user_prompt="PRIVATE FIXTURE INPUT", context=EntryRouteContext("s", "c", "t"))

    assert result.confidence == 0.6
    assert result.route == "conversation" and result.response_kind == "task" and not result.clarification_question
    assert len(calls) == (2 if scenario == "repaired" else 1)
    if scenario == "matched":
        assert result.calibrated_confidence == pytest.approx(0.5505103)
        assert result.confidence_status == "uncertain"
        assert result.calibration_digest == "b" * 64
    else:
        assert result.calibrated_confidence is None and result.confidence_status == "uncalibrated"
    event = next(row["payload"] for row in recorder.events if row["type"] == "entry_routing.confidence")
    assert event["raw_confidence"] == result.confidence
    assert "PRIVATE FIXTURE" not in json.dumps(event)
    assert EntryRoutingDecision(**result.to_dict()).confidence_status == result.confidence_status


def test_untrusted_response_cannot_supply_calibrated_score():
    response = {"route": "conversation", "required_sources": ["none"], "reason": "answer", "confidence": 0.15,
                "calibrated_confidence": 1.0, "confidence_status": "calibrated"}
    router = EntryRouter(llm=SimpleNamespace(invoke=lambda _: response), registry=_registry())
    decision = router.route(user_prompt="Hello", context=EntryRouteContext("s", "c", "t"))
    assert decision.confidence == 0.15
    assert decision.confidence_status == "uncalibrated" and decision.calibrated_confidence is None


def test_artifact_rejects_invalid_or_duplicate_profiles(tmp_path):
    path = tmp_path / "calibration.json"
    assert CalibrationArtifact.load(path) is None
    now = datetime.now(timezone.utc)
    profile = _artifact(now).profiles[0].model_dump(mode="json")
    path.write_text(json.dumps({"schema_version": 1, "profiles": [profile]}), encoding="utf-8")
    assert CalibrationArtifact.load(path).lookup(binding(), now) is not None
    path.write_text(json.dumps({"schema_version": 1, "profiles": [profile, profile]}), encoding="utf-8")
    assert CalibrationArtifact.load(path) is None


def test_isotonic_plateaus_and_temperature_extremes_are_finite():
    curve = CalibrationCurve(method="isotonic", points=((0.1, 0.2), (0.5, 0.2), (0.8, 0.7)))
    assert curve.predict(0.0) == 0.2
    assert curve.predict(0.65) == pytest.approx(0.45)
    assert curve.predict(1.0) == 0.7
    extreme = CalibrationCurve(method="temperature", temperature=0.001)
    assert extreme.predict(0.0) == 0.0 and extreme.predict(1.0) == 1.0
