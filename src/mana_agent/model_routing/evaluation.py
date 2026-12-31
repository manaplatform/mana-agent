"""Offline replay and support-aware off-policy evaluation."""

from __future__ import annotations

from collections import defaultdict
from statistics import fmean

from pydantic import Field

from mana_agent.model_routing.bandits import BanditPolicy, recommend
from mana_agent.model_routing.dataset import RoutingDataset, RoutingExample
from mana_agent.model_routing.reward import score_reward
from mana_agent.model_routing.rollout import BaselineMetrics
from mana_agent.model_routing.telemetry import BASELINE, EvidenceModel, fingerprint


class ReplayReport(EvidenceModel):
    dataset_digest: str
    policy_digest: str
    evaluated: int = 0
    agreements: int = 0
    supported: int = 0
    matched_actions: int = 0
    missing_rewards: int = 0
    assignment_groups: int = 0
    effective_sample_size: float | None = Field(default=None, ge=0)
    ips: float | None = None
    self_normalized_ips: float | None = None


def _support(row: RoutingExample, target: str) -> float | None:
    decision = row.decision
    if decision.propensity is None or target not in decision.eligible:
        return None
    if target == decision.selected_key:
        return decision.propensity
    if decision.propensity_design != "stable_bucket" or decision.propensity >= 1:
        return None
    if (
        {target, decision.selected_key}
        == {decision.baseline_model, decision.rollout.recommendation}
    ):
        return 1 - decision.propensity
    return None


def replay(policy: BanditPolicy, dataset: RoutingDataset) -> ReplayReport:
    if policy.dataset_digest != dataset.content_digest or policy.source != dataset.source:
        raise ValueError("policy and replay dataset provenance do not match")
    evaluated = agreements = supported = matched = missing = 0
    weighted_reward = weight_sum = squared_weight_sum = 0.0
    groups = set()
    for row in dataset.examples:
        decision = row.decision
        if row.split != "held_out" or decision.baseline_model not in decision.eligible:
            continue
        seed = decision.session_id or decision.task_id or decision.request_id
        selection = recommend(policy, decision.context, decision.execution_mode, decision.eligible,
                              decision.baseline_model, seed=seed)
        evaluated += 1
        agreements += int(selection.model == decision.baseline_model)
        propensity = _support(row, selection.model)
        if propensity is None:
            continue
        supported += 1
        groups.add(decision.assignment_group or decision.group_id or seed)
        reward = score_reward(row.outcome, policy.reward).value
        if reward is None:
            missing += 1
            continue
        if selection.model == decision.selected_key:
            matched += 1
            weight = 1 / propensity
            weight_sum += weight
            squared_weight_sum += weight * weight
            weighted_reward += weight * reward

    # No estimate of full policy value when support or rewards are missing.
    complete = evaluated > 0 and supported == evaluated and missing == 0 and matched > 0
    return ReplayReport(
        dataset_digest=dataset.content_digest, policy_digest=fingerprint(policy.model_dump(mode="json")),
        evaluated=evaluated, agreements=agreements, supported=supported, matched_actions=matched,
        missing_rewards=missing, assignment_groups=len(groups),
        effective_sample_size=weight_sum * weight_sum / squared_weight_sum if complete else None,
        ips=weighted_reward / evaluated if complete else None,
        self_normalized_ips=weighted_reward / weight_sum if complete else None,
    )


def calibration_baselines(dataset: RoutingDataset, *, minimum: int) -> dict[str, BaselineMetrics]:
    if dataset.source != "observed" or minimum < 2:
        raise ValueError("calibration requires real observed executions and a minimum sample")
    # Keep one attempt per assignment group and scope for conservative
    # calibration. Never derive controls from a learned policy's outcomes.
    grouped = defaultdict(dict)
    for row in dataset.examples:
        decision = row.decision
        if (
            row.split == "calibration" and decision.baseline_policy == BASELINE
            and not decision.rollout.applied and decision.selected_key == decision.baseline_model
        ):
            grouped[decision.guard_scope][decision.group_id or decision.request_id] = row.outcome
    baselines = {}
    for scope, items in grouped.items():
        rows = list(items.values())
        verified = [outcome.correctness for outcome in rows if outcome.correctness is not None]
        verification = [
            outcome.status == "verification_failed" for outcome in rows
            if outcome.status == "verification_failed" or outcome.correctness is True
        ]
        failures = [outcome.provider_failures > 0 for outcome in rows if outcome.provider_failures is not None]
        latency = [outcome.latency_seconds for outcome in rows if outcome.latency_seconds is not None]
        retries = [outcome.retries for outcome in rows if outcome.retries is not None]
        if min(map(len, (verified, verification, failures, latency, retries))) < minimum:
            continue
        latency_mean = fmean(latency)
        if latency_mean <= 0:
            continue
        baselines[scope] = BaselineMetrics(
            verified_samples=len(verified), success_rate=fmean(verified),
            verification_failure_rate=fmean(verification), provider_failure_rate=fmean(failures),
            latency_seconds=latency_mean, retries=fmean(retries),
        )
    return baselines
