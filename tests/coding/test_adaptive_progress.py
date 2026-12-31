import pytest

from mana_agent.coding.adaptive_progress import AdaptiveProgress, action_identity, recovery_feedback
from mana_agent.coding.models import ISOLATED_CHECK_TOOL


def test_semantic_progress_replay_uses_pinned_adaptive_import(monkeypatch):
    import hashlib
    from types import SimpleNamespace

    from mana_agent.coding import adaptive
    from scripts import benchmark_semantic_progress as benchmark

    legacy_policy = b"""from mana_agent.coding.adaptive import EVIDENCE_NEED, REPOSITORY_EVIDENCE_TOOLS

class AdaptiveProgress:
    identity_field = EVIDENCE_NEED
    source_tools = REPOSITORY_EVIDENCE_TOOLS
"""
    legacy_adaptive = b'EVIDENCE_NEED = "evidence_need"\nREPOSITORY_EVIDENCE_TOOLS = frozenset({"read_file"})\n'
    revision = benchmark.BASELINE
    sources = {
        f"{revision}:src/mana_agent/coding/adaptive.py": legacy_adaptive,
        f"{revision}:{benchmark.POLICY_PATH}": legacy_policy,
    }

    def read_pinned_source(argv, *, cwd):
        assert argv[:2] == ["git", "show"] and cwd == benchmark.ROOT
        return sources[argv[2]]

    monkeypatch.setattr(benchmark, "subprocess", SimpleNamespace(check_output=read_pinned_source))
    monkeypatch.setattr(adaptive, "EVIDENCE_NEED", "candidate-only", raising=False)
    live_tools = adaptive.REPOSITORY_EVIDENCE_TOOLS

    legacy, digest = benchmark.baseline_progress()

    assert legacy.identity_field == "evidence_need"
    assert legacy.source_tools == frozenset({"read_file"})
    assert digest == hashlib.sha256(legacy_policy).hexdigest()
    assert adaptive.EVIDENCE_NEED == "candidate-only"
    assert adaptive.REPOSITORY_EVIDENCE_TOOLS is live_tools


def test_realtime_recovery_renews_guidance_without_exhausting_valid_actions():
    progress = AdaptiveProgress()
    for cycle in range(4):
        assert progress.advance(False, 1, continue_after_recovery=True) == "replan"
        assert progress.recovery_attempt == cycle + 1
        assert progress.recovering and not progress.exhausted
    assert progress.advance(True, 1, continue_after_recovery=True) is None
    assert not progress.recovering


def test_recovery_restores_task_context_from_a_legacy_checkpoint():
    progress = AdaptiveProgress(binding="attempt-scope", relevant_paths=["app.py"])
    assert progress.advance(False, 1, continue_after_recovery=True) == "replan"
    saved = {**progress.checkpoint(), "recovery_observations": {"prior-read": {"call_id": "prior-read"}}}

    restored = AdaptiveProgress.restore(saved, binding="attempt-scope")

    assert restored.recovering
    assert restored.relevant_paths == ["app.py"]
    assert "recovery_observations" not in restored.checkpoint()


def test_artifact_scope_mismatch_guides_a_new_selection_without_credit():
    result = {"ok": False, "error_code": "ARTIFACT_SCOPE_MISMATCH"}
    category, guidance = recovery_feedback("context_read_artifact", result)
    assert category == "artifact_scope_mismatch"
    assert "path" in guidance and "Omit the rejected artifact" in guidance
    assessment = AdaptiveProgress().assess("context_read_artifact", {"path": "app.py"}, result,
                                           goal="Fix app.py", targets={"app.py"})
    assert assessment.ineffective and not assessment.meaningful


def test_new_irrelevant_files_do_not_extend_recovery_and_relevant_source_can():
    progress = AdaptiveProgress()

    def read(path, sha):
        return progress.observe("read_file", {"path": path}, {
            "ok": True, "source_evidence": {"path": path, "sha256": sha},
        }, goal="Fix the response from handler.py", targets=set())

    assert not read("unrelated.py", "first")
    assert progress.advance(False, 1) == "replan"
    saved = AdaptiveProgress.restore(progress.checkpoint())
    assert saved.advance(False, 1) == "exhausted"

    assert read("handler.py", "first")
    assert progress.advance(True, 1) is None
    assert not progress.recovering
    assert not read("handler.py", "first")
    assert read("handler.py", "new-version")
    assert not progress.observe("apply_patch", {}, {
        "ok": True, "mutations": [{"path": "unrelated.py", "before_sha256": "old", "after_sha256": "new"}],
    }, goal="Fix the response from handler.py", targets=set())


def test_edit_ready_source_does_not_suppress_other_relevant_observations(tmp_path):
    from mana_agent.repository_evidence.observations import read_source

    source = tmp_path / "handler.py"
    source.write_text("first = 1\nsecond = 2\nthird = 3\n")
    progress = AdaptiveProgress(binding="handler-assignment")
    targets = {"handler.py"}
    args = {"path": "handler.py"}
    first = read_source(tmp_path, "handler.py", start_line=1, end_line=1)
    scope = {"goal": "Fix handler.py", "targets": targets}
    assert progress.assess("read_file", {**args, "start_line": 1}, first, **scope).meaningful
    progress.observe_source_context("read_file", first, targets=targets)
    assert progress.actionable_source(tmp_path)
    extra = read_source(tmp_path, "handler.py", start_line=2, end_line=2)
    assert progress.assess("read_file", {**args, "start_line": 2}, extra, **scope).meaningful
    assert progress.assess("read_file", {**args, "start_line": 2}, extra, **scope).ineffective
    focused = read_source(tmp_path, "handler.py", start_line=3, end_line=3)
    needed = progress.assess("read_file", {**args, "start_line": 3}, focused, **scope)
    assert needed.meaningful
    dependency = tmp_path / "dependency.py"
    dependency.write_text("expected = 3\n")
    new_source = read_source(tmp_path, "dependency.py")
    unrelated = progress.assess("read_file", {"path": "dependency.py"}, new_source, **scope)
    assert unrelated.ineffective and not unrelated.meaningful
    hypothesis = progress.assess("read_file", {"path": "dependency.py"}, new_source,
                                 goal=scope["goal"], targets=targets | {"dependency.py"})
    assert hypothesis.meaningful
    resumed = AdaptiveProgress.restore(progress.checkpoint(), binding="handler-assignment")
    assert resumed.actionable_source(tmp_path)
    source.write_text("external edit\n")
    assert not resumed.actionable_source(tmp_path)


@pytest.mark.parametrize("tool", ["read_file", "read_symbol", "batch_read_files", "repo_batch_read",
                                  "investigate_repository", "context_read_artifact", "retrieve_repository_evidence"])
def test_current_exact_source_has_the_same_readiness_across_receipts(tmp_path, tool):
    from mana_agent.repository_evidence.observations import read_source

    (tmp_path / "app.py").write_text("first = 1\nsecond = 2\n")
    current = read_source(tmp_path, "app.py", start_line=2, end_line=2)
    if tool == "investigate_repository":
        receipt = {"ok": True, "observations": [{"tool": "read_file", "result": current}]}
    elif tool in {"batch_read_files", "repo_batch_read", "retrieve_repository_evidence"}:
        receipt = {"ok": True, "files": [current]}
    else:
        receipt = current
    progress = AdaptiveProgress()
    progress.observe_source_context(tool, receipt, targets={"app.py"})
    assert progress.actionable_source(tmp_path)
    assert progress.edit_ranges == {"app.py": [[2, 2]]}
    restored = AdaptiveProgress.restore(progress.checkpoint())
    assert restored.edit_ranges == progress.edit_ranges
    assert not restored.actionable_source(tmp_path, scope=("other.py",))


@pytest.mark.parametrize("change", ["preview", "truncated", "historical", "missing-revision", "failed"])
def test_nested_excerpts_and_unqualified_results_cannot_establish_readiness(tmp_path, change):
    from mana_agent.repository_evidence.observations import read_source

    (tmp_path / "app.py").write_text("value = 1\n")
    row = read_source(tmp_path, "app.py")
    if change == "preview":
        row["preview"] = row.pop("content")
    elif change == "truncated":
        row["truncated"] = True
    elif change == "historical":
        row["freshness"] = "historical"
    elif change == "missing-revision":
        row.pop("source_revision")
    else:
        row["ok"] = False
    progress = AdaptiveProgress()
    progress.observe_source_context("investigate_repository", {
        "ok": True, "observations": [{"tool": "read_file", "result": row}],
    }, targets={"app.py"})
    assert not progress.actionable_source(tmp_path)


def test_fresh_parallel_ranges_and_scoped_absence_preserve_an_engineering_stall(tmp_path):
    from mana_agent.repository_evidence.observations import read_source

    (tmp_path / "app.py").write_text("config = 1\n" * 15)
    progress = AdaptiveProgress()
    scope = {"goal": "Fix app.py", "targets": {"app.py"}}
    for turn in range(1, 7):
        observations = []
        for line in (2 * turn - 1, 2 * turn):
            result = read_source(tmp_path, "app.py", start_line=line, end_line=line)
            observations.append(progress.assess("read_file", {"path": "app.py", "start_line": line}, result, **scope))
            progress.observe_source_context("read_file", result, targets=scope["targets"])
        assert all(row.meaningful for row in observations)
        progress.advance_engineering(observations, 2, inspecting=True, target_located=turn == 1, outcome=())
    assert progress.recovering
    assert progress.decision_counts == {"settled": 6, "inspection": 6, "information": 6, "target_readiness": 1}
    assert progress.edit_ranges == {"app.py": [[1, 12]]}
    restored = AdaptiveProgress.restore(progress.checkpoint())
    for query in ("missing_one", "missing_two"):
        absence = restored.assess("repo_search", {"query": query, "paths": ["app.py"]},
                                  {"ok": True, "search_status": "no_matches"}, **scope)
        assert absence.meaningful
        restored.advance_engineering([absence], 2, inspecting=True, target_located=False, outcome=())
    assert absence.repetition == ("repeated_absence_in_same_scope",)
    inconclusive = restored.assess("read_file", {"path": "other.py"}, {"ok": True}, **scope)
    restored.advance_engineering([inconclusive], 2, inspecting=True, target_located=False, outcome=())
    assert restored.recovering and restored.decisions_without_outcome == 9
    assert restored.advance_engineering([absence], 2, inspecting=False, target_located=False,
                                        outcome={"diagnostic"}) is None
    assert not restored.recovering and restored.decisions_without_outcome == 0


@pytest.mark.parametrize("name", ["repo_batch_search", "batch_search_files"])
def test_batch_search_scores_the_returned_member_against_its_selected_scope(name):
    progress = AdaptiveProgress(edit_sources={"app.py": [0, 0, 0, 0, 0]})
    scope = {"goal": "Fix app.py", "targets": {"app.py"}}
    limits = {"patterns": [{"query": "wrong", "paths": ["unrelated.py"]},
                           {"query": "expected", "paths": ["dependency.py"]}]}
    # A partial projection kept the second row. Its index still identifies
    # the model's selected query, even though it is the first returned row.
    row = {"index": 1, "ok": True, "search_status": "matches",
           "matches": [{"file": "dependency.py", "line": 4, "text": "expected = 3"}]}
    result = {"ok": False, "results": [row]}
    assert not progress.assess(name, limits, result, **scope).meaningful
    scope["targets"] = {"app.py", "dependency.py"}
    assert progress.assess(name, limits, result, **scope).meaningful
    repeat = {"ok": True, "results": [{**row, "duration_ms": 912}]}
    assert progress.assess(name, limits, repeat, **scope).ineffective


def test_scoped_finding_only_advances_if_followed_by_the_relevant_observation():
    progress = AdaptiveProgress()
    goal = "Locate the TOKEN_OLD setting and update its value"
    matches = {"ok": True, "matches": [{"file": "config/settings.py", "line": 2}]}
    assert not progress.observe("repo_search", {"query": "TOKEN_OLD"}, matches, goal=goal, targets=set())
    assert progress.observe("read_file", {"path": "config/settings.py"}, {
        "ok": True, "source_evidence": {"path": "config/settings.py", "sha256": "current"},
    }, goal=goal, targets=set())


def test_failed_diagnostic_and_real_mutation_advance_without_counting_noise_or_reverts():
    progress = AdaptiveProgress()
    argv = {"argv": ["python", "check.py"]}

    def verify(diagnostic, receipt):
        return progress.observe(ISOLATED_CHECK_TOOL, argv, {
            "ok": False, "passed": False, "exit_code": 1, "output": diagnostic,
            "verification_progress_digest": receipt,
        }, goal="Repair the check", targets=set())

    assert verify("app.py:7: SyntaxError after 10ms", "one")
    assert not verify("app.py:9: SyntaxError after 20ms", "two")
    assert verify("app.py:7: AssertionError", "three")
    assert verify("app.py:7: AssertionError: expected 1, observed 0", "four")
    assert verify("app.py:7: AssertionError: expected 1, observed 2", "five")

    def edit(before, after):
        return progress.observe("apply_patch", {}, {
            "ok": True, "mutations": [{"path": "app.py", "before_sha256": before, "after_sha256": after}],
        }, goal="Repair the check", targets={"app.py"})

    assert edit("original", "repair")
    assert not edit("repair", "original")
    assert not edit("original", "repair")


def test_correction_identity_distinguishes_targets_and_changes_with_source():
    progress = AdaptiveProgress()
    alpha = [("read_file", {"path": "a.py"})]
    beta = [("read_file", {"path": "b.py"})]
    key = progress.correction_key("INVALID_ARGUMENTS", alpha)
    assert key != progress.correction_key("INVALID_ARGUMENTS", beta)
    progress.versions["a.py"] = ["new-digest"]
    assert key != progress.correction_key("INVALID_ARGUMENTS", alpha)
    search = {"query": "value", "paths": ["src"]}
    assert action_identity("repo_search", search) == action_identity(
        "batch_search_files", {"patterns": [{**search, "limit": 17, "context": 2}]}
    )


def test_recovery_classifies_negative_results_from_observed_codes():
    assert recovery_feedback("repo_search", {"search_status": "invalid_pattern"})[0] == "invalid_search"
    assert recovery_feedback("repo_search", {"search_status": "no_matches"})[0] == "no_matches"
    assert recovery_feedback("read_file", {"error_code": "file_not_found"})[0] == "file_not_found"
    assert recovery_feedback("apply_patch", {"error_code": "patch_context_not_found"})[0] == "patch_context_mismatch"
    assert recovery_feedback("read_file", {"error_code": "SANDBOX_VIOLATION"})[0] == "permission_denied"
    assert recovery_feedback(ISOLATED_CHECK_TOOL, {"passed": False, "output": "AssertionError"})[0] == "test_failed"


def test_context_recovery_preserves_accepted_prefix_and_tool_call_identity():
    import json

    from mana_agent.coding.adaptive import compact_adaptive_history
    from mana_agent.llm.messages import ToolResultMessage

    content = json.dumps({"ok": True, "content": "source line\n" * 1600,
        "start_line": 1, "end_line": 1600, "source_evidence": {"path": "app.py", "sha256": "digest"},
        "repository_evidence_refs": [{"evidence_id": "id", "revision": 1}]})
    prior = ToolResultMessage(content=content, tool_call_id="accepted")
    suffix = ToolResultMessage(content=content, tool_call_id="pending")
    prefix, trimmed = compact_adaptive_history([prior, suffix], {"message_count": 1})

    assert prefix is prior
    assert trimmed.tool_call_id == "pending"
    result = json.loads(trimmed.content)
    assert len(trimmed.content) < len(suffix.content) and result["truncated"]
    assert result["source_evidence"]["sha256"] == "digest"
    assert result["repository_evidence_refs"] == [{"evidence_id": "id", "revision": 1}]



def test_advanced_shell_search_is_confined_to_explicit_eligible_source(tmp_path):
    from mana_agent.coding.adaptive import validate_advanced_inspection

    (tmp_path / "source.py").write_text("first\nsecond\n")
    (tmp_path / ".env").write_text("protected\n")
    argv = ["rg", "--multiline", "-e", "first\nsecond", "--", "source.py"]
    assert validate_advanced_inspection(argv, tmp_path.resolve(), tmp_path.resolve()) == [
        "rg", "--no-config", *argv[1:],
    ]
    for invalid in (
        [*argv[:-1], ".env"],
        [*argv[:-1], "../source.py"],
        [*argv[:-1], "."],
        ["rg", "--pre", "python", *argv[1:]],
        ["rg", "first"],
    ):
        with pytest.raises(ValueError):
            validate_advanced_inspection(invalid, tmp_path.resolve(), tmp_path.resolve())


def test_semantic_ranges_recovery_and_workspace_checkpoint():
    import json

    from mana_agent.coding.adaptive_progress import ProgressKind

    goal = "بررسی احراز در auth.py"
    progress = AdaptiveProgress(binding="workspace-a")

    def read(first, last, *, stale=False):
        return progress.assess("read_file", {"path": "auth.py", "start_line": first, "end_line": last}, {
            "ok": not stale, "stale": stale,
            "source_evidence": {"path": "auth.py", "sha256": "a" * 64, "start_line": first, "end_line": last},
        }, goal=goal, targets=set())

    assert read(1, 6).classification == ProgressKind.INVESTIGATION_PROGRESS
    assert read(2, 6).classification == ProgressKind.REPETITIVE_ACTION
    assert read(5, 8).classification == ProgressKind.INVESTIGATION_PROGRESS
    assert read(9, 12, stale=True).classification == ProgressKind.INSUFFICIENT_EVIDENCE
    assert read(9, 12).classification == ProgressKind.RECOVERY_PROGRESS

    checkpoint = json.loads(json.dumps(progress.checkpoint()))
    progress = AdaptiveProgress.restore(checkpoint, binding="workspace-a")
    assert read(1, 12).classification == ProgressKind.REPETITIVE_ACTION
    progress = AdaptiveProgress.restore(checkpoint, binding="workspace-b")
    assert read(1, 12).classification == ProgressKind.INVESTIGATION_PROGRESS


def test_progress_window_holds_external_wait_and_tracks_state_aware_cycle():
    from mana_agent.coding.adaptive_progress import ProgressKind

    progress = AdaptiveProgress()
    args = {"path": "app.py"}

    def observation(path, revision):
        return progress.assess("read_file", {"path": path}, {
            "ok": True, "source_evidence": {"path": path, "sha256": revision, "start_line": 1, "end_line": 3},
        }, goal="Fix app.py and caller.py", targets=set())

    assert observation("app.py", "a").meaningful
    assert observation("caller.py", "b").meaningful
    assert progress.advance([observation("app.py", "a")], 1) == "replan"
    waiting = progress.assess("read_file", args, {"permission_required": True}, goal="Fix app.py and caller.py", targets=set())
    assert waiting.classification == ProgressKind.EXTERNAL_BLOCKER
    for _ in range(4):
        assert progress.advance([waiting], 1) is None
    for path, revision in [("app.py", "a"), ("caller.py", "b"), ("app.py", "a")]:
        repeated = observation(path, revision)
        assert repeated.classification == ProgressKind.REPETITIVE_ACTION
    cycle = observation("caller.py", "b")
    assert "multi_action_cycle" in cycle.repetition
    assert cycle.recovery == "change_investigation_strategy"
    progress.invalidate(["app.py"])
    fresh = observation("app.py", "c")
    assert fresh.meaningful
    assert progress.advance([fresh], 1) is None


def test_v1_migration_keeps_source_versions_without_reusing_an_unqualified_stop():
    old = {"version": 1, "cycles": 20, "recovering": True, "recovery_cycles": 20,
           "versions": {"app.py": ["a"]}, "renewal_credit": True, "diagnostic_topics": ["private text"]}
    progress = AdaptiveProgress.restore(old, binding="active")
    assert progress.versions == {"app.py": ["a"]}
    assert not progress.exhausted
    assert not progress.recovering
    assert "private text" not in str(progress.checkpoint())
    assert "renewal_credit" not in progress.checkpoint()


def test_range_and_diagnostic_history_remain_bounded():
    import json

    from mana_agent.coding.adaptive_progress import CHECKPOINT_BYTES

    progress = AdaptiveProgress()
    paths = {f"src/{index:03d}_{'a' * 180}.py" for index in range(310)}
    for path in sorted(paths):
        progress.assess("read_file", {"path": path}, {"ok": True, "source_evidence": {
            "path": path, "sha256": "1" * 64, "start_line": 1, "end_line": 2,
        }}, goal="Inspect listed files", targets=paths)
    checkpoint = progress.checkpoint()
    assert len(checkpoint["versions"]) <= 256
    assert len(checkpoint["recent"]) == 32
    assert len(json.dumps(checkpoint, ensure_ascii=False).encode()) <= CHECKPOINT_BYTES
