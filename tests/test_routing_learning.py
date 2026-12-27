from datetime import datetime, timezone
from pathlib import Path

from mana_agent.model_routing.bandits import fit_policy, recommend
from mana_agent.model_routing.dataset import build_dataset
from mana_agent.model_routing.evaluation import replay
from mana_agent.model_routing.journal import RoutingJournal
from mana_agent.model_routing.reward import RewardConfig, score_reward
from mana_agent.model_routing.rollout import BaselineMetrics, GuardConfig, RolloutConfig, RoutingRollout
from mana_agent.model_routing.telemetry import (
    BASELINE, DecisionEvidence, ExecutionObservation, RolloutAudit, RoutingContext,
)

NOW = datetime(2026, 12, 27, tzinfo=timezone.utc)
CONTEXT = RoutingContext(category="coding", complexity="low", risk="low", role="coding", lane="coding")
CANDIDATES = ("one/model-a", "two/model-b")


def _decision(index, *, key=CANDIDATES[0], source="observed"):
    provider, model = key.split("/", 1)
    return DecisionEvidence(
        created_at=NOW, decision_id=f"decision-{index}", request_id=f"request-{index}",
        task_id=f"task-{index}", session_id=f"session-{index}", context=CONTEXT, source=source,
        policy_version=BASELINE, baseline_policy=BASELINE, baseline_model=CANDIDATES[0],
        eligible=CANDIDATES, provider=provider, selected_model=model, execution_mode="single",
        propensity=1, propensity_design="deterministic",
    )


def _outcome(decision, *, success=True):
    return ExecutionObservation(
        recorded_at=NOW, source=decision.source, decision_id=decision.decision_id,
        task_id=decision.task_id, attempt_id=f"attempt-{decision.task_id}",
        result_id=f"result-{decision.task_id}", verification_id=f"verification-{decision.task_id}",
        provider=decision.provider, model=decision.selected_model,
        status="completed" if success else "verification_failed", correctness=success,
        verification_quality="runtime", latency_seconds=2, input_tokens=100, output_tokens=25,
        retries=0, provider_failures=0, cost=0.0, observed_model_call=True,
    )


def test_unverified_and_unsafe_outcomes_earn_no_efficiency_reward():
    successful = _outcome(_decision(1))
    reward = score_reward(successful, RewardConfig())
    assert reward.value > 0
    assert reward.components["cost"] == 1
    assert score_reward(successful.model_copy(update={"cost": None}), RewardConfig()).components["cost"] is None
    assert score_reward(successful.model_copy(update={"correctness": None}), RewardConfig()).value is None
    assert score_reward(successful.model_copy(update={"authorization_violation": True}), RewardConfig()).value == 0
    assert score_reward(_outcome(_decision(2), success=False), RewardConfig()).value == 0


def test_journal_deduplicates_across_writers_and_fences_a_rolled_back_admission(tmp_path: Path):
    first = RoutingJournal(tmp_path / "evidence.sqlite3")
    second = RoutingJournal(first.path)
    decision = _decision(1).model_copy(update={"rollout": RolloutAudit(
        mode="canary", activation="activation", policy_version="p3-1", applied=True,
    )})
    first.record_decision(decision, decision)
    outcome = _outcome(decision)
    assert first.record_observation(outcome, decision, lambda rows: "invalid_routing_decisions")
    assert not second.record_observation(outcome, decision)
    baseline = _decision(2)
    candidate = _decision(3, key=CANDIDATES[1]).model_copy(update={"rollout": decision.rollout})
    assert second.record_decision(candidate, baseline) == baseline
    assert second.get_decision(candidate.decision_id) is None
    assert list(second.observations_since(NOW.isoformat())) == [(decision, outcome)]


def test_dataset_keeps_session_together_and_never_labels_unselected_candidates():
    first = _decision(1)
    second = _decision(2).model_copy(update={"session_id": first.session_id})
    synthetic = _decision(3, source="synthetic")
    dataset = build_dataset([(first, _outcome(first)), (second, _outcome(second)),
                             (synthetic, _outcome(synthetic))], since=NOW)
    assert len(dataset.examples) == 2
    assert dataset.examples[0].split == dataset.examples[1].split
    assert {row.outcome.model for row in dataset.examples} == {"model-a"}
    assert type(dataset).model_validate_json(dataset.model_dump_json()) == dataset


def test_contextual_policies_fit_training_arms_and_replay_declines_unsupported_estimate():
    decisions = [_decision(index, key=CANDIDATES[index % 2]) for index in range(120)]
    dataset = build_dataset([
        (decision, _outcome(decision, success=decision.selected_key == CANDIDATES[1]))
        for decision in decisions
    ], since=NOW)
    for algorithm in ("linucb", "contextual_thompson"):
        policy = fit_policy(dataset, version=f"fixture-{algorithm}", algorithm=algorithm, minimum_evidence=2, exploration=0)
        selection = recommend(policy, CONTEXT, "single", CANDIDATES, CANDIDATES[0], seed="fixture")
        assert selection.model == CANDIDATES[1]
        assert selection.uncertainty > 0
        cold = CONTEXT.model_copy(update={"category": "unobserved"})
        assert recommend(policy, cold, "single", CANDIDATES, CANDIDATES[0], seed="fixture").model == CANDIDATES[0]
        report = replay(policy, dataset)
        assert report.supported < report.evaluated
        assert report.ips is None


def test_guard_evaluates_observed_regressions_without_changing_current_assignment(monkeypatch):
    from mana_agent.model_routing.bandits import BanditPolicy
    from mana_agent.model_routing.rollout import PolicyArtifact, Qualification
    from mana_agent.model_routing.telemetry import fingerprint

    decision = _decision(1)
    policy = BanditPolicy(version="fixture-v1", algorithm="linucb", source="observed",
                          dataset_digest="a" * 64, reward=RewardConfig())
    artifact = PolicyArtifact(policy=policy, qualification=Qualification(
        policy_digest=fingerprint(policy.model_dump(mode="json")), dataset_digest=policy.dataset_digest,
        report_digest="b" * 64, baselines={decision.guard_scope: BaselineMetrics(
            verified_samples=10, success_rate=1, verification_failure_rate=0, provider_failure_rate=0,
            latency_seconds=2, retries=0,
        )},
    ))
    digest = fingerprint(artifact.model_dump(mode="json"))
    rollout = RoutingRollout(RolloutConfig(mode="canary", activation_id="fixture", approved_digest=digest,
                                          guard=GuardConfig(minimum=2, window=4)))
    monkeypatch.setattr(rollout, "load", lambda: (artifact, digest))
    first = _outcome(decision, success=False)
    assert rollout.guard(decision, [first]) is None
    assert rollout.guard(decision, [first, _outcome(_decision(2), success=False)]) == "verified_success_decreased"
    assert decision.selected_key == CANDIDATES[0]
