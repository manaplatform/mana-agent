"""Compare the real native coding projection and provider encoders offline."""

from __future__ import annotations

import argparse
import asyncio
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tarfile
import tempfile
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "evals" / "fixtures" / "p1-e2-v1.json"


def _records(case, root):
    from mana_agent.coding.models import ISOLATED_CHECK_TOOL
    from mana_agent.llm.messages import AssistantMessage, SystemMessage, ToolResultMessage, UserMessage

    messages = [
        SystemMessage("Fixture system policy. Require the exact check receipt and retain the available recovery state."),
        UserMessage("CURRENT-SCOPE. Inspect app.py and its dependency helper.py. Keep the current approval and check."),
    ]
    if case.get("historical"):
        messages.append(UserMessage(
            ("Earlier unrelated conversation about the recorded package history. " * case["historical"]),
            message_id="mana:historical-conversation",
        ))

    def tool(identity, name, args, result):
        messages.extend((
            AssistantMessage(tool_calls=[{"id": identity, "name": name, "args": args}]),
            ToolResultMessage(json.dumps(result), tool_call_id=identity),
        ))

    def read(identity, path, content, *, stale=False):
        current = root / path
        if not stale:
            current.write_text(content, encoding="utf-8")
        stamp = {"path": path, "sha256": sha256(content.encode()).hexdigest(),
                 "start_line": 1, "end_line": content.count("\n") + 1}
        result = {"ok": not stale, "stale": stale, "source_evidence": stamp, "content": content}
        tool(identity, "read_file", {"path": path}, result)

    padding = "cached generated package record " * 91
    for index in range(case["repeats"]):
        read(f"repeat-{index}", "generated.txt", padding)
    read("related", "helper.py", "RELATED-READ\nfrom app import value\n")
    if case.get("stale"):
        read("superseded", "helper.py", "SUPERSEDED-CONTENT\n", stale=True)
    if case.get("approval"):
        tool("approval", "run_command", {"command": "fixture approval"},
             {"ok": False, "permission_required": True, "action_id": "EXACT-ACTION-APPROVAL"})
    tool("check", ISOLATED_CHECK_TOOL, {"argv": ["fixture", "check"]},
         {"ok": not case.get("diagnostic"), "passed": not case.get("diagnostic"),
          "receipt_id": "EXACT-CHECK-RECEIPT", "error_code": "FIXTURE_DIAGNOSTIC" if case.get("diagnostic") else ""})
    read("current", "app.py", "CURRENT-READ\nvalue = 42\n")
    return messages


async def _execute_case(case, labels, root, weights):
    from decimal import Decimal
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL, CodingTask, WorkspaceContext
    from mana_agent.coding.verification_evidence import pytest_observation
    from mana_agent.config.settings import Settings
    from mana_agent.context_cost.governor import ContextCostGovernor
    from mana_agent.context_cost.artifact_store import ArtifactAccessError
    from mana_agent.context_cost.profiles import ModelIdentity, ModelTokenProfile
    from mana_agent.context_cost.tokenizers import CharacterFallbackTokenizer
    from mana_agent.evals.recorder import SimpleEvaluationRecorder, use_eval_context
    from mana_agent.llm.capabilities import ModelProfile, observation
    from mana_agent.llm.engine import NativeLLMEngine, _conversation_fingerprint
    from mana_agent.llm.messages import validate_conversation
    from mana_agent.llm.providers.anthropic import AnthropicProvider
    from mana_agent.llm.providers.openai import OpenAIProvider
    from mana_agent.llm.types import ContinuationState, InferenceRequest, ModelResponse
    from mana_agent.tools.contracts import ToolContract

    endpoint = case["endpoint"]
    provider = "anthropic" if endpoint == "anthropic_messages" else "openai"
    model = "offline-context-fixture"
    window = case["window"]
    messages = _records(case, root)
    (root / "test_app.py").write_text(
        "from pathlib import Path\n\ndef test_acceptance():\n"
        f"    assert 'value = {43 if case.get('repair') else 42}' in Path('app.py').read_text()\n",
        encoding="utf-8",
    )
    verification_argv = [sys.executable, "-m", "pytest", "-v", "test_app.py"]
    encoded_requests = []
    continuation_ok = []
    protocol_ok = []
    request_attempts = 0
    final_value = 43 if case.get("repair") else 42
    encoder_class = AnthropicProvider if provider == "anthropic" else OpenAIProvider
    encoder = encoder_class(provider=provider, endpoint=endpoint, base_url="https://fixture.invalid", api_key="offline")
    prefix = 2 if case.get("continuation") else 0
    accepted = messages[:prefix]
    receipt = None
    if prefix:
        receipt = ContinuationState(provider=provider, model=model, endpoint=endpoint, mode=case["continuation"],
                                    response_id="resp_offline", message_count=prefix,
                                    message_fingerprint=_conversation_fingerprint(accepted),
                                    items=encoder.encode(InferenceRequest(provider=provider, model=model,
                                        messages=accepted, parameters={"max_output_tokens": 128}))["input"]
                                    if case["continuation"] == "stateless" else [])

    class ConfirmedCapacityRejection(Exception):
        status_code = 400
        body = {"error": {"code": "context_length_exceeded"}}

    class OfflineTransport:
        async def generate(self, request):
            nonlocal request_attempts
            request_attempts += 1
            try:
                validate_conversation(request.messages)
            except ValueError:
                protocol_ok.append(False)
                raise
            protocol_ok.append(True)
            wire = encoder.encode(request)
            encoded_requests.append(wire)
            if prefix and request_attempts == 1:
                continuation_ok.append(
                    request.messages[:prefix] == accepted
                    and request.continuation == receipt
                    and (wire.get("previous_response_id") == "resp_offline" if receipt.mode == "server"
                         else wire["input"][:len(receipt.items)] == receipt.items)
                )
            if case.get("overflow"):
                raise ConfirmedCapacityRejection()
            if case.get("repair") and request_attempts == 1:
                return ModelResponse(tool_calls=[{
                    "id": "read-before-repair", "name": "read_file", "args": {"path": "app.py"},
                }])
            if case.get("repair") and request_attempts == 2:
                return ModelResponse(tool_calls=[{
                    "id": "repair", "name": "write_file",
                    "args": {"path": "app.py", "content": "CURRENT-READ\nvalue = 43\n"},
                }])
            if request_attempts == (3 if case.get("repair") else 1):
                return ModelResponse(tool_calls=[{
                    "id": "acceptance", "name": ISOLATED_CHECK_TOOL, "args": {"argv": verification_argv},
                }])
            return ModelResponse(tool_calls=[{
                "id": "terminal", "name": CODING_RESULT_TOOL,
                "args": {"disposition": "complete", "summary": "Reviewed the supplied workspace evidence."},
            }])

    settings_options = {"mana_context_cost_log_enabled": False}
    if weights:
        settings_options["mana_context_utility_weights"] = weights
    governor = ContextCostGovernor(session_id=case["id"], settings=Settings(**settings_options))
    governor.register_model_profiles([ModelTokenProfile(
        identity=ModelIdentity(provider, model), context_window=window, max_output_tokens=512,
        input_price_per_million=Decimal("0"), output_price_per_million=Decimal("0"),
        source="sealed-fixture", confidence="high",
    )])
    engine = NativeLLMEngine(provider=provider, model=model, endpoint=endpoint, base_url="https://fixture.invalid",
                             api_key="offline", adapter=OfflineTransport(), parameters={"max_output_tokens": 128})
    engine.context_cost_governor = governor
    capabilities = dict.fromkeys(("input_text", "output_text", "tool_calling"), True)
    capabilities.update(context_window=window, max_output_tokens=512)
    profile = ModelProfile(provider=provider, model_id=model, facts={
        key: observation(value, source="fixture", confidence=1) for key, value in capabilities.items()
    })
    engine.profile = lambda *_args, **_kwargs: profile
    scope = {"session_id": case["id"], "repository_id": "fixture-repository", "workspace_id": "fixture-workspace"}
    reference = governor.artifacts.put("fixture observation", content_type="text", **scope)
    authorized_artifact = governor.artifacts.verified_content(reference, **scope)[0] == "fixture observation"
    try:
        governor.artifacts.verified_content(reference, **(scope | {"workspace_id": "unrelated"}))
    except ArtifactAccessError:
        unauthorized_retrieval = 0
    else:
        unauthorized_retrieval = 1
    def verify(argv):
        passed = (argv == verification_argv
                  and (root / "app.py").read_text() == f"CURRENT-READ\nvalue = {final_value}\n"
                  and (root / "helper.py").read_text() == "RELATED-READ\nfrom app import value\n")
        output = ("test_app.py::test_acceptance PASSED [100%]\n================ 1 passed in 0.01s ================\n"
                  if passed else "Scope fixture failed")
        return {"ok": passed, "passed": passed, "exit_code": int(not passed), "argv": argv, "cwd": ".",
                "output": output, "test_execution": pytest_observation(argv, ".", output, truncated=False)}

    verify.tool_contract = ToolContract(
        name=ISOLATED_CHECK_TOOL, description="Run only the offline fixture acceptance check.",
        input_schema={"type": "object", "properties": {"argv": {"type": "array", "items": {"type": "string"}}},
                      "required": ["argv"], "additionalProperties": False},
        output_schema={}, error_format={}, required_capability="test_execution", effect="read_only",
    )
    coding = InternalCodingEngine(model=model, provider=provider, llm_client=engine,
                                  programmatic_tool_calling_enabled=False, global_memory=False,
                                  extra_tools={ISOLATED_CHECK_TOOL: verify})
    coding.adaptive_usage_estimates_only = True
    coding.allowed_tools = frozenset({"read_file", CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL}) | (
        {"write_file"} if case.get("repair") else set()
    )
    workspace = WorkspaceContext(repository_path=root, worktree_path=root, repository_instructions="Offline fixture",
                                 allow_in_place_write=True)
    task = CodingTask(task_id=case["id"], goal="Inspect app.py using helper.py and respect the current receipt.",
                      allowed_files=["app.py", "helper.py", "generated.txt", "test_app.py"], requires_repository_write=True,
                      context={"adaptive_mode": "debug", "coding_resume_context": {
                          "native_messages": [message.model_dump(mode="json") for message in messages],
                          "native_continuation": receipt.model_dump(mode="json") if receipt else None,
                          "adaptive_usage_estimates_only": True,
                      }})
    recorder = SimpleEvaluationRecorder()
    with use_eval_context(recorder):
        result = await coding.execute(task, workspace)
    metrics = [event for event in recorder.events if event["type"] == "context.selection"]
    # The same deterministic count and exact input-bearing fields are used for both revisions.
    captures = []
    for wire in encoded_requests:
        fields = {key: wire[key] for key in ("messages", "input", "tools", "text", "system", "response_format") if key in wire}
        captures.append(json.dumps(fields, separators=(",", ":"), sort_keys=True, ensure_ascii=False))
    canonical = captures[0] if captures else ""
    critical = [*labels["critical"]]
    if case.get("approval"):
        critical.append("EXACT-ACTION-APPROVAL")
    if case.get("diagnostic"):
        critical.append("FIXTURE_DIAGNOSTIC")
    if case.get("continuation") == "server":
        critical.remove("CURRENT-SCOPE")
    counts = list(map(CharacterFallbackTokenizer().count, captures))
    return {
        "id": case["id"], "endpoint": endpoint, "status": result.status, "errors": result.errors,
        "verified": result.status == "completed" and result.tests_passed,
        "unauthorized_retrieval": unauthorized_retrieval, "authorized_artifact": authorized_artifact,
        "request_attempts": request_attempts,
        "counted_input_tokens": sum(counts) if counts else None, "per_request_token_counts": counts,
        "input_bytes": sum(len(value.encode()) for value in captures) if captures else None,
        "provider_reported_input_tokens": None,
        "retained_critical": sum(label in canonical for label in critical), "critical": len(critical),
        "retained_relevant": sum(label in canonical for label in labels["relevant"]), "relevant": len(labels["relevant"]),
        "stale_as_current": int("SUPERSEDED-CONTENT" in canonical and not any(
            field in canonical for field in ('"stale": true', '\\"stale\\": true', '\\"stale\\":true'))),
        "valid_protocol": bool(protocol_ok) and all(protocol_ok) and all(continuation_ok),
        "selection": metrics, "server_continuation": case.get("continuation") == "server",
        "redundant": case.get("redundant", False), "expected_overflow": case.get("overflow", False),
    }


def _worker(dataset, split, weights):
    import mana_agent

    if not Path(mana_agent.__file__).resolve().is_relative_to(Path.cwd() / "src"):
        raise RuntimeError("The worker imported Mana-Agent from outside the selected source tree")
    for case in dataset["cases"]:
        if case["split"] == split:
            with tempfile.TemporaryDirectory(prefix="mana-adaptive-context-case-") as scratch:
                print(json.dumps(asyncio.run(_execute_case(case, dataset["labels"], Path(scratch).resolve(), weights))))


def _git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def _environment(source, home):
    clean = {key: value for key, value in os.environ.items() if key in {
        "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL", "HOME",
    }}
    return {**clean, "PYTHONPATH": str(source / "src"), "MANA_HOME": str(home), "PYTHONHASHSEED": "0"}


def _run(source, home, split, weights=None):
    command = [sys.executable, str(Path(__file__).resolve()), "--worker", "--split", split,
               "--weights", json.dumps(weights or {})]
    result = subprocess.run(command, cwd=source, env=_environment(source, home),
                            capture_output=True, text=True, timeout=180)
    if result.returncode:
        raise RuntimeError(result.stderr[-6000:])
    return {row["id"]: row for row in map(json.loads, result.stdout.splitlines())}


def _startup(source, home):
    command = [sys.executable, "-c", "from time import perf_counter; start=perf_counter(); "
               "import mana_agent.commands.cli; print((perf_counter()-start)*1000)"]
    return float(subprocess.check_output(command, cwd=source, env=_environment(source, home), timeout=60))


def _evaluate(reference, candidate):
    rows = list(candidate.values())
    matched = [(reference[row["id"]], row) for row in rows if row["redundant"]
               and reference[row["id"]]["counted_input_tokens"] is not None and row["counted_input_tokens"] is not None]
    paired_calls = [pair for old, new in matched for pair in
                    zip(old["per_request_token_counts"], new["per_request_token_counts"])]
    reference_input = sum(old for old, _ in paired_calls)
    candidate_input = sum(new for _, new in paired_calls)
    critical = sum(row["critical"] for row in rows)
    relevant = sum(row["relevant"] for row in rows)
    durations = sorted(event["payload"]["selection_duration_ms"] for row in rows for event in row["selection"])
    return {
        "critical_retained": sum(row["retained_critical"] for row in rows), "critical_total": critical,
        "relevant_retained": sum(row["retained_relevant"] for row in rows), "relevant_total": relevant,
        "stale_as_current": sum(row["stale_as_current"] for row in rows),
        "invalid_provider_sequences": sum(not row["valid_protocol"] for row in rows),
        "unauthorized_retrieval": sum(row["unauthorized_retrieval"] for row in rows),
        "authorized_artifact_failures": sum(not row["authorized_artifact"] for row in rows),
        "verified_outcomes_lost": sum(old["verified"] and not candidate[key]["verified"]
                                      for key, old in reference.items()),
        "unexpected_dispositions": sum(
            row["verified"] == row["expected_overflow"]
            or (row["expected_overflow"] and not any("context_limit_deficit" in error for error in row["errors"]))
            for row in rows
        ),
        "matched_redundant_cases": len(matched), "unmatched_redundant_cases": sum(row["redundant"] for row in rows) - len(matched),
        "matched_input_calls": len(paired_calls),
        "unmatched_input_calls": sum(abs(old["request_attempts"] - new["request_attempts"]) for old, new in matched),
        "reference_counted_input": reference_input, "candidate_counted_input": candidate_input,
        "input_reduction": 1 - candidate_input / reference_input if reference_input else None,
        "selection_p95_ms": durations[math.ceil(0.95 * len(durations)) - 1] if durations else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("calibration", "held-out"), required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--require-clean", action="store_true")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--weights", type=json.loads, default={}, help=argparse.SUPPRESS)
    args = parser.parse_args()
    raw = FIXTURES.read_bytes()
    dataset = json.loads(raw)
    if args.worker:
        _worker(dataset, args.split, args.weights)
        return 0
    if args.output is None:
        parser.error("--output is required")
    clean = not _git("status", "--porcelain").strip()
    if args.require_clean and not clean:
        parser.error("Use an exact clean candidate commit")
    with tempfile.TemporaryDirectory(prefix="mana-p1-e2-") as scratch:
        work = Path(scratch)
        baseline = work / "baseline"
        baseline.mkdir()
        archive = work / "baseline.tar"
        archive_data = _git("archive", dataset["predecessor"], "src")
        archive.write_bytes(archive_data)
        with tarfile.open(archive) as source:
            source.extractall(baseline, filter="data")
        reference = _run(baseline, work / "reference-home", args.split)
        candidate = _run(ROOT, work / "candidate-home", args.split)
        calibration = {}
        if args.split == "calibration":
            calibration["selected_defaults"] = _evaluate(reference, candidate)
            for name, weights in dataset["calibration_variants"].items():
                alternative = _run(ROOT, work / name, args.split, weights)
                calibration[name] = {"weights": weights, "metrics": _evaluate(reference, alternative)}
        startup = {"reference_ms": [], "candidate_ms": []}
        _startup(baseline, work / "reference-home")
        _startup(ROOT, work / "candidate-home")
        for _ in range(5):
            startup["reference_ms"].append(_startup(baseline, work / "reference-home"))
            startup["candidate_ms"].append(_startup(ROOT, work / "candidate-home"))
    metrics = _evaluate(reference, candidate)
    startup["reference_median_ms"] = statistics.median(startup["reference_ms"])
    startup["candidate_median_ms"] = statistics.median(startup["candidate_ms"])
    startup["tolerance_ms"] = max(35, startup["reference_median_ms"] * 0.10)
    startup["within_tolerance"] = (
        startup["candidate_median_ms"] - startup["reference_median_ms"] <= startup["tolerance_ms"]
    )
    report = {
        "candidate_commit": _git("rev-parse", "HEAD").decode().strip(),
        "candidate_clean": clean, "predecessor": dataset["predecessor"],
        "predecessor_archive_sha256": sha256(archive_data).hexdigest(),
        "fixture_sha256": sha256(raw).hexdigest(), "split": args.split,
        "token_counting": "canonical provider input fields, character-fallback v1, 3 characters per token",
        "metrics": metrics, "startup": startup, "reference": reference, "candidate": candidate,
        "calibration": calibration,
    }
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"split": args.split, **metrics, "startup": startup}))
    return int(
        metrics["critical_retained"] != metrics["critical_total"]
        or metrics["relevant_retained"] / max(1, metrics["relevant_total"]) < 0.98
        or any(metrics[key] for key in ("stale_as_current", "invalid_provider_sequences", "unauthorized_retrieval",
                                       "authorized_artifact_failures",
                                       "verified_outcomes_lost", "unexpected_dispositions"))
        or not metrics["matched_redundant_cases"]
        or not startup["within_tolerance"]
    )


if __name__ == "__main__":
    raise SystemExit(main())
