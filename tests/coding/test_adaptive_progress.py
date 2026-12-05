import pytest

from mana_agent.coding.adaptive_progress import AdaptiveProgress, action_identity, recovery_feedback
from mana_agent.coding.models import ISOLATED_CHECK_TOOL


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
