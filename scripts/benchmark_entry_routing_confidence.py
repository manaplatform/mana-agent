"""Compare entry routing contracts and score authorized confidence captures offline."""

from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = "58330fefb1597a50f2869966f13252544b71b059"
FIXTURES = ROOT / "evals/fixtures/p2-e0-v1.json"


def _worker() -> None:
    import mana_agent
    from types import SimpleNamespace
    from mana_agent.gateway.entry_routing import (
        EntryRouteContext, EntryRouteRegistry, EntryRouter, EntryRoutingError, RouteAvailability, RouteRegistration,
    )

    if not Path(mana_agent.__file__).resolve().is_relative_to(Path.cwd() / "src"):
        raise RuntimeError("Replay loaded Mana-Agent from outside the selected source tree")
    registry = EntryRouteRegistry()
    for route in ("coding", "conversation", "multi_task", "repository", "search"):
        registry.register(RouteRegistration(route, route, lambda: RouteAvailability(True)))
    for row in json.load(sys.stdin):
        case_id = row["id"]
        calls = []

        def reply(messages):
            calls.append(len(messages))
            return row["reply"]

        try:
            decision = EntryRouter(llm=SimpleNamespace(invoke=reply), registry=registry).route(
                user_prompt=row["prompt"],
                context=EntryRouteContext(session_id="p2-e0-offline", conversation_id="p2-e0-offline",
                                          turn_id=case_id, user_message_id=case_id),
            )
        except EntryRoutingError as error:
            result = {"rejected": True, "code": error.code}
        else:
            result = {"outcome": {
                "route": decision.route, "required_sources": list(decision.required_sources),
                "response_kind": decision.response_kind,
                "workflow_mode": decision.coding_workflow.mode if decision.coding_workflow else None,
                "requested_effect": decision.coding_workflow.requested_effect if decision.coding_workflow else None,
            }, "raw_confidence": decision.confidence}
        print(json.dumps({"id": case_id, "requests": len(calls), **result}))


def _git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=ROOT)


def _rows(dataset) -> list[dict]:
    rows = []
    for case in dataset.cases:
        expected = case.acceptable[0]
        reply = {"route": expected.route, "required_sources": list(expected.required_sources),
                 "response_kind": expected.response_kind, "confidence": 0.12,
                 "reason": "Fixed reply for offline contract replay"}
        if expected.response_kind == "clarification":
            reply["clarification_question"] = "Which item does your request refer to?"
        if expected.workflow_mode:
            reply.update(runtime_capability_change=False, source_message_ids=[case.case_id], coding_workflow={
                "mode": expected.workflow_mode, "objective": "Carry out the requested repository task",
                "reason": "The fixture requests this workflow", "investigation_scope": "Requested scope",
                "expected_result": "Verified outcome", "risk_and_uncertainty": "Inspect before acting",
                "verification_requirements": ["Inspect the reported symptom or affected behavior"],
                "requested_effect": expected.requested_effect,
            })
        rows.append({"id": case.case_id, "prompt": case.prompt, "reply": reply})
    rows.append({"id": "invalid-confidence", "prompt": "Give a short explanation of an HTTP status code.",
                 "reply": {"route": "conversation", "required_sources": ["none"], "confidence": 1.1,
                           "reason": "Intentionally invalid score"}})
    return rows


def _replay(source: Path, home: Path, input_rows: list[dict]) -> dict:
    home.mkdir()
    env = {key: value for key, value in os.environ.items() if key in {
        "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL",
    }}
    env.update(PYTHONPATH=str(source / "src"), MANA_HOME=str(home), HOME=str(home), USERPROFILE=str(home),
               PYTHONHASHSEED="0")
    result = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--worker"], input=json.dumps(input_rows),
        cwd=source, env=env, capture_output=True, text=True, timeout=120,
    )
    if result.returncode:
        raise RuntimeError(result.stderr[-5000:])
    replayed = {row["id"]: row for row in map(json.loads, result.stdout.splitlines())}
    if replayed.keys() != {row["id"] for row in input_rows}:
        raise RuntimeError("Entry-routing replay produced incomplete results")
    return replayed


def _write(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--require-clean", action="store_true")
    parser.add_argument("--dataset", type=Path, default=FIXTURES)
    parser.add_argument("--captures", type=Path)
    parser.add_argument("--scope", type=Path)
    args = parser.parse_args()
    if args.worker:
        _worker()
        return 0
    if args.output is None or bool(args.captures) != bool(args.scope):
        parser.error("--output is required and --captures and --scope must be supplied together")

    from mana_agent.evals.entry_routing_confidence import (
        CaptureBundle, ClassificationDataset, EvaluationScope, Outcome, evaluate_captures,
    )
    from mana_agent.gateway.entry_routing import entry_routing_contract

    clean = not _git("status", "--porcelain").strip()
    if args.require_clean and not clean:
        parser.error("Use an exact clean candidate commit")
    default_bytes = FIXTURES.read_bytes()
    dataset = ClassificationDataset.model_validate_json(default_bytes)
    inputs = _rows(dataset)
    snapshot = _git("archive", REFERENCE, "src")
    with tempfile.TemporaryDirectory(prefix="mana-p2-e0-") as directory:
        work = Path(directory)
        reference = work / "reference"
        with tarfile.open(fileobj=BytesIO(snapshot)) as archive:
            archive.extractall(reference, filter="data")
        before = _replay(reference, work / "reference-home", inputs)
        after = _replay(ROOT, work / "candidate-home", inputs)
    failures = [row["id"] for row in inputs if before[row["id"]] != after[row["id"]]]
    for case in dataset.cases:
        row = after[case.case_id]
        if row.get("outcome") is None or row["requests"] != 1 or Outcome.model_validate(row["outcome"]) != case.acceptable[0]:
            failures.append(case.case_id)
    if after["invalid-confidence"].get("rejected") is not True:
        failures.append("invalid-confidence")
    report = {
        "predecessor": REFERENCE, "predecessor_archive_sha256": sha256(snapshot).hexdigest(),
        "candidate": _git("rev-parse", "HEAD").decode().strip(), "candidate_clean": clean,
        "contract_fixture_sha256": sha256(default_bytes).hexdigest(), "routing_contract": entry_routing_contract(),
        "contract": {"source": "scripted_fixture", "cases": len(inputs), "failures": sorted(set(failures)),
                     "calibration_cases": sum(case.split == "calibration" for case in dataset.cases),
                     "held_out_cases": sum(case.split == "held-out" for case in dataset.cases)},
        "empirical": {"status": "blocked_missing_authorized_captures"},
    }
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    artifact = None
    if args.captures and args.scope:
        data, captured, declared = (path.read_bytes() for path in (args.dataset, args.captures, args.scope))
        dataset_digest = sha256(data).hexdigest()
        digests = {"dataset_sha256": dataset_digest, "captures_sha256": sha256(captured).hexdigest(),
                   "scope_sha256": sha256(declared).hexdigest()}
        scope = EvaluationScope.model_validate_json(declared)
        if any(binding.routing_contract != report["routing_contract"] for binding in scope.required_bindings):
            parser.error("The approved scope belongs to a different entry-routing contract")
        evidence, artifact = evaluate_captures(
            ClassificationDataset.model_validate_json(data), CaptureBundle.model_validate_json(captured), scope,
            dataset_digest=dataset_digest,
            evaluation_digest=sha256(json.dumps({**digests, "candidate": report["candidate"]}, sort_keys=True).encode()).hexdigest(),
        )
        report["empirical"] = {**digests, **evidence,
                               "status": "candidate_available" if artifact and clean and not failures else "not_qualified"}
    _write(output / "report.json", report)
    if report["empirical"]["status"] == "candidate_available":
        # Do not replace an active profile or silently overwrite an older candidate.
        with (output / "calibration-candidate.json").open("x", encoding="utf-8") as handle:
            handle.write(artifact.model_dump_json(indent=2) + "\n")
    print(json.dumps({"contract": report["contract"], "empirical_status": report["empirical"]["status"]}))
    return int(bool(failures) or (args.captures is not None and report["empirical"]["status"] != "candidate_available"))


if __name__ == "__main__":
    raise SystemExit(main())
