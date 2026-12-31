# P3 intelligent model routing

## Implementation

| Package | Runtime and offline behavior |
| --- | --- |
| E0 | Record admitted and rejected models, typed reason codes, the actual selection, task context and policy revision. Join observations to the precise supervisor attempt and result. Replayed settlement is idempotent. |
| E1 | Export versioned metadata with decision, result and verification references. Group sessions into calibration, training and held-out partitions. Synthetic fixtures have separate provenance. An eligible model without a recorded action and outcome has no training label. |
| E2 | Score qualified outcomes for correctness, verification quality, reliability, recovery, tool calls, latency, tokens and cost. Preserve null measurements. Keep verification tiers distinct and give unsafe or failed verification outcomes no efficiency bonus. |
| E3 | Fit LinUCB or contextual Thompson sampling on observed actions in the training partition. Each arm has a ridge posterior and category-specific minimum evidence. Replay the deterministic incumbent or a frozen policy on held-out contexts. Report overlap, reward coverage, and inverse-propensity estimates when the evidence supports them. |
| E4 | Use disabled, shadow, canary or active. Shadow produces an advisory record beside the ordinary decision without changing its binding. |
| E5 | Assign a stable task or session bucket. Require an approved artifact digest, observed qualification, allowed categories, providers and model IDs, and current gateway eligibility. |
| E6 | Compare applied decisions with calibrated baseline measurements for the same scope and baseline revision. Persist a rollback latch, with immediate handling for observed safety violations and invalid routing. Apply the latch to new decisions. |

The journal is local to the Mana home and contains operational metadata. Keep exports within the same access boundary. Native provider measurements are scoped to the selected provider and model within the attempt. An uninstrumented path or an evicted call record can leave provider metrics unavailable. Supervisor structural checks still describe execution status. Runtime or trusted evidence receipts are required for positive correctness labels. Existing legacy decision files are excluded from P3 datasets because their schema did not enforce the P3 projection.

## Offline procedure

Run these commands from an installed checkout after authorizing offline qualification. Use a timezone-qualified cutoff for the observation window.

```sh
python -m pytest -q tests/test_routing_learning.py tests/test_model_routing.py tests/test_spirit_routing.py tests/gateway/test_routing_authority.py
PYTHONPATH=src python scripts/routing_policy.py export ~/.mana/routing/telemetry.sqlite3 routing-dataset.json --since 2026-12-27T00:00:00Z
PYTHONPATH=src python scripts/routing_policy.py fit routing-dataset.json routing-policy.json --algorithm linucb --version linucb-1
PYTHONPATH=src python scripts/routing_policy.py replay routing-dataset.json routing-policy.json
```

Fit `deterministic` or `contextual_thompson` with a separate output path and policy version to compare the same frozen dataset. `--reward` accepts a versioned reward configuration. Replay reports when a proposed action lacks support under the behavior policy. Deterministic logs support the action taken and do not identify the outcome of an unused alternative. Stable bucket observations share a task or session assignment. The report gives the number of assignment groups and does not claim independent rows or provide a confidence interval.

## Configuration

Disabled mode is the default. Setting `MANA_ROUTING_LEARNING` to a JSON object with `mode` set to `shadow` and `artifact_path` pointing at a frozen policy enables advisory recommendations. Policy loading is lazy. No credentials are needed for export, fit, replay or shadow scoring.

For a separately approved rollout, the settings accept `activation_id`, `approved_digest`, `basis_points`, `assignment_unit`, `categories`, `eligible_providers`, `eligible_models`, and `guard`. The approved digest is the canonical SHA-256 of the complete artifact, including the operator-reviewed qualification. The qualification binds the exact policy, observed dataset, review report, and baseline metrics for each admitted scope. Replay reports calibration metrics and provenance to review. It does not approve an artifact or enable a rollout.

Changing mode or percentage with the same activation ID and artifact digest preserves its rollback latch. A new activation requires an explicit operator decision. History and rollback entries stay available for audit after the latch is set.

## Pending qualification

The P3 implementation phase leaves the tests, offline replay, provider coverage, qualification, and any live rollout pending. A later qualification should establish representative verified observations, known failure and usage coverage, supported counterfactual estimates, matching control cohorts, and rollback evidence. Where correctness evidence is sparse, keep the candidate in shadow and report the gap. The P3 implementation used Core version `0.19.0`.
