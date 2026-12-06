"""Replay identical command outputs and dependency decisions against two checkouts."""
from __future__ import annotations

import asyncio
import json
import statistics
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


OUTPUTS = (
    ("large-typescript-build", ["tsc"], 2, "src/a.ts(2,5): error TS2322: Type mismatch\n" + "routine output\n" * 12000),
    ("python-failing-assertion", ["python", "-m", "pytest"], 1,
     'Traceback (most recent call last):\n  File "test_app.py", line 2, in test_app\n'
     '    assert actual == expected\nAssertionError: expected ready, received waiting\n'
     + "routine output\n" * 1200),
    ("missing-check-executable", ["missing-check"], 127, "missing-check: command not found"),
    ("successful-empty-test-run", ["pytest"], 0, "===================== 2 skipped in 0.05s ====================="),
)


def command_probe(root, argv, exit_code, output):
    from mana_agent.coding.adaptive import AdaptiveVerificationCommand
    from mana_agent.gateway.mode_workflow import run_checkout_verification

    class RecordedOperation:
        request = SimpleNamespace(task_id="fixture", operation_attempt_id="recorded-attempt")
        protected = ()

        def __init__(self):
            self.references = {}

        def validate_live(self):
            pass

        def retain(self, channel, output):
            self.references.setdefault(channel, []).append({"reference": "fixture", "length": len(output)})

    operation = RecordedOperation()
    response = {"ok": exit_code == 0, "returncode": exit_code, "stdout": output}
    with (patch("mana_agent.multi_agent.agents.tool_runner_agent.current_operation", return_value=operation),
          patch("mana_agent.transactional_actions.runtime.default_action_gateway", return_value=object()),
          patch("mana_agent.coding.programmatic.execute_coding_shell_action", return_value=response)):
        return asyncio.run(run_checkout_verification(root, AdaptiveVerificationCommand(argv=argv), task_id="fixture"))


def measure(root, sample):
    label, argv, exit_code, output = sample
    times = []
    for _ in range(5):
        started = time.perf_counter()
        result = command_probe(root, argv, exit_code, output)
        times.append((time.perf_counter() - started) * 1000)
    available = result.get("output", "")
    observed = result.get("diagnostics", [])
    return {"case": label, "cold_ms": round(times[0], 3), "warm_median_ms": round(statistics.median(times[1:]), 3),
            "accepted_as_passing": result["passed"], "retained_output": bool(result.get("output_artifact_ref")),
            "early_diagnostic_available": any(marker in available or marker in json.dumps(observed)
                                              for marker in ("TS2322", "expected ready", "command not found")),
            "diagnostics": len(observed),
            "receipt_bytes": len(json.dumps(result).encode())}


def scheduler_probe():
    from mana_agent.coding.scheduler import DependencyGraph, ParallelToolExecutor

    calls = [
        {"id": "find", "name": "repo_search", "args": {"paths": ["pkg"], "query": "entrypoint"}},
        {"id": "edit", "name": "write_file", "args": {"path": "pkg/handler.py"}},
        {"id": "check", "name": "verify_coding_change", "args": {"argv": ["pytest", "tests/test_handler.py"]}},
        {"id": "sibling", "name": "read_file", "args": {"path": "README.md"}},
    ]
    graph = DependencyGraph.build(calls)

    class FixtureDispatcher:
        def dispatch(self, tool, args, **kwargs):
            return {"ok": tool != "write_file"}

    results = asyncio.run(ParallelToolExecutor().execute_turn(graph, FixtureDispatcher()))
    return {"scoped_search_orders_edit": "find" in graph.nodes["edit"].dependencies,
            "failed_edit_blocks_verification": results["check"]["status"] == "skipped",
            "sibling_read_completed": results["sibling"]["status"] == "completed"}


def main():
    with tempfile.TemporaryDirectory(prefix="mana-verification-benchmark-") as directory:
        root = Path(directory).resolve()
        results = [measure(root, sample) for sample in OUTPUTS]
    print(json.dumps({"checks": results, "scheduler": scheduler_probe()}, indent=2))


if __name__ == "__main__":
    main()
