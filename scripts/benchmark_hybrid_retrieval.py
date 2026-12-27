#!/usr/bin/env python3
"""Compare scoped repository retrieval against independently labeled source fixtures."""

from __future__ import annotations

import argparse
from dataclasses import asdict, replace
from hashlib import sha256
import io
import json
import math
import os
from pathlib import Path, PurePosixPath
import statistics
import subprocess
import sys
import tarfile
import tempfile
import time
import tracemalloc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mana_agent.evals.environment import capture_environment
from mana_agent._version import get_version
from mana_agent.evals.ids import stable_hash
from mana_agent.evals.kpis import write_kpi_report
from mana_agent.evals.manifest import (
    DatasetIdentity, EvaluationInputs, EvaluationManifest, ManifestOutcome, RuntimeIdentity, artifact_digests,
    source_identity, verify_artifacts,
)
from mana_agent.evals.storage import atomic_write
from mana_agent.observability.events import emit, telemetry_scope
from mana_agent.repository_evidence.observations import source_stamps
from mana_agent.tools.hybrid_retrieval import (
    MAX_FILES, MAX_INPUT_BYTES, MAX_RESULT_BYTES, RETRIEVE, RetrievalSelection, retrieve,
)
from mana_agent.tools.retrieval_ranking import DEFAULT_POLICY
from mana_agent.tools.structural_analysis import StructuralAnalysis

BASELINE = "4ab5e8e0fc765de80beeaf67c6b9678df74088ac"
FIXTURES = ROOT / "evals" / "fixtures" / "p0-e2-v1.json"
ABLATIONS = {
    "bm25": ["bm25"], "structure": ["structure"], "graph": ["graph"],
    "lexical_structure": ["lexical", "structure"], "hybrid": None,
}
CALIBRATION = {
    "reference": {}, "file_units": {"unit": "file"}, "fixed_windows": {"unit": "window"},
    "whole_tokens": {"subtokens": False}, "shorter_length_norm": {"k1": 0.9, "b": 0.4},
    "longer_length_norm": {"k1": 1.6, "b": 0.9}, "smaller_fusion": {"smoothing": 20, "channel_limit": 24},
    "wider_fusion": {"smoothing": 90, "channel_limit": 64}, "deeper_graph": {"depth": 2},
    "weighted_anchors": {"anchor_weight": 1.25},
}
# Executed in a separate Python process with the pinned source first on sys.path.
LEGACY_PROBE = """
import json, os, pathlib, sys, time, tracemalloc
from mana_agent.tools.repository import execute_repository_discovery
from mana_agent.tools import repository_search
original = repository_search._command
examined = []
def command(*args, **kwargs):
    result = original(*args, **kwargs)
    if result and "--json" in args[0]:
        for line in (result.stdout or "").splitlines():
            if line.startswith('{"data"') or line.startswith('{"type"'):
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if row.get("type") == "summary":
                    examined.append(row["data"]["stats"].get("searches"))
    return result
repository_search._command = command
for item in json.load(sys.stdin):
    root, args = pathlib.Path(item["root"]), item["arguments"]
    mode = args.get("mode")
    options = {key: args[key] for key in ("query", "paths", "glob", "globs", "limit") if key in args}
    options["limit"] = 10
    tool = "repo_search"
    if mode == "exact_path":
        tool, options = "list_files", {"paths": [args["query"]], "limit": 10}
    elif mode == "regex":
        options["regex"] = True
    started, cpu = time.perf_counter(), time.process_time()
    examined.clear()
    result = execute_repository_discovery(root, tool, options)
    elapsed, cpu_seconds = time.perf_counter() - started, time.process_time() - cpu
    files = sum(examined) if examined and all(count is not None for count in examined) else None
    started = time.perf_counter()
    execute_repository_discovery(root, tool, options)
    warm = time.perf_counter() - started
    tracemalloc.start()
    execute_repository_discovery(root, tool, options)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    candidates = [{"kind": "occurrence", "source_evidence": {"path": row["file"],
        "start_line": row["line"], "end_line": row["line"]}, "preview": row["text"]}
        for row in result.get("matches", [])]
    if tool == "list_files":
        candidates = [{"kind": "path", "source_evidence": {"path": path, "start_line": 1, "end_line": 1}}
                      for path in result.get("files", [])]
    print(json.dumps({"id": item["id"], "candidates": candidates, "timing": {"cold_ms": elapsed * 1000,
        "warm_ms": warm * 1000, "cpu_ms": cpu_seconds * 1000, "peak_python_bytes": peak,
        "files_examined": files, "context_bytes": len(json.dumps(result, ensure_ascii=False).encode())}}))
"""


def _json(value):
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _write(root, relative, content):
    path = root.joinpath(*PurePosixPath(relative).parts)
    if not path.is_relative_to(root) or ".." in path.relative_to(root).parts:
        raise ValueError("Fixture path leaves the disposable source tree")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")
    return path


def _git(root, *args):
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_AUTHOR_NAME="Retrieval fixture", GIT_AUTHOR_EMAIL="fixture@example.invalid",
               GIT_COMMITTER_NAME="Retrieval fixture", GIT_COMMITTER_EMAIL="fixture@example.invalid",
               GIT_AUTHOR_DATE="2026-12-16T00:00:00Z", GIT_COMMITTER_DATE="2026-12-16T00:00:00Z",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    return subprocess.check_output(["git", "-c", "core.autocrlf=false", "-c", "commit.gpgSign=false",
                                    "-C", str(root), *args], env=env, stderr=subprocess.DEVNULL, text=True).strip()


def setup(root, files, case):
    root.mkdir()
    _git(root, "init", "-q")
    for path, text in files.items():
        _write(root, path, text)
    for number in range(case.get("decoys", 0)):
        _write(root, f"src/packages/p{number // 16:03}/route_{number:04}.py",
               f"def generic_route_{number}(shipment):\n    return shipment.get('legacy')\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "Independent retrieval fixture")
    return _git(root, "rev-parse", "HEAD")


def apply_edits(root, edits):
    for edit in edits:
        path = root / edit["path"]
        if edit.get("delete"):
            path.unlink()
        elif "rename" in edit:
            path.rename(root / edit["rename"])
        else:
            _write(root, edit["path"], edit["text"])


def lexical_baseline(scratch, inputs):
    old = scratch / "pinned-p0-e1"
    old.mkdir()
    archive = subprocess.check_output(["git", "archive", BASELINE, "src/mana_agent"], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(archive)) as packed:
        for member in packed:
            if member.isfile() and member.name.endswith(".py"):
                _write(old, member.name, packed.extractfile(member).read().decode("utf-8"))
    probe = subprocess.run([sys.executable, "-c", LEGACY_PROBE], cwd=old,
                           env={**os.environ, "PYTHONPATH": str(old / "src"), "PYTHONDONTWRITEBYTECODE": "1"},
                           input=json.dumps(inputs), capture_output=True, text=True, encoding="utf-8", check=True)
    return {row["id"]: row for line in probe.stdout.splitlines() if (row := json.loads(line))}


def judge(case, rows, *, baseline=False):
    top = rows[:10]
    matches = set()
    grades = []
    excluded = []
    for row in top:
        source = row["source_evidence"]
        line = row.get("anchor_line", source.get("start_line", 1))
        hits = [(index, item["grade"]) for index, item in enumerate(case["relevant"])
                if item["path"] == source["path"] and item["lines"][0] <= line <= item["lines"][1]]
        best = max((score for index, score in hits if index not in matches), default=0)
        matches.update(index for index, _ in hits)
        grades.append(best)
        if source["path"] in case["excluded"]:
            excluded.append(source["path"])
    expected = {tuple(row[key] for key in ("source", "target", "type", "resolution"))
                for row in case["relationships"]}
    actual = {(row["source_evidence"]["path"], rel["target"], rel["type"], row["resolution"])
              for row in top if (rel := row.get("relationship"))}
    unsupported = {edge for edge in expected - actual if not any(edge[:3] == got[:3] for got in actual)}
    wrong = {edge for edge in actual if edge not in expected and any(edge[:3] == item[:3] for item in expected)}
    mode = case["arguments"]["mode"]
    exact = None
    if mode in {"exact_path", "exact_symbol"}:
        expected_path = next((item["path"] for item in case["relevant"] if item["grade"] == 3), None)
        exact = (top[0]["source_evidence"]["path"] == expected_path and top[0]["kind"] in {"declaration", "path"}
                 if top and not baseline else any(row["source_evidence"]["path"] == expected_path for row in top))
    ideal = sorted((row["grade"] for row in case["relevant"]), reverse=True)[:10]

    def dcg(scores):
        return sum((2 ** score - 1) / math.log2(index + 2) for index, score in enumerate(scores))

    def identity(row):
        source = row["source_evidence"]
        return (source["path"], row.get("anchor_line", source.get("start_line")), row.get("column"),
                source.get("symbol"), row["kind"], tuple(sorted(row.get("relationship", {}).items())))

    locations = {(row["source_evidence"]["path"], row.get("anchor_line", row["source_evidence"].get("start_line")))
                 for row in top}
    return {"recall_at_10": len(matches) / len(ideal) if ideal else None,
            "precision_at_10": sum(bool(grade) for grade in grades) / 10 if ideal else None,
            "mrr": next((1 / (index + 1) for index, grade in enumerate(grades) if grade), 0) if ideal else None,
            "ndcg_at_10": dcg(grades) / dcg(ideal) if ideal else None, "exact": exact,
            "relationships_expected": len(expected), "relationships_correct": len(expected & actual),
            "relationships_missing": len(unsupported), "relationships_incorrect": len(wrong),
            "duplicate_rows": len(top) - len({identity(row) for row in top}),
            "shared_line_rows": len(top) - len(locations), "returned_rows": len(top),
            "excluded": sorted(set(excluded)), "accepted": bool(matches or not ideal and not top) and not excluded
            and (exact is None or exact) and expected <= actual and not wrong}


def channels_for(arguments, variant):
    channels = ABLATIONS[variant]
    if variant == "hybrid":
        return {**arguments, "channels": ["lexical", "bm25", "structure", "graph"]} if "graph" in arguments.get(
            "channels", []) else arguments
    if arguments["mode"] in {"regex", "exact_path"}:
        return arguments if channels == ["lexical", "structure"] else None
    filtered = [channel for channel in channels if (channel != "graph" or (
        arguments.get("seed_path") or arguments.get("seed_symbol"))) and (
        channel != "bm25" or arguments["mode"] != "exact_symbol")]
    return {**arguments, "channels": filtered} if filtered else None


def candidate(root, case, arguments, policy, *, performance=True, warm_before_edits=False):
    cache = StructuralAnalysis(root, cache_files=128)
    selection = RetrievalSelection.model_validate(arguments)
    if warm_before_edits:
        retrieve(cache, selection)
        started = time.perf_counter()
        apply_edits(root, case["edits"])
        change_ms = (time.perf_counter() - started) * 1000
    else:
        change_ms = None
    started, cpu = time.perf_counter(), time.process_time()
    result = retrieve(cache, selection)
    cold, cpu_ms = (time.perf_counter() - started) * 1000, (time.process_time() - cpu) * 1000
    elapsed_update = cold if warm_before_edits else None
    timings = {}
    if performance:
        started = time.perf_counter()
        warm = retrieve(cache, selection)
        timings["warm_ms"] = (time.perf_counter() - started) * 1000
        timings["warm_cache_hits"] = warm["retrieval_metrics"]["cache_hits"]
        if not warm_before_edits:
            tracemalloc.start()
            try:
                retrieve(cache, selection)
                timings["peak_python_bytes"] = tracemalloc.get_traced_memory()[1]
            finally:
                tracemalloc.stop()
    rows = result["candidates"]
    values = judge(case, rows)
    stale = sum(row["freshness"] != "current" or any(
        not (root / stamp["path"]).is_file() or sha256((root / stamp["path"]).read_bytes()).hexdigest() != stamp["sha256"]
        for stamp in source_stamps(row)) for row in rows)
    coverage = result["coverage"]
    limits = set(case.get("limitations", ())) <= set(coverage["limitations"])
    timing = {**timings, "cold_ms": cold if elapsed_update is None else None, "cpu_ms": cpu_ms, "incremental_ms": elapsed_update,
              "mutation_fixture_ms": change_ms, "context_bytes": len(json.dumps(result, ensure_ascii=False).encode()),
              "files_examined": coverage["files_examined"], "index_disk_bytes": 0, **result["retrieval_metrics"]}
    resource_ok = coverage["files_examined"] <= MAX_FILES and timing["input_bytes"] <= MAX_INPUT_BYTES and (
        len(json.dumps(rows, ensure_ascii=False).encode()) <= MAX_RESULT_BYTES)
    values.update(stale=stale, provenance_ok=not stale, limits_ok=limits and resource_ok,
                  accepted=values["accepted"] and not stale and not values["duplicate_rows"] and limits and resource_ok)
    emit("repository.retrieval", operation_id="retrieve", tool_name=RETRIEVE,
         status=result["retrieval_status"], duration_ms=cold, retrieval={**result["retrieval_metrics"],
              "scope_kind": "literal", "coverage_complete": coverage["complete"],
              "files_examined": coverage["files_examined"], "candidates": len(rows)})
    return {"id": case["id"], "ranked": rows, "metrics": values, "timing": timing,
            "coverage": coverage, "channel_summary": result["channels"]}


def summarize(rows):
    metrics = [row["metrics"] for row in rows]
    timing = [row["timing"] for row in rows]
    result = {"trials": len(rows), "accepted": sum(item["accepted"] for item in metrics)}
    for key in ("recall_at_10", "precision_at_10", "mrr", "ndcg_at_10", "exact"):
        values = [item[key] for item in metrics if item[key] is not None]
        result[key] = {"value": statistics.mean(values) if values else None, "samples": len(values)}
    for key in ("relationships_expected", "relationships_correct", "relationships_missing", "relationships_incorrect",
                "duplicate_rows", "shared_line_rows", "returned_rows", "stale"):
        result[key] = sum(item.get(key, 0) for item in metrics)
    result["duplicate_rate"] = result["duplicate_rows"] / max(1, result["returned_rows"])
    result["relationship_accuracy"] = result["relationships_correct"] / max(1, result["relationships_expected"])
    result["timing"] = {}
    for key in sorted(set().union(*(item.keys() for item in timing))):
        values = sorted(item[key] for item in timing if item.get(key) is not None)
        result["timing"][key] = {"samples": len(values), "median": statistics.median(values) if values else None,
                                 "p95": values[math.ceil(len(values) * .95) - 1] if values else None}
    return result


def seal(output, case, variant, result, *, dataset, environment, build, dirty, commit, files, policy, events):
    directory = output / variant / case["id"]
    directory.mkdir(parents=True)
    identity = stable_hash([dataset.fingerprint, case["id"], build, variant, asdict(policy)])
    for name, body in {"fixture.json": _json(case), "outcome.json": _json(result),
                       "telemetry.jsonl": "".join(event.model_dump_json() + "\n" for event in events),
                       "policy.json": _json(asdict(policy))}.items():
        atomic_write(directory / name, body)
    manifest = EvaluationManifest(
        kind="eval-lab", run_id=identity, experiment_id=dataset.fingerprint, task_id=case["id"],
        variant_id=variant, trial=1, validity="valid" if build and dirty is False and not case.get("edits") else "unverified",
        inputs=EvaluationInputs(dataset=dataset, engine="scripted", mode="hybrid-retrieval",
            runtime=RuntimeIdentity(mana_version=get_version(), mana_commit=build, mana_dirty=dirty, repository_commit=commit,
                workspace_dirty=bool(case.get("edits")), workspace_fingerprint=stable_hash([files, case.get("decoys", 0), case.get("edits", [])]),
                os=environment.operating_system, architecture=environment.architecture,
                python=environment.python_version, git=environment.git_version, packages=tuple(environment.packages),
                lockfiles=environment.lockfile_hashes),
            models={}, prompt_fingerprints={}, tool_policy_fingerprint=stable_hash(["repository-read-only", variant]),
            budgets={"scope_files": MAX_FILES, "input_bytes": MAX_INPUT_BYTES},
            configuration_fingerprint=stable_hash(asdict(policy)), acceptance_fingerprint=stable_hash(case),
            grading_harness=sha256(Path(__file__).read_bytes()).hexdigest(),
            isolation_policy="disposable-git-fixture-no-provider", measurement_profile="scripted"),
        outcome=ManifestOutcome(status="accepted" if result["metrics"]["accepted"] else "failed",
            task_success=result["metrics"]["accepted"], verified_success=result["metrics"]["accepted"]),
        artifacts=artifact_digests(directory, ["fixture.json", "outcome.json", "policy.json", "telemetry.jsonl"]))
    atomic_write(directory / "manifest.json", manifest.model_dump_json(indent=2) + "\n")
    verify_artifacts(manifest, directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("calibration", "held-out"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--require-clean", action="store_true")
    args = parser.parse_args()
    build, dirty = source_identity()
    if args.require_clean and (dirty is not False or not build):
        parser.error("Qualified evaluation requires a clean committed source revision")
    data = json.loads(FIXTURES.read_text(encoding="utf-8"))
    cases = [case for case in data["cases"] if case["split"] == args.split]
    if not cases or len({case["id"] for case in data["cases"]}) != len(data["cases"]):
        parser.error("Fixtures must have unique identities and a nonempty split")
    records = {case["id"]: data["repositories"][case["repository"]] for case in cases}
    dataset = DatasetIdentity(name="p0-e2-retrieval", version=str(data["version"]), split=args.split,
                              fingerprint=stable_hash([cases, records]), task_ids=tuple(records))
    environment = capture_environment(ROOT, workspace_backend="local-worktree")
    args.output.mkdir(parents=True, exist_ok=False)
    variants = {"baseline": []} | {name: [] for name in ABLATIONS}
    trials = {name: [] for name in CALIBRATION} if args.split == "calibration" else {}
    with tempfile.TemporaryDirectory(prefix="mana-hybrid-eval-") as temporary:
        scratch = Path(temporary).resolve()
        inputs, commits = [], {}
        for case in cases:
            work = scratch / case["id"]
            commits[case["id"]] = setup(work, records[case["id"]], case)
            apply_edits(work, case.get("edits", ()))
            inputs.append({"id": case["id"], "root": str(work), "arguments": case["arguments"]})
        baseline = lexical_baseline(scratch, inputs)
        for case in cases:
            key = case["id"]
            current = baseline[key]
            current["metrics"] = judge(case, current["candidates"], baseline=True)
            variants["baseline"].append(current)
            for variant in ABLATIONS:
                selected = channels_for(case["arguments"], variant)
                if selected is None:
                    continue
                events = []
                work = scratch / key
                edited = variant == "hybrid" and case.get("edits")
                if edited:
                    _git(work, "reset", "--hard", commits[key])
                    _git(work, "clean", "-fd")
                with telemetry_scope(events.append, trace_id=stable_hash([dataset.fingerprint, key, variant]),
                                     task_id=key, engine="scripted"):
                    emit("task.started")
                    measured = candidate(work, case, selected, DEFAULT_POLICY,
                                         performance=variant == "hybrid", warm_before_edits=bool(edited))
                    emit("task.completed", status="success" if measured["metrics"]["accepted"] else "failed")
                variants[variant].append(measured)
                if variant == "hybrid":
                    seal(args.output, case, variant, measured, dataset=dataset, environment=environment,
                         build=build, dirty=dirty, commit=commits[key], files=records[key], policy=DEFAULT_POLICY, events=events)
            seal(args.output, case, "baseline", current, dataset=dataset, environment=environment,
                 build=BASELINE, dirty=False, commit=commits[key], files=records[key], policy=DEFAULT_POLICY, events=[])
            for name, changes in CALIBRATION.items() if trials else ():
                selected = channels_for(case["arguments"], "hybrid")
                measured = candidate(scratch / key, case, selected, replace(DEFAULT_POLICY, **changes),
                                     performance=False)
                trials[name].append(measured)
    summary = {name: summarize(rows) for name, rows in variants.items()}
    calibration = {name: summarize(rows) for name, rows in trials.items()}
    failed = [{"id": item["id"], "metrics": item["metrics"], "coverage": item["coverage"]}
              for item in variants["hybrid"] if not item["metrics"]["accepted"]]
    before, after = summary["baseline"], summary["hybrid"]
    gate = not failed and after["exact"]["value"] >= before["exact"]["value"] and (
        after["relationships_incorrect"] <= before["relationships_incorrect"])
    report = {"build": build, "dirty": dirty, "baseline_build": BASELINE, "dataset": dataset.model_dump(),
              "split": args.split, "policy": asdict(DEFAULT_POLICY), "variants": summary, "calibration": calibration,
              "contract_gate": gate, "failed": failed}
    write_kpi_report(args.output, "hybrid-retrieval", report)
    print(json.dumps({"split": args.split, "contract_gate": gate, "accepted": after["accepted"],
                      "trials": after["trials"], "baseline": before["recall_at_10"],
                      "hybrid": after["recall_at_10"], "failed": failed}, indent=2))
    return 0 if gate else 1


if __name__ == "__main__":
    raise SystemExit(main())
