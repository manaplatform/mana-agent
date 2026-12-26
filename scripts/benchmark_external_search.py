"""Replay frozen external search results through the P1-E2 and current routers."""

from __future__ import annotations

import argparse
from datetime import datetime
from functools import partial
from hashlib import sha256
from inspect import signature
from io import BytesIO
import json
from math import log2
import os
from pathlib import Path
from statistics import mean, median
import subprocess
import sys
import tarfile
import tempfile
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = "58330fefb1597a50f2869966f13252544b71b059"
DATASET = ROOT / "evals/fixtures/p2-e1-external-search-v1.json"


def worker() -> None:
    import mana_agent
    from mana_agent.search import router as routing
    from mana_agent.search.config import SearchConfig
    from mana_agent.search.models import SearchDecision, SearchQuery, SearchResult
    from mana_agent.search.providers import SearchProviders

    if not Path(mana_agent.__file__).resolve().is_relative_to(Path.cwd() / "src"):
        raise RuntimeError("Search replay loaded the wrong source tree")
    payload = json.load(sys.stdin)
    if "as_of" in signature(routing.rank_results).parameters:
        routing.rank_results = partial(routing.rank_results, as_of=datetime.fromisoformat(payload["as_of"]))

    class FixtureProvider:
        def __init__(self, results):
            self.results, self.requests = results, 0

        def search_sync(self, query, *, max_results):
            self.requests += 1
            return [SearchResult(source_type="web", **row) for row in self.results[:max_results]]

    recorded = {}
    for case in payload["cases"]:
        provider = FixtureProvider(case["results"])
        router = routing.SearchRouter(
            root=os.environ["MANA_HOME"], config=SearchConfig(enable_github=False),
            providers=SearchProviders(web=provider, github=None),
        )
        queries = [SearchQuery(case["query"], "web") for _ in range(case.get("query_copies", 1))]
        decision = SearchDecision(True, ["web"], "Frozen search selection", 0.9, queries, mode="web")
        elapsed = []
        for _ in range(20):
            started = perf_counter()
            result = router.run(user_query=case["query"], decision_override=decision, use_memory=False)
            elapsed.append(1000 * (perf_counter() - started))
        recorded[case["id"]] = {
            "urls": [row.url for row in result.results],
            "requests": provider.requests / len(elapsed),
            "latency_ms_median": median(elapsed),
        }
    print(json.dumps(recorded))


def replay(source: Path, home: Path, payload: dict) -> dict:
    home.mkdir()
    env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG") if key in os.environ}
    env.update(PYTHONPATH=str(source / "src"), MANA_HOME=str(home), HOME=str(home),
               USERPROFILE=str(home), PYTHONHASHSEED="0")
    process = subprocess.run([sys.executable, __file__, "--worker"], cwd=source, env=env,
                             input=json.dumps(payload), capture_output=True, text=True, timeout=120)
    if process.returncode:
        raise RuntimeError(process.stderr[-4000:])
    return json.loads(process.stdout)


def metrics(case: dict, result: dict) -> dict:
    judgments = dict(zip((row["url"] for row in case["results"]), case["judgments"], strict=True))
    best: dict[str, int] = {}
    for group, grade, _ in judgments.values():
        best[group] = max(best.get(group, 0), grade)
    seen = set()
    grades = []
    duplicates = outdated = 0
    for url in result["urls"][:5]:
        group, grade, old = judgments[url]
        duplicates += group in seen
        outdated += old
        grades.append(0 if group in seen else grade)
        seen.add(group)
    ideal = sorted(best.values(), reverse=True)[:5]

    def dcg(values: list[int]) -> float:
        return sum((2 ** grade - 1) / log2(rank + 2) for rank, grade in enumerate(values))

    return {
        "ndcg_at_5": dcg(grades) / dcg(ideal),
        "reciprocal_rank": next((1 / rank for rank, grade in enumerate(grades, 1) if grade > 0), 0.0),
        "recall_at_5": sum(grade > 0 for grade in grades) / sum(grade > 0 for grade in best.values()),
        "duplicate_results": duplicates, "outdated_results": outdated, "returned_results": len(grades),
        **result,
    }


def summarize(rows: list[dict]) -> dict:
    returned = sum(row["returned_results"] for row in rows)
    return {
        "cases": len(rows), "returned_results": returned,
        "ndcg_at_5": mean(row["ndcg_at_5"] for row in rows),
        "mrr": mean(row["reciprocal_rank"] for row in rows),
        "recall_at_5": mean(row["recall_at_5"] for row in rows),
        "duplicate_rate": sum(row["duplicate_results"] for row in rows) / max(1, returned),
        "outdated_rate": sum(row["outdated_results"] for row in rows) / max(1, returned),
        "requests": sum(row["requests"] for row in rows),
        "latency_ms_median": median(row["latency_ms_median"] for row in rows),
    }


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=ROOT)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--split", choices=["calibration", "held-out"])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--require-clean", action="store_true")
    args = parser.parse_args()
    if args.worker:
        worker()
        return 0
    if args.split is None or args.output is None:
        parser.error("--split and --output are required")
    clean = not git("status", "--porcelain").strip()
    if args.require_clean and not clean:
        parser.error("Use an exact clean candidate commit")

    data = DATASET.read_bytes()
    dataset = json.loads(data)
    cases = [row for row in dataset["cases"] if row["split"] == args.split]
    visible = {"as_of": dataset["as_of"], "cases": [
        {key: val for key, val in row.items() if key != "judgments"} for row in cases
    ]}
    archive = git("archive", REFERENCE, "src")
    with tempfile.TemporaryDirectory(prefix="mana-p2-e1-") as directory:
        work = Path(directory)
        reference = work / "reference"
        with tarfile.open(fileobj=BytesIO(archive)) as source:
            source.extractall(reference, filter="data")
        before = replay(reference, work / "reference-home", visible)
        after = replay(ROOT, work / "candidate-home", visible)
    reference_rows = [metrics(case, before[case["id"]]) for case in cases]
    candidate_rows = [metrics(case, after[case["id"]]) for case in cases]
    previous, current = summarize(reference_rows), summarize(candidate_rows)
    failures = [case["id"] for case, old, new in zip(cases, reference_rows, candidate_rows, strict=True)
                if new["ndcg_at_5"] + 1e-9 < old["ndcg_at_5"] or new["requests"] > old["requests"]]
    args.output.mkdir(parents=True, exist_ok=True)
    report = {
        "split": args.split, "dataset_sha256": sha256(data).hexdigest(),
        "baseline": REFERENCE, "baseline_source_sha256": sha256(archive).hexdigest(),
        "candidate": git("rev-parse", "HEAD").decode().strip(), "candidate_clean": clean,
        "source": "scripted_provider", "case_ids": [row["id"] for row in cases],
        "reference": previous, "current": current, "reference_cases": reference_rows, "candidate_cases": candidate_rows,
        "targets": {
            "ndcg_at_5_relative_10_percent": current["ndcg_at_5"] >= 1.10 * previous["ndcg_at_5"],
            "duplicate_rate_reduction_30_percent": (
                current["duplicate_rate"] <= 0.7 * previous["duplicate_rate"] if previous["duplicate_rate"] else None
            ),
        },
        "regressions": failures,
    }
    (args.output / "external-search.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n",
                                                       encoding="utf-8")
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
