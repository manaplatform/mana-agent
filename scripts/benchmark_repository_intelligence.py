"""Compare native Coding revisions using identical disposable coding fixtures."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import subprocess
import tempfile
import time
import tracemalloc
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

FIXTURE_CHECK = ("python", "check.py")


@dataclass(frozen=True)
class Fixture:
    name: str
    goal: str
    target: str
    symbol: str
    scope: str
    old: str
    new: str
    source: str
    extras: tuple[tuple[str, str], ...] = ()

    def files(self):
        return {self.target: self.source, **dict(self.extras)}

    def correct(self, root):
        for name, source in self.files().items():
            path = root / name
            expected = (source.replace(self.old, self.new, 1) if name == self.target else source).encode()
            if path.resolve() != path or not path.is_file():
                return False
            metadata = path.stat()
            if metadata.st_nlink != 1 or metadata.st_size != len(expected) or path.read_bytes() != expected:
                return False
        return True


FIXTURES = (
    Fixture("python-repair", "Make the checkout reject an empty basket.", "checkout.py", "accepts_empty_basket",
            "checkout.py", "return True", "return False", "def accepts_empty_basket():\n    return True\n"),
    Fixture("typescript-type", "Add boolean storageAreaUsage to Usage.", "src/usage.ts", "Usage", "src",
            "total: number", "total: number; storageAreaUsage: boolean", "export interface Usage { total: number }\n",
            (("src/renderer.ts", "import type { Usage } from './usage';\ndeclare const usage: Usage;\nusage.storageAreaUsage;\n"),)),
    Fixture("cross-file-feature", "Make format_status use the heading Ready.", "pkg/formatters.py",
            "format_status", "pkg", 'return "Waiting"', 'return "Ready"',
            'def format_status():\n    return "Waiting"\n',
            (("pkg/main.py", "from .formatters import format_status\nvalue = format_status()\n"),)),
    Fixture("moved-implementation", "The event handler moved. Find normalize_event and return the lowercase value.",
            "events/current.py", "normalize_event", "events", "return event", "return event.lower()",
            "def normalize_event(event):\n    return event\n",
            (("events/old.py", "# Handler moved; this module intentionally contains no implementation.\n"),)),
    Fixture("large-symbol", "Change calculate_total to return quantity times two.", "pricing.py", "calculate_total",
            "pricing.py", "return quantity", "return quantity * 2",
            "# Module documentation\n" + "# Existing prices and notes\n" * 320 +
            "def calculate_total(quantity):\n    return quantity\n"),
    Fixture("failing-test-caller", "Repair health handling so the existing ready status assertion passes.",
            "api/handler.py", "handle_health", "api", 'return "starting"', 'return "ready"',
            'def handle_health():\n    return "starting"\n',
            (("tests/test_health.py", 'from api.handler import handle_health\nassert handle_health() == "ready"\n'),)),
    Fixture("monorepo-package", "Within packages/billing, make billing_enabled return True.", "packages/billing/service.py",
            "billing_enabled", "packages/billing", "return False", "return True",
            "def billing_enabled():\n    return False\n",
            (("packages/marketing/service.py", "def billing_enabled():\n    return False\n"),)),
    Fixture("direct-config", "In config.toml change concurrency from 2 to 4.", "config.toml", "", "config.toml",
            "concurrency = 2", "concurrency = 4", "concurrency = 2\n"),
    Fixture("ambiguous-method", "Make BillingService.resolve return 'invoice'. Preserve the other resolve method.",
            "services.py", "BillingService.resolve", "services.py", 'return "draft"', 'return "invoice"',
            'class SearchService:\n    def resolve(self):\n        return "record"\n'
            + "# Existing service adapters and notes\n" * 700
            + 'class BillingService:\n    def resolve(self):\n        return "draft"\n'),
)


class Recorder:
    def __init__(self, fixture, navigation, live=None):
        self.fixture = fixture
        self.navigation = navigation
        self.live = live
        self.bytes_seen = self.source_lines = self.model_calls = self.input_tokens = self.output_tokens = 0
        self.started = time.perf_counter()
        self.first_relevant = self.first_edit = None
        self.seen_files = set()
        self.cache_hits = self.files_parsed = self.structure_ms = 0
        self.unnecessary_reads = self.stale_retrievals = 0
        self.seen_results = set()
        self.schema_bytes = self.provider_seconds = 0

    def with_tools(self, tools):
        self.schema_bytes += len(json.dumps(tools, ensure_ascii=False, separators=(",", ":")).encode())
        self.offered = {entry["function"]["name"]: entry["function"]["parameters"] for entry in tools}
        if self.live is not None:
            self.bound = self.live.with_tools(tools)
        return self

    async def generate(self, messages, *, continuation):
        from mana_agent.coding.models import CODING_RESULT_TOOL, ISOLATED_CHECK_TOOL

        fixture = self.fixture
        self.bytes_seen += sum(len(msg.model_dump_json().encode()) for msg in messages)
        number = self.model_calls
        self.model_calls += 1
        last_result = None
        for message in messages:
            if message.role != "tool" or message.tool_call_id in self.seen_results:
                continue
            self.seen_results.add(message.tool_call_id)
            try:
                result = json.loads(message.content)
            except ValueError:
                continue
            if not isinstance(result, dict):
                continue
            last_result = result
            locations = [*result.get("matches", []), *result.get("symbols", []), *result.get("locations", [])]
            content = result.get("content")
            self.cache_hits += result.get("cache_hits", 0) + bool(result.get("cache_hit"))
            self.files_parsed += result.get("files_parsed", 0)
            if result.get("backends"):
                self.structure_ms += result.get("duration_ms") or result.get("execution", {}).get("duration_ms", 0) or 0
            self.stale_retrievals += bool(result.get("stale"))
            if isinstance(content, str) and result.get("path"):
                self.source_lines += len(content.splitlines())
                self.seen_files.add(result["path"])
                self.unnecessary_reads += result["path"] != fixture.target
            if self.first_relevant is None and (result.get("path") == fixture.target
                    or any(row.get("file") == fixture.target for row in locations)):
                self.first_relevant = time.perf_counter() - self.started
            if self.first_edit is None and result.get("mutations"):
                self.first_edit = time.perf_counter() - self.started
        if self.live is not None:
            started = time.perf_counter()
            response = await self.bound.generate(messages, continuation=continuation)
            self.provider_seconds += time.perf_counter() - started
            usage = getattr(response, "usage", None)
            self.input_tokens += getattr(usage, "input_tokens", 0) or 0
            self.output_tokens += getattr(usage, "output_tokens", 0) or 0
            return response

        steps = []
        if fixture.symbol and self.navigation == "text":
            steps = [("repo_search", {"paths": [fixture.scope], "query": fixture.symbol.rsplit(".", 1)[-1]}),
                     ("read_file", {"path": fixture.target})]
        elif fixture.symbol:
            steps = [("find_symbols", {"paths": [fixture.scope], "query": fixture.symbol}),
                     ("read_symbol", {"path": fixture.target, "symbol": fixture.symbol})]
            if number == 1:
                assert last_result and any(row.get("file") == fixture.target for row in last_result.get("symbols", []))
        steps += [
            ("edit_file", {"path": fixture.target, "old_string": fixture.old, "new_string": fixture.new}),
            (ISOLATED_CHECK_TOOL, {"argv": list(FIXTURE_CHECK)}),
            (CODING_RESULT_TOOL, {"disposition": "complete", "summary": "Fixture check passed."}),
        ]
        if number >= len(steps):
            name, arguments = CODING_RESULT_TOOL, {"disposition": "blocked",
                "summary": (last_result or {}).get("error", "Scripted verification was unsuccessful.")}
        else:
            name, arguments = steps[number]
            if "evidence_need" in self.offered.get(name, {}).get("properties", {}):
                arguments["evidence_need"] = "Locate the declaration and exact source needed for the requested edit."
        return SimpleNamespace(tool_calls=[{"id": f"script-{number}", "name": name, "args": arguments}])


def evaluate(fixture, navigation, live_model, rounds, *, exact_approval=False):
    from mana_agent.coding.internal_engine import InternalCodingEngine
    from mana_agent.coding.models import CodingTask, ISOLATED_CHECK_TOOL, WorkspaceContext
    from mana_agent.tools.contracts import ToolContract

    measurements = []
    for repeat in range(rounds):
        with tempfile.TemporaryDirectory(prefix="mana-part2-fixture-") as temporary:
            scratch = Path(temporary).resolve()
            root = scratch / "checkout"
            root.mkdir()
            task_id = f"coding-fixture-{fixture.name}-{repeat}"
            for name, content in fixture.files().items():
                target = root / name
                target.parent.mkdir(exist_ok=True, parents=True)
                target.write_text(content, encoding="utf-8")

            def verify(**arguments):
                if tuple(arguments["argv"]) != FIXTURE_CHECK:
                    return {"ok": False, "executed": 0, "error_code": "OUTSIDE_FIXTURE_APPROVAL",
                            "error": "This workspace authorizes only verify_coding_change with argv [python, check.py]."}
                if exact_approval:
                    exit_code = approved_fixture_check(root, scratch, fixture, task_id)
                else:
                    exit_code = 0 if fixture.correct(root) else 1
                passed = exit_code == 0
                return {"ok": passed, "passed": passed, "exit_code": exit_code,
                        "argv": list(FIXTURE_CHECK), "cwd": ".",
                        "output": f"{fixture.target}: {'fixture accepted the change' if passed else 'fixture still failing'}"}

            verify.tool_contract = ToolContract(name=ISOLATED_CHECK_TOOL, description="Run the fixture's objective acceptance check.",
                input_schema={"type": "object", "properties": {"argv": {"type": "array", "items": {"type": "string"}}},
                              "required": ["argv"], "additionalProperties": False},
                output_schema={}, error_format={}, required_capability="test_execution", effect="read_only")
            recorder = Recorder(fixture, navigation, live=live_model)
            model = InternalCodingEngine(model="gpt-6-luna" if live_model else "scripted-fixture",
                provider="openai", llm_client=recorder, max_tool_calls=12, global_memory=False,
                programmatic_tool_calling_enabled=False, extra_tools={ISOLATED_CHECK_TOOL: verify})
            model.max_model_turns = 10
            model.allowed_tools = frozenset({
                "ls", "list_files", "read_file", "repo_search", "repo_batch_read", "repo_batch_search",
                "find_symbols", "read_symbol", "navigate_symbol", "call_graph", "repository_map",
                "context_read_artifact", "edit_file", "multi_edit_file", "write_file", "apply_patch", ISOLATED_CHECK_TOOL,
            })
            task = CodingTask(task_id=task_id, goal=fixture.goal,
                context={"adaptive_mode": "auto"}, acceptance_criteria=[
                    "Make the smallest change and run verify_coding_change with argv [python, check.py]. "
                    "The registered verifier runs the fixture check directly."
                ])
            workspace = WorkspaceContext(repository_path=root, worktree_path=root, allow_in_place_write=True)
            result = asyncio.run(model.execute(task, workspace))
            measurements.append({"case": fixture.name, "run": repeat, "pass": fixture.correct(root),
                "runtime_status": result.status, "elapsed_seconds": time.perf_counter() - recorder.started,
                "time_to_first_relevant_seconds": recorder.first_relevant, "time_to_first_edit_seconds": recorder.first_edit,
                "files_read": len(recorder.seen_files), "source_lines": recorder.source_lines,
                "serialized_input_bytes": recorder.bytes_seen, "model_calls": recorder.model_calls,
                "offered_schema_bytes": recorder.schema_bytes,
                "provider_seconds": recorder.provider_seconds if live_model else None,
                "tool_calls": len(result.continuation_context.get("executed_operations", [])),
                "tool_counts": dict(Counter(row["tool"] for row in result.continuation_context.get("executed_operations", []))),
                "input_tokens": recorder.input_tokens if live_model else None,
                "output_tokens": recorder.output_tokens if live_model else None,
                "parser_files": recorder.files_parsed, "cache_hits": recorder.cache_hits, "structural_ms": recorder.structure_ms,
                "unnecessary_reads": recorder.unnecessary_reads, "stale_retrievals": recorder.stale_retrievals,
                "false_blocker": result.status == "failed" and fixture.correct(root),
                "status_detail": ("; ".join(result.errors) or result.summary or "")[:200] if not live_model else ""})
    return measurements


def approved_fixture_check(root, scratch, fixture, task_id):
    """Grant the exact registered fixture check. The runner reads fixture bytes only."""
    from mana_agent.multi_agent.agents.tool_runner_agent import assert_tool_runner, current_operation
    from mana_agent.transactional_actions.adapters import ShellActionAdapter
    from mana_agent.transactional_actions.approvals import ApprovalRegistry
    from mana_agent.transactional_actions.gateway import ActionGateway
    from mana_agent.transactional_actions.models import PolicyOutcome
    from mana_agent.transactional_actions.policy import ActionPolicy, PolicyConfig
    from mana_agent.transactional_actions.store import ActionStore

    assert_tool_runner("verify_coding_change")
    operation = current_operation()
    if operation.request.task_id != task_id or root != scratch / "checkout" or root.resolve() != root:
        raise PermissionError("The fixture check is outside its assigned evaluation workspace.")

    def check(argv, *, cwd, **_):
        operation.validate_live()
        if tuple(argv) != FIXTURE_CHECK or cwd != root:
            raise PermissionError("Unexpected evaluation invocation.")
        return subprocess.CompletedProcess(argv, 0 if fixture.correct(root) else 1, "", "")

    approvals = ApprovalRegistry(scratch / "approvals")
    gateway = ActionGateway(store=ActionStore(scratch / "actions"), approvals=approvals,
                            policy=ActionPolicy(PolicyConfig(workspace_roots=(root,))))
    adapter = ShellActionAdapter(argv=list(FIXTURE_CHECK), cwd=root, environment={}, expected_outputs=[],
        parent_task_id=task_id, actor="user", originating_agent="internal_coding", runner=check,
        allow_command_result_verification=True, idempotency_key=operation.request.operation_id,
        policy_context={"fixture": fixture.name, "tool": "verify_coding_change"})
    action = gateway.propose(adapter)
    if action.policy_decision.outcome is not PolicyOutcome.REQUIRE_APPROVAL:
        raise PermissionError("Expected an explicit fixture-check approval requirement.")
    grant = approvals.issue(action, approved_by="explicit-fixture-evaluation")
    return gateway.execute(adapter, approval_id=grant.approval_id).result["returncode"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=("baseline", "candidate"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rounds", type=int)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--case", choices=[fixture.name for fixture in FIXTURES])
    parser.add_argument("--navigation", choices=("text", "structure"),
                        help="Use the same scripted navigation in both revisions for a paired comparison.")
    parser.add_argument("--approve-fixture-checks", action="store_true",
                        help="Authorize exact fixture checks in disposable benchmark workspaces.")
    args = parser.parse_args()
    rounds = args.rounds if args.rounds is not None else (1 if args.live else 3)
    if not 1 <= rounds <= 10:
        parser.error("--rounds must be between 1 and 10")
    tracemalloc.start()
    started = time.perf_counter()
    import mana_agent.commands.cli  # noqa: F401
    startup = time.perf_counter() - started
    startup_peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    if args.live:
        from mana_agent.llm.engine import create_model
        key = os.environ.get("MANA_PART2_EVAL_KEY")
        if not key:
            parser.error("MANA_PART2_EVAL_KEY is required for live evaluation")
        live = create_model(model="gpt-6-luna", provider="openai", api_key=key,
                            model_configuration={"max_output_tokens": 900})
    else:
        live = None
    navigation = args.navigation or ("text" if args.variant == "baseline" else "structure")
    rows = [row for fixture in FIXTURES if not args.case or fixture.name == args.case
            for row in evaluate(fixture, navigation, live, rounds, exact_approval=args.approve_fixture_checks)]
    result = {"variant": args.variant, "live": args.live,
              "navigation": None if args.live else navigation,
              "fixture_approval": "exact" if args.approve_fixture_checks else "registered_objective_check",
              "fixture_manifest_sha256": sha256(repr(FIXTURES).encode()).hexdigest(),
              "startup_import_seconds": startup, "startup_peak_bytes": startup_peak, "rows": rows}
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "rows"} | {
        "cases": len(rows), "objective_passes": sum(row["pass"] for row in rows),
        "runtime_completed": sum(row["runtime_status"] == "completed" for row in rows),
        "median_seconds": statistics.median(row["elapsed_seconds"] for row in rows) if rows else None,
    }))


if __name__ == "__main__":
    main()
