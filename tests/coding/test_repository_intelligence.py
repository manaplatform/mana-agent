"""Scoped source navigation, retained context, and progress regressions."""
from __future__ import annotations

import importlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from mana_agent.chat.activity import safe_text
from mana_agent.coding.adaptive_progress import AdaptiveProgress
from mana_agent.coding.working_context import (
    CodingContextSelection, read_retained_source, retrieve_coding_context, working_context_summary,
)
from mana_agent.context_cost.artifact_store import ArtifactAccessError, ContextArtifactStore
from mana_agent.context_cost.compression import engineering_projection
from mana_agent.repository_evidence.models import EvidenceRef, EvidenceSource
from mana_agent.repository_evidence.observations import project_source_observations, read_source
from mana_agent.tools.repository import execute_repository_discovery
from mana_agent.tools.structural_analysis import StructuralAnalysis


def inspect(root, name, **args):
    return execute_repository_discovery(root, name, args)


@pytest.mark.parametrize(("extension", "grammar", "text", "symbol", "relationship"), [
    ("js", "javascript", "export class Widget extends Base { run() { return render(); } }",
     "Widget.run", ("inherits", "Base")),
    ("jsx", "javascript", "export const Widget = () => <div />;\n", "Widget", ("export", "Widget")),
    ("ts", "typescript", 'import { X } from "./x"; export interface Widget { save(): X };',
     "Widget.save", ("import", '"./x"')),
    ("tsx", "typescript", "export const Widget = () => <div />;\n", "Widget", ("export", "Widget")),
    ("go", "go", 'package demo\nimport "fmt"\nfunc (w *Widget) Run() { fmt.Println("ok") }\n',
     "Widget.Run", ("call", "fmt.Println")),
    ("rs", "rust", "pub struct Widget; impl Work for Widget { fn run(&self) { render(); } }",
     "Widget.run", ("implements", "Work")),
    ("java", "java", "class Widget extends Base implements Work { void run() { helper(); } }",
     "Widget.run", ("implements", "Work")),
    ("php", "php", "<?php namespace Demo; class Widget extends Base { public function run() { helper(); } }",
     "Demo.Widget.run", ("inherits", "Base")),
    ("c", "c", "#include <stdio.h>\nstruct Widget { int i; }; int run() { return helper(); }\n",
     "run", ("import", "<stdio.h>")),
    ("cpp", "cpp", "namespace demo { class Widget : public Base { public: void run() { helper(); } }; }",
     "demo.Widget.run", ("inherits", "Base")),
])
def test_optional_grammar_adapters(tmp_path, extension, grammar, text, symbol, relationship):
    pytest.importorskip("tree_sitter")
    pytest.importorskip("tree_sitter_" + grammar)
    root = tmp_path.resolve()
    name = f"example.{extension}"
    (root / name).write_bytes(text.encode())
    analysis = StructuralAnalysis(root)
    parsed, status = analysis.analyze(name, lambda: None)
    assert status == "parsed"
    hits = [row for row in parsed.symbols if row["qualified_name"] == symbol]
    assert len(hits) == 1
    assert hits[0]["parent"] == symbol.rpartition(".")[0]
    assert 1 <= hits[0]["start_line"] <= hits[0]["end_line"] <= len(text.splitlines())
    assert hits[0]["source_evidence"]["sha256"] == parsed.digest
    assert relationship in {(row["kind"], row["callee"]) for row in parsed.edges}


def test_navigation_reads_only_the_selected_current_symbol(tmp_path):
    root = tmp_path.resolve()
    (root / "a.py").write_bytes(b"class Example:\n    def total(self):\n        return 4\n\nExample().total()\n")
    (root / "b.py").write_text("def total():\n    return 5\n")
    hits = inspect(root, "find_symbols", paths=["a.py", "b.py"], query="total")["symbols"]
    assert [hit["qualified_name"] for hit in hits] == ["Example.total", "total"]
    observed = hits[0]
    selection = {"path": "a.py", "start_line": observed["start_line"], "end_line": observed["end_line"],
                 "sha256": observed["sha256"]}
    assert inspect(root, "read_symbol", **selection)["content"] == "    def total(self):\n        return 4\n"
    by_name = inspect(root, "read_symbol", path="a.py", symbol="Example.total")
    assert by_name["coverage"] == "complete_symbol"
    refs = inspect(root, "navigate_symbol", path="a.py", operation="references", symbol="total")
    assert [row["line"] for row in refs["references"]] == [5]
    assert refs["references"][0]["resolution"] == "syntactic"
    (root / "a.py").write_text("def total():\n    return 6\n")
    assert inspect(root, "read_symbol", **selection)["stale"]
    assert not inspect(root, "find_symbols", path="../outside.py", query="total")["ok"]


def test_cache_reuses_unchanged_bytes_and_reparses_only_modified_source(tmp_path):
    pytest.importorskip("tree_sitter")
    pytest.importorskip("tree_sitter_typescript")
    root = tmp_path.resolve()
    (root / "before.ts").write_text("export interface Before {}\n")
    (root / "other.ts").write_text("export interface Other {}\n")
    analysis = StructuralAnalysis(root, cache_files=4)
    old, _ = analysis.analyze("before.ts", lambda: None)
    analysis.analyze("other.ts", lambda: None)
    (root / "before.ts").write_text("export interface After {}\n")
    current, updated = analysis.analyze("before.ts", lambda: None)
    assert updated == "incremental"
    assert current.digest != old.digest
    assert current.symbols[0]["name"] == "After"
    assert analysis.analyze("other.ts", lambda: None)[1] == "hit"
    (root / "before.ts").rename(root / "renamed.ts")
    assert analysis.analyze("renamed.ts", lambda: None)[1] == "parsed"
    with pytest.raises(ValueError, match="existing regular file"):
        analysis.analyze("before.ts", lambda: None)
    another = root / "worktree"
    another.mkdir()
    (another / "other.ts").write_text("export interface Other {}\n")
    assert StructuralAnalysis(another).analyze("other.ts", lambda: None)[1] == "parsed"


def test_unavailable_and_partial_analysis_do_not_claim_resolution(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    (root / "a.ts").write_text("export interface Widget {}\n")
    (root / "bad.py").write_text("def broken(\n")
    (root / "README.md").write_text("Widget\n")
    original = importlib.import_module

    def import_package(name):
        if name == "tree_sitter_typescript":
            raise ImportError("fixture: missing grammar")
        return original(name)

    monkeypatch.setattr("mana_agent.tools.structural_analysis.importlib.import_module", import_package)
    assert inspect(root, "find_symbols", path="a.ts", query="Widget")["error_code"] == "MISSING_DEPENDENCY"
    text = inspect(root, "navigate_symbol", path="a.ts", query="Widget", operation="definition", backend="text")
    assert text["resolution"] == "text"
    assert inspect(root, "find_symbols", path="bad.py")["limitations"][0]["reason"] == "syntax_error"
    assert inspect(root, "find_symbols", path="README.md")["limitations"][0]["reason"] == "unsupported_language"


def test_structural_progress_requires_task_backed_novelty(tmp_path):
    root = tmp_path.resolve()
    (root / "unknown.py").write_text("def reject_empty_basket():\n    return False\n")
    (root / "other.py").write_text("def install_network_tunnel():\n    return True\n")
    progress = AdaptiveProgress()
    goal = "Checkout should reject an empty basket"
    other = inspect(root, "find_symbols", path="other.py")
    assert not progress.observe("find_symbols", {"path": "other.py"}, other, goal=goal, targets=set())
    assert progress.advance(False, 1) == "replan"
    actual = inspect(root, "find_symbols", path="unknown.py")
    assert progress.observe("find_symbols", {"path": "unknown.py"}, actual, goal=goal, targets=set())
    assert progress.advance(True, 1) is None
    backend_variant = {**actual, "symbols": [{**actual["symbols"][0], "backend": "lsp"}]}
    assert not progress.observe("find_symbols", {}, backend_variant, goal=goal, targets=set())
    assert not progress.observe("repository_map", {}, actual, goal=goal, targets=set())


def test_unknown_structure_is_excluded_from_projection_and_working_context(tmp_path):
    (tmp_path / "app.py").write_text("value = 1\n")
    source = read_source(tmp_path, "app.py")
    current = {**source, "freshness": "current", "validation": "supported"}
    unknown = {**source, "classification": "unknown"}
    stale = {**source, "freshness": "stale"}
    projected = project_source_observations({"ok": True, "locations": [unknown, current, stale]})
    assert projected["locations"] == [current]
    progress = AdaptiveProgress()
    assert not progress.observe("read_file", {"path": "app.py"}, unknown, goal="Fix app.py", targets={"app.py"})
    state = SimpleNamespace(executed_operations=[], changed_files=[], verification_results=[])
    assert "app.py" not in working_context_summary(progress, state)
    assert progress.observe("read_file", {"path": "app.py"}, current, goal="Fix app.py", targets={"app.py"})
    assert "app.py lines 1–1" in working_context_summary(progress, state)


def test_working_context_reports_baseline_coverage_without_selecting_action():
    state = SimpleNamespace(executed_operations=[], changed_files=[], verification_results=[{
        "result": {"purpose": "baseline", "passed": True, "criterion": "The current checkout builds."},
    }])
    summary = working_context_summary(AdaptiveProgress(), state)

    assert "Latest baseline check passed" in summary
    assert "The current checkout builds." in summary
    assert "next edit" not in summary
    assert "before-state" not in summary


@pytest.mark.parametrize("line_ending", [b"\n", b"\r\n"], ids=["lf", "crlf"])
def test_artifact_reuse_validates_workspace_revision_and_coverage(tmp_path, monkeypatch, line_ending):
    root = tmp_path.resolve()
    target = root / "code.py"
    target.write_bytes(line_ending.join((b"first", b"second", b"third", b"")))
    retained = read_source(root, "code.py", start_line=2, end_line=2)
    retained["content"] = safe_text(retained["content"])
    store = ContextArtifactStore(root / "artifacts")
    identity = {"session_id": "session", "repository_id": "repo", "workspace_id": "worktree"}
    ref = store.put(retained, content_type="execution/result", **identity).artifact_id
    monkeypatch.setattr("mana_agent.context_cost.artifact_store.ContextArtifactStore", lambda **_: store)
    context = SimpleNamespace(conversation_id="session", repository_id="repo")
    operation = SimpleNamespace(authority=SimpleNamespace(activity=context, taskboard=None,
        workspace=SimpleNamespace(worktree_path=root)), request=SimpleNamespace(task_id="task"),
        runner=SimpleNamespace(workspace_id="worktree", retention_days=30),
        check_active=lambda: None, validate_live=lambda: None)

    def retrieve(**kwargs):
        return retrieve_coding_context(operation, CodingContextSelection(artifact_ref=ref, path="code.py", **kwargs))

    result = retrieve(line_start=2, line_end=2)
    assert result["content"] == "second\n"
    assert result["coverage"] == "range"
    selection = CodingContextSelection(path="code.py", line_start=2, line_end=2)
    current = read_retained_source(root, ref, selection, store=store, **identity)
    assert current is not None and current["content"] == "second\n" and current["reused"]
    assert retrieve(line_start=1, line_end=2)["error_code"] == "RETAINED_RANGE_NOT_FOUND"
    operation.runner.workspace_id = "different-worktree"
    with pytest.raises(ArtifactAccessError, match="scope"):
        retrieve(line_start=2)
    operation.runner.workspace_id = "worktree"
    target.write_text("changed\n")
    assert read_retained_source(root, ref, selection, store=store, **identity) is None
    assert retrieve(line_start=2)["stale"]
    historical = retrieve(line_start=2, historical=True)
    assert historical["freshness"] == "historical"
    assert historical["content"] == "second\n"


def test_artifact_path_lookup_skips_foreign_link_but_exact_reference_fails(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    (root / "code.py").write_bytes(b"first\nsecond\n")
    source = read_source(root, "code.py")
    store = ContextArtifactStore(root / "artifacts")
    monkeypatch.setattr("mana_agent.context_cost.artifact_store.ContextArtifactStore", lambda **_: store)
    records = {}
    for workspace in ("current", "foreign"):
        artifact = store.put(source, session_id="session", repository_id="repo",
                             workspace_id=workspace, content_type="execution/result")
        records[workspace] = SimpleNamespace(
            evidence_id=workspace, revision=1, usable=True, source_view=str(root), observation={"tool": "read_file"},
            sources=(EvidenceSource.model_validate(source["source_evidence"]),),
            provenance=SimpleNamespace(result_reference=artifact.artifact_id),
        )
    task = SimpleNamespace(session_id="session", primary_repository_id="repo", coding_assignment={},
                           evidence_refs=[EvidenceRef(evidence_id=key, revision=1) for key in records])
    board = SimpleNamespace(get=lambda ref: records[ref.evidence_id], _source_current=lambda _: True,
                            recent_reuse_artifacts=lambda _: {})
    taskboard = SimpleNamespace(get_task=lambda _: task, evidence_board=lambda **_: board)
    operation = SimpleNamespace(
        authority=SimpleNamespace(activity=SimpleNamespace(conversation_id="session", repository_id="repo"),
                                  taskboard=taskboard, workspace=SimpleNamespace(worktree_path=root)),
        request=SimpleNamespace(task_id="task"), runner=SimpleNamespace(workspace_id="current", retention_days=30),
        check_active=lambda: None, validate_live=lambda: None,
    )
    result = retrieve_coding_context(operation, CodingContextSelection(path="code.py", line_start=2))
    assert result["content"] == "second\n"
    assert result["evidence_id"] == "current"
    with pytest.raises(ArtifactAccessError, match="scope"):
        retrieve_coding_context(operation, CodingContextSelection(path="code.py", evidence_id="foreign"))
    with pytest.raises(ArtifactAccessError, match="scope"):
        retrieve_coding_context(operation, CodingContextSelection(
            path="code.py", artifact_ref=records["foreign"].provenance.result_reference,
        ))


def test_source_projection_keeps_signatures_ranges_and_failure_receipts(tmp_path):
    root = tmp_path.resolve()
    source = root / "a.py"
    source.write_text("from pkg import Public\n" + "value = 'padding'\n" * 130 +
                      "def relevant(\n    value: Public,\n) -> Public:\n    return value\n")
    result = read_source(root, "a.py")
    projected = engineering_projection(result)
    assert projected["source_evidence"]["sha256"] == result["sha256"]
    assert projected["context_truncated"] and projected["omitted_ranges"]
    text = json.dumps(projected["source_preview"])
    assert "from pkg import Public" in text and ") -> Public:" in text
    log = "a.ts:4:2 error TS2741: type is missing field\n  note: required by Public\n" + ("building\n" * 500)
    output = engineering_projection({"output": log, "exit_code": 1, "passed": False})
    assert output["exit_code"] == 1 and not output["passed"]
    assert "TS2741" in output["output_diagnostics"][0]["text"]
    assert "required by Public" in output["output_diagnostics"][1]["text"]


def test_checkout_switch_invalidates_parse_metadata_even_with_unchanged_source(tmp_path):
    root = tmp_path.resolve()
    git = root / ".git"
    git.mkdir()
    head = git / "HEAD"
    head.write_text("ref: refs/heads/main\n")
    (root / "a.py").write_text("def target():\n    return 1\n")
    cache = StructuralAnalysis(root)
    assert cache.analyze("a.py", lambda: None)[1] == "parsed"
    assert cache.analyze("a.py", lambda: None)[1] == "hit"
    head.write_text("ref: refs/heads/other\n")
    assert cache.analyze("a.py", lambda: None)[1] == "parsed"


def test_repository_map_stays_in_selected_package(tmp_path):
    root = tmp_path.resolve()
    for path, content in {
        "billing/pyproject.toml": "[project]\nname = 'billing'\n",
        "billing/main.py": "from service import invoice\n",
        "billing/tests/test_main.py": "from main import invoice\n",
        "marketing/main.py": "from private import user_list\n",
    }.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
    result = inspect(root, "repository_map", paths=["billing"], include_relationships=True)
    assert result["package_boundaries"] == ["billing/pyproject.toml"]
    assert result["entry_candidates"] == ["billing/main.py"]
    assert result["test_candidates"] == ["billing/tests/test_main.py"]
    assert {item["file"] for item in result["relationships"]} == {"billing/main.py", "billing/tests/test_main.py"}



def test_diff_projection_preserves_index_versions_and_later_declarations():
    diff = ("diff --git a/first.py b/first.py\nindex 0123456..789abcd 100644\n@@ -1,200 +1,200 @@\n"
            + "+# unchanged example padding for the regression fixture\n" * 160
            + "diff --git a/second.py b/second.py\nindex 1111111..2222222 100644\n@@ -12 +12 @@\n"
              "-def old():\n+def replacement():\n")
    result = engineering_projection({"stdout": diff, "returncode": 0})
    text = " ".join(line["text"] for line in result["stdout_hunks"])
    assert "index 1111111..2222222" in text and "+def replacement():" in text
    assert "b/first.py" in text and "b/second.py" in text
    assert result["stdout_omitted_lines"] and result["returncode"] == 0


def test_scoped_package_map_distinguishes_matching_test_calls_from_names(tmp_path):
    root = tmp_path.resolve()
    for path, content in {
        "billing/pyproject.toml": "[tool.pytest.ini_options]\n",
        "billing/tests/test_total.py": "from billing.service import total\ndef test_total():\n    assert total() == 1\n",
        "billing/tests/test_name_only.py": "def test_total():\n    assert 2 == 2\n",
        "other/tests/test_total.py": "def test_total():\n    assert total() == 3\n",
    }.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
    result = inspect(root, "repository_map", paths=["billing"], test_symbol="total")
    assert result["package_boundaries"] == ["billing/pyproject.toml"]
    assert result["test_candidate_basis"] == "naming"
    assert set(result["test_candidates"]) == {"billing/tests/test_total.py", "billing/tests/test_name_only.py"}
    assert result["test_coverage"] == "syntax_candidates"
    assert {row["file"] for row in result["relationships"]} == {"billing/tests/test_total.py"}
    assert all(row["coverage"] == "syntax_candidate" for row in result["relationships"])
