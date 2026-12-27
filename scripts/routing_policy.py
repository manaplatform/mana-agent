#!/usr/bin/env python3
"""Export, fit and replay local routing policies without provider access."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from mana_agent.model_routing.bandits import fit_policy
from mana_agent.model_routing.dataset import RoutingDataset, build_dataset
from mana_agent.model_routing.evaluation import calibration_baselines, replay
from mana_agent.model_routing.journal import RoutingJournal
from mana_agent.model_routing.reward import RewardConfig
from mana_agent.model_routing.rollout import PolicyArtifact
from mana_agent.model_routing.telemetry import fingerprint


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export")
    export.add_argument("journal", type=Path)
    export.add_argument("output", type=Path)
    export.add_argument("--since", required=True, help="Timezone-qualified ISO timestamp")
    fit = commands.add_parser("fit")
    fit.add_argument("dataset", type=Path)
    fit.add_argument("output", type=Path)
    fit.add_argument("--algorithm", choices=("deterministic", "linucb", "contextual_thompson"), required=True)
    fit.add_argument("--version", required=True)
    fit.add_argument("--minimum-evidence", type=int, default=10)
    fit.add_argument("--exploration", type=float, default=0.15)
    fit.add_argument("--reward", type=Path)
    evaluate = commands.add_parser("replay")
    evaluate.add_argument("dataset", type=Path)
    evaluate.add_argument("artifact", type=Path)
    evaluate.add_argument("--minimum-calibration", type=int, default=20)
    args = parser.parse_args()

    if args.command == "export":
        since = datetime.fromisoformat(args.since)
        if since.utcoffset() is None:
            parser.error("--since must include a timezone")
        if not args.journal.is_file():
            parser.error("routing journal does not exist")
        since = since.astimezone(timezone.utc)
        journal = RoutingJournal(args.journal)
        content = build_dataset(journal.observations_since(since.isoformat()), since=since).model_dump_json(indent=2)
    else:
        dataset = RoutingDataset.model_validate_json(args.dataset.read_bytes())
        if args.command == "replay":
            artifact = PolicyArtifact.model_validate_json(args.artifact.read_bytes())
            report = replay(artifact.policy, dataset)
            output = report.model_dump(mode="json")
            if dataset.source == "observed":
                output["calibration_baselines"] = {
                    scope: metrics.model_dump(mode="json") for scope, metrics in
                    calibration_baselines(dataset, minimum=args.minimum_calibration).items()
                }
            output["report_digest"] = fingerprint(output)
            print(json.dumps(output, indent=2))
            return
        reward = RewardConfig.model_validate_json(args.reward.read_bytes()) if args.reward else RewardConfig()
        policy = fit_policy(dataset, version=args.version, algorithm=args.algorithm, reward=reward,
                            minimum_evidence=args.minimum_evidence, exploration=args.exploration)
        content = PolicyArtifact(policy=policy).model_dump_json(indent=2)
    with args.output.open("x", encoding="utf-8") as handle:
        handle.write(content + "\n")


if __name__ == "__main__":
    main()
