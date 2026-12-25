"""Independent retrieval invariants at the ranking, source, and admission boundaries."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from hashlib import sha256
import json
import shutil
import subprocess

import pytest

from mana_agent.coding.adaptive_progress import AdaptiveProgress, ProgressKind
from mana_agent.coding.internal_engine import InternalCodingEngine
from mana_agent.coding.programmatic import ProgrammaticExecutionSession, ToolExecutionDispatcher
from mana_agent.coding.working_context import _fresh_sources
from mana_agent.observability.events import EventType, telemetry_scope
from mana_agent.tools.hybrid_retrieval import RETRIEVE, RetrievalSelection, retrieve, validate_retrieval
from mana_agent.tools.retrieval_ranking import DEFAULT_POLICY, fuse, tokens
from mana_agent.tools.structural_analysis import StructuralAnalysis
from mana_agent.utils.tool_policy import expand_tool_aliases


def write(root, path, text):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")
    return target


def select(cache, query, *, paths=None, **options):
    return retrieve(cache, RetrievalSelection(query=query, paths=paths or ["src"], **options))


def source_paths(result):
    return [candidate["source_evidence"]["path"] for candidate in result["candidates"]]


@pytest.fixture
def fixture(tmp_path):
    write(tmp_path, "src/z_service.py", "class SubscriptionProvisioningService:\n    def activate(self):\n        return True\n")
    write(tmp_path, "src/a_generic.py", "# generic subscription provisioning\nSUBSCRIPTION = 'active'\n")
    write(tmp_path, "src/consumer.py", "from .z_service import SubscriptionProvisioningService\n"
                                     "def provision():\n    return SubscriptionProvisioningService()\n")
    write(tmp_path, "outside.py", "class SubscriptionProvisioningService: pass\n")
    return StructuralAnalysis(tmp_path, cache_files=128)


def test_code_tokens_and_exact_definition_priority(fixture):
    words = set(tokens("HTTPServer.retryPolicy config.retry_limit Réactivation کلید_پرداخت"))
    assert {"httpserver.retrypolicy", "http", "server", "retry", "policy", "config.retry_limit",
            "réactivation", "کلید", "پرداخت"} <= words
    answer = select(fixture, "SubscriptionProvisioningService", mode="exact_symbol")
    result = answer["candidates"][0]
    assert result["kind"] == "declaration" and result["freshness"] == "current"
    assert result["source_evidence"]["path"] == "src/z_service.py"
    assert {channel["backend"] for channel in result["channels"]} == {"lexical", "structure"}
    assert "outside.py" not in source_paths(answer)
    path = select(fixture, "src/z_service.py", mode="exact_path")
    assert source_paths(path) == ["src/z_service.py"]
    assert path["candidates"][0]["source_evidence"]["sha256"] == sha256(
        (fixture.root / "src/z_service.py").read_bytes()).hexdigest()


def test_ranked_retrieval_and_rank_fusion_are_deterministic(fixture):
    policy = replace(DEFAULT_POLICY, smoothing=20)
    anchor = {"source_evidence": {"path": "owner.py"}, "kind": "declaration", "exact": True}
    noise = {"source_evidence": {"path": "noise.py"}, "kind": "occurrence"}
    answer = fuse({"lexical": [(("noise",), noise, 1.0, "literal"), (("owner",), anchor, None, "definition")],
                   "bm25": [(("noise",), noise, 19.0, "terms"), (("noise",), noise, 18.0, "duplicate")],
                   "unused": []}, policy)
    assert [item["source_evidence"]["path"] for item in answer] == ["owner.py", "noise.py"]
    assert answer[1]["rrf_score"] == pytest.approx(2 / 21)
    args = {"paths": ["src"], "channels": ["bm25", "structure"]}
    first = select(fixture, "subscription provisioning service", **args)
    second = select(fixture, "subscription provisioning service", **args)
    assert first["candidates"] == second["candidates"]
    assert second["retrieval_metrics"]["cache_hits"] == 3
    assert "src/z_service.py" in source_paths(first)


def test_graph_stamps_both_endpoints_and_does_not_guess_dynamic_calls(fixture):
    write(fixture.root, "src/dynamic.py", "import importlib\ndef load():\n    return importlib.import_module(name)\n")
    inbound = select(fixture, "SubscriptionProvisioningService", channels=["graph"], seed_path="src/z_service.py",
                     direction="reverse")
    edges = [row for row in inbound["candidates"] if row["kind"] == "relationship"]
    assert {(row["relationship"]["type"], row["resolution"]) for row in edges} >= {
        ("import", "static_path"), ("call", "syntactic"),
    }
    assert all(row["target_evidence"]["path"] == "src/z_service.py" for row in edges)
    dynamic = select(fixture, "importlib", channels=["graph"], seed_path="src/dynamic.py", direction="forward")
    assert any(row["relationship"]["type"] == "dynamic_import" and row["resolution"] == "unresolved"
               for row in dynamic["candidates"])
    (fixture.root / "src/z_service.py").unlink()
    assert _fresh_sources(fixture.root, inbound, lambda: None) == ["src/z_service.py"]


def test_graph_cycles_and_ambiguous_reexports(tmp_path):
    pytest.importorskip("tree_sitter_typescript")
    cache = StructuralAnalysis(tmp_path)
    write(tmp_path, "src/a.ts", 'export { value } from "./b";\n')
    write(tmp_path, "src/b.ts", 'export { value } from "./a";\n')
    write(tmp_path, "src/b/index.ts", "export const value = 1;\n")
    first = select(cache, "value", seed_path="src/a.ts", channels=["graph"], depth=2)
    assert any(row["relationship"]["type"] == "reexport" and row["resolution"] == "ambiguous"
               for row in first["candidates"])
    (tmp_path / "src/b/index.ts").unlink()
    second = select(cache, "value", seed_path="src/a.ts", channels=["graph"], depth=2)
    assert len(second["candidates"]) == 2
    assert all(row["target_evidence"] for row in second["candidates"])


def test_protected_ignored_binary_and_generated_content(tmp_path):
    if not shutil.which("git"):
        pytest.skip("Git is required for the ignore contract")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    write(tmp_path, ".gitignore", "ignored.py\n")
    write(tmp_path, "src/ignored.py", "marker")
    write(tmp_path, "src/safe.txt", "marker")
    write(tmp_path, "src/.env", "marker")
    write(tmp_path, "src/generated/stuff.py", "marker")
    write(tmp_path, "src/generated_tag.py", "# @generated\nmarker\n")
    write(tmp_path, "src/vendor/stuff.py", "marker")
    (tmp_path / "src/raw.py").write_bytes(b"marker\0")
    (tmp_path / "src/large.py").write_bytes(b"marker\n" * 300_000)
    try:
        (tmp_path / "src/link.py").symlink_to(tmp_path / "src/safe.txt")
    except OSError:
        pass
    result = select(StructuralAnalysis(tmp_path), "marker", channels=["lexical"])
    assert source_paths(result) == ["src/safe.txt"]
    assert not result["coverage"]["complete"]
    assert result["coverage"]["limitations"] == ["unreadable_binary_or_large"]


def test_regex_and_disabled_embedding_are_explicit(fixture):
    assert "src/z_service.py" in source_paths(select(fixture, r"class Subscription\w+Service", mode="regex"))
    invalid = select(fixture, "[", mode="regex")
    assert not invalid["ok"] and invalid["error_code"] == "INVALID_PATTERN"
    empty = select(fixture, "nothing_matches", channels=["embedding"])
    assert empty["channels"]["embedding"]["status"] == "unavailable"
    assert "negative_scope_sha256" not in empty
    with pytest.raises(ValueError, match="extra"):
        RetrievalSelection.model_validate({"query": "symbol", "embedding_url": "example"})


def test_incremental_external_edits_renames_and_concurrent_queries(fixture):
    path = fixture.root / "src/z_service.py"
    old = select(fixture, "activate", mode="exact_symbol")
    write(fixture.root, "src/z_service.py", path.read_text().replace("activate", "disable"))
    new = select(fixture, "disable", mode="exact_symbol")
    assert new["retrieval_metrics"]["files_parsed"] == 1
    assert new["candidates"][0]["source_evidence"]["sha256"] != old["candidates"][0]["source_evidence"]["sha256"]
    path.rename(path.with_name("renamed.py"))
    with ThreadPoolExecutor(max_workers=4) as pool:
        for result in pool.map(lambda _: select(fixture, "disable", mode="exact_symbol"), range(8)):
            assert source_paths(result) == ["src/renamed.py"]


def test_freshness_rechecked_before_sealing_and_cancellation_does_not_poison_index(fixture):
    result = retrieve(fixture, RetrievalSelection(query="activate", paths=["src"]), defer_validation=True)
    (fixture.root / "src/z_service.py").unlink()
    validate_retrieval(fixture.root, result, lambda: None)
    assert "src/z_service.py" not in source_paths(result)
    assert result["retrieval_metrics"]["stale_rejected"] > 0
    calls = 0

    def stop():
        nonlocal calls
        calls += 1
        if calls >= 6:
            raise InterruptedError("cancelled")

    with pytest.raises(InterruptedError):
        retrieve(fixture, RetrievalSelection(query="provision", paths=["src"]), check_active=stop)
    assert select(fixture, "provision")["candidates"]


def test_progress_shares_occurrences_across_channels_and_rejects_partial_absence(tmp_path):
    write(tmp_path, "src/a.txt", "configuration_key = yes\nsecond_key = true\n")
    cache = StructuralAnalysis(tmp_path)
    progress = AdaptiveProgress()
    args = {"query": "configuration_key", "paths": ["src"]}
    goal = "Locate configuration_key and missing_key in src"
    result = select(cache, "configuration_key", channels=["lexical"])
    targets = {"src"}
    assert progress.observe("repo_search", args, {"ok": True, "matches": [
        {"file": "src/a.txt", "line": 1, "text": "configuration_key = yes"}]}, goal=goal, targets=targets)
    assert progress.assess(RETRIEVE, args, result, goal=goal, targets=targets).classification == ProgressKind.REPETITIVE_ACTION
    state = progress.checkpoint()
    progress = AdaptiveProgress.restore(state)
    assert not progress.observe(RETRIEVE, args, result, goal=goal, targets=targets)
    second = select(cache, "second_key", channels=["bm25"])
    assert progress.observe(RETRIEVE, {"query": "second_key"}, second, goal=goal, targets=targets)
    absent_args = {"query": "missing_key", "paths": ["src"]}
    partial = select(cache, "missing_key", channels=["lexical", "embedding"])
    assert not progress.observe(RETRIEVE, absent_args, partial, goal=goal, targets=targets)
    complete = select(cache, "missing_key", channels=["lexical"])
    assert progress.observe(RETRIEVE, absent_args, complete, goal=goal, targets=targets)


def test_admission_programmatic_and_metadata_only_telemetry(fixture, monkeypatch, tmp_path):
    monkeypatch.setenv("MANA_HOME", str(tmp_path / "mana"))
    dispatcher = ToolExecutionDispatcher.for_coding_task(repo_root=fixture.root, task_id="retrieve-contract")
    definitions = InternalCodingEngine._build_tool_definitions(None, dispatcher)
    assert any(item["function"]["name"] == RETRIEVE for item in definitions)
    assert RETRIEVE not in expand_tool_aliases(["file_system", "inspect", "search"])[0]
    args = {"query": "SubscriptionProvisioningService", "paths": ["src"], "mode": "exact_symbol"}
    session = ProgrammaticExecutionSession(task_id="retrieve-contract", dispatcher=dispatcher)
    events = []
    with telemetry_scope(events.append, trace_id="retrieval-trace", attempt_id="retrieve-attempt"):
        direct = dispatcher.dispatch(RETRIEVE, args, call_id="native")
        returned = session.handle_function_call({"call_id": "program-call", "name": RETRIEVE, "arguments": args,
                                                 "caller": {"caller_id": "program"}})
    programmed = json.loads(returned["output"])
    assert direct["ok"] and direct["candidates"] == programmed["candidates"]
    retrieved = [event for event in events if event.event_type == EventType.REPOSITORY_RETRIEVAL]
    assert {event.action_id for event in retrieved} == {direct["execution"]["operation_id"],
                                                       programmed["execution"]["operation_id"]}
    assert {event.invocation_mode for event in retrieved} == {"direct", "programmatic"}
    assert all(event.retrieval["candidates"] > 0 for event in retrieved)
    assert args["query"] not in "".join(event.model_dump_json() for event in retrieved)
    assert not dispatcher.dispatch(RETRIEVE, {**args, "limit": 999})["ok"]
    with pytest.raises(PermissionError):
        retrieve(fixture, RetrievalSelection(query="outside.py", mode="exact_path"), authority_scope=("src",))


def test_requested_graph_edges_survive_unrelated_agreement(tmp_path):
    write(tmp_path, "src/source.py", "class Coordinator: pass\n")
    write(tmp_path, "src/listener.py", "from .source import Coordinator as Maker\ndef receive():\n    return Maker()\n")
    for number in range(16):
        write(tmp_path, f"src/decoy_{number:02}.py", f"def Maker_{number}():\n    return 'Maker'\n")
    result = select(StructuralAnalysis(tmp_path), "Maker",
                    channels=["lexical", "bm25", "structure", "graph"], seed_path="src/source.py",
                    direction="reverse", limit=2)
    assert {row["relationship"]["type"] for row in result["candidates"]} >= {"call", "import"}
    assert all(row["target_evidence"]["path"] == "src/source.py" for row in result["candidates"])


def test_checkout_switch_and_linked_worktree_isolation(tmp_path):
    if not shutil.which("git"):
        pytest.skip("Git is required for checkout isolation")
    root = tmp_path / "checkout"
    root.mkdir()
    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), "-c", "user.name=Fixture",
             "-c", "user.email=fixture@example.invalid", "-c", "commit.gpgSign=false", *args], text=True).strip()

    git("init", "-q")
    path = write(root, "src/counter.py", "def old_marker(): pass\n")
    git("add", "src/counter.py")
    git("commit", "-qm", "original")
    old = git("rev-parse", "HEAD")
    cache = StructuralAnalysis(root, repository_root=root)
    initial = select(cache, "old_marker", mode="exact_symbol")
    git("checkout", "-qb", "other")
    write(root, "src/counter.py", "def new_marker(): pass\n")
    git("add", "src/counter.py")
    git("commit", "-qm", "changed")
    current = select(cache, "new_marker", mode="exact_symbol")
    assert current["candidates"] and _fresh_sources(root, initial, lambda: None) == ["src/counter.py"]
    linked = tmp_path / "linked"
    git("worktree", "add", "-q", "--detach", str(linked), old)
    other = StructuralAnalysis(linked, repository_root=root)
    assert select(other, "old_marker", mode="exact_symbol")["candidates"]
    assert not select(other, "new_marker", mode="exact_symbol")["candidates"]
    assert path.read_text().startswith("def new_marker")


def test_resume_invalidates_a_changed_relationship_endpoint(fixture):
    from mana_agent.gateway.mode_workflow import ModeWorkflow

    result = select(fixture, "provision", channels=["graph"], seed_path="src/consumer.py")
    assert any(candidate.get("target_evidence") for candidate in result["candidates"])
    (fixture.root / "src/z_service.py").write_text("# changed endpoint\n")
    held = {"native_messages": [{"role": "tool", "content": json.dumps(result)}]}
    messages, drift = ModeWorkflow._refresh_adaptive_history(ModeWorkflow.__new__(ModeWorkflow), fixture.root, held, {})
    assert drift == {"src/z_service.py"}
    latest = json.loads(messages[0]["content"])
    assert any(row.get("target_evidence") and row.get("freshness") == "historical" and row.get("stale")
               for row in latest["candidates"])


def test_duplicate_delivery_does_not_republish_stale_candidates(fixture):
    dispatcher = ToolExecutionDispatcher.for_coding_task(repo_root=fixture.root, task_id="duplicate-hybrid",
                                                         cache_enabled=False)
    args = {"query": "src/z_service.py", "mode": "exact_path"}
    initial = dispatcher.dispatch(RETRIEVE, args, call_id="first")
    assert initial["candidates"]
    (fixture.root / "src/z_service.py").unlink()
    repeated = dispatcher.dispatch(RETRIEVE, args, call_id="first")
    assert not repeated["candidates"] and repeated["stale"]
    assert repeated["execution"]["operation_id"] == initial["execution"]["operation_id"]
