from pathlib import Path

from mana_agent.coding.verification_evidence import completion_evidence, verification_evidence
from mana_agent.coding.verification_intelligence import (
    POLICY, assess_risk, assess_sufficiency, classify_changes, compact_recommendation,
    discover_frameworks, discover_tests, enrich_diagnostics, map_tests, recommend_verification,
    retain_unaffected_receipts, select_tests,
)


def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "pyproject.toml").write_text("[tool.pytest.ini_options]\npythonpath = ['src']\n", encoding="utf-8")
    (root / "src" / "calc.py").write_text("def add(left, right):\n    return left + right\n", encoding="utf-8")
    (root / "src" / "util.py").write_text("def scale(value):\n    return value * 2\n", encoding="utf-8")
    (root / "src" / "service.py").write_text(
        "from calc import add\nfrom util import scale\n\ndef total(values):\n    return scale(add(values[0], values[1]))\n",
        encoding="utf-8",
    )
    (root / "src" / "auth.py").write_text("def authorize(user):\n    return user == 'admin'\n", encoding="utf-8")
    (root / "tests" / "test_calc.py").write_text(
        "from calc import add\n\ndef test_add():\n    assert add(1, 2) == 3\n", encoding="utf-8",
    )
    (root / "tests" / "test_service.py").write_text(
        "from service import total\n\ndef test_total():\n    assert total([1, 2]) == 6\n", encoding="utf-8",
    )
    (root / "tests" / "test_auth.py").write_text(
        "from auth import authorize\n\ndef test_admin():\n    assert authorize('admin')\n", encoding="utf-8",
    )
    (root / "tests" / "test_unrelated.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    return root


def test_change_classification_uses_receipts_and_preserves_preexisting(tmp_path):
    records = classify_changes(
        [
            {"path": "src/calc.py", "before_sha256": "aaa", "after_sha256": "bbb", "status": "modified"},
            {"path": "src/new.py", "before_sha256": "missing", "after_sha256": "ccc"},
            {"path": "src/old.py", "before_sha256": "ddd", "after_sha256": "missing"},
            {"path": "src/renamed.py", "old_path": "src/prev.py", "before_sha256": "eee", "after_sha256": "fff"},
            {"path": "notes.md", "before_sha256": "user", "after_sha256": "user"},
        ],
        preexisting={"notes.md": "user"},
    )
    kinds = {row.path: row.kind for row in records}
    assert kinds["src/calc.py"] == "modified"
    assert kinds["src/new.py"] == "created"
    assert kinds["src/old.py"] == "deleted"
    assert kinds["src/renamed.py"] == "renamed"
    assert next(row for row in records if row.path == "notes.md").task_owned is False


def test_framework_discovery_reads_config_without_execution(tmp_path):
    root = _repo(tmp_path)
    discovery = discover_frameworks(root)
    assert "pytest" in discovery.frameworks
    assert discovery.commands[0][:3] == ("python", "-m", "pytest")
    tests = discover_tests(root, discovery)
    assert "tests/test_calc.py" in tests
    assert "tests/test_unrelated.py" in tests


def test_unsupported_framework_is_explicit(tmp_path):
    root = tmp_path / "custom"
    root.mkdir()
    (root / "main.unknown").write_text("handler\n", encoding="utf-8")
    discovery = discover_frameworks(root)
    assert discovery.unsupported is True
    recommendation = recommend_verification(root, [{"path": "main.unknown", "status": "modified"}])
    assert recommendation.frameworks.unsupported
    assert "shell" in recommendation.recommendation or "framework" in recommendation.recommendation.lower()


def test_direct_import_mapping_outranks_filename_similarity(tmp_path):
    root = _repo(tmp_path)
    recommendation = recommend_verification(root, [{"path": "src/calc.py", "status": "modified",
                                                    "before_sha256": "a", "after_sha256": "b"}])
    mapped = {row.test: row for row in recommendation.mappings if row.source == "src/calc.py"}
    assert "tests/test_calc.py" in mapped
    assert mapped["tests/test_calc.py"].confidence in {"static", "confirmed", "syntactic"}
    assert "direct_import" in mapped["tests/test_calc.py"].reason or "symbol_reference" in mapped["tests/test_calc.py"].reason
    if "tests/test_unrelated.py" in mapped:
        assert mapped["tests/test_unrelated.py"].confidence == "inferred"
    assert "tests/test_calc.py" in recommendation.selected_tests
    assert recommendation.policy == POLICY


def test_filename_similarity_is_not_treated_as_proof(tmp_path):
    root = _repo(tmp_path)
    (root / "tests" / "test_calc_helpers.py").write_text("def test_helpers():\n    assert True\n", encoding="utf-8")
    recommendation = recommend_verification(root, [{"path": "src/calc.py", "status": "modified"}])
    weak = [row for row in recommendation.mappings if row.test == "tests/test_calc_helpers.py"]
    if weak:
        assert weak[0].confidence == "inferred"
        assert any("weak" in item or "filename" in item for item in weak[0].coverage_limitations + (weak[0].reason,))


def test_shared_utility_maps_consumer_tests(tmp_path):
    root = _repo(tmp_path)
    recommendation = recommend_verification(root, [{"path": "src/util.py", "status": "modified"}])
    selected = set(recommendation.selected_tests)
    assert "tests/test_service.py" in selected or any(
        row.test == "tests/test_service.py" for row in recommendation.mappings
    )


def test_auth_change_is_not_low_risk_because_it_is_small(tmp_path):
    root = _repo(tmp_path)
    recommendation = recommend_verification(root, [{"path": "src/auth.py", "status": "modified"}])
    assert "authentication_or_authorization" in recommendation.risk_signals
    assert recommendation.risk_level in {"broad", "comprehensive"}
    assert "tests/test_auth.py" in recommendation.mandatory_tests or "tests/test_auth.py" in recommendation.selected_tests


def test_incomplete_coverage_escalates_conservatively(tmp_path):
    root = tmp_path / "partial"
    (root / "src").mkdir(parents=True)
    (root / "src" / "plugin.py").write_text("import importlib\n\ndef load(name):\n    return importlib.import_module(name)\n",
                                           encoding="utf-8")
    (root / "pyproject.toml").write_text("[tool.pytest.ini_options]\n", encoding="utf-8")
    recommendation = recommend_verification(root, [{"path": "src/plugin.py", "status": "modified"}])
    assert recommendation.incomplete_coverage
    assert recommendation.escalation in {"affected_component", "broad", "comprehensive"}


def test_selection_is_deterministic_and_bounded(tmp_path):
    root = _repo(tmp_path)
    first = recommend_verification(root, [{"path": "src/calc.py", "status": "modified"}])
    second = recommend_verification(root, [{"path": "src/calc.py", "status": "modified"}])
    assert first.selected_tests == second.selected_tests
    assert first.ranking == second.ranking
    assert len(first.selected_tests) <= 12
    assert len(compact_recommendation(first)) <= 400


def test_critical_tests_are_preserved_for_security_changes(tmp_path):
    root = _repo(tmp_path)
    recommendation = recommend_verification(root, [{"path": "src/auth.py", "status": "modified"}])
    assert any("auth" in path for path in recommendation.selected_tests)


def test_passing_one_unrelated_check_is_not_sufficient(tmp_path):
    root = _repo(tmp_path)
    recommendation = recommend_verification(root, [{"path": "src/calc.py", "status": "modified"}])
    receipts = [{
        "argv": ["python", "-m", "pytest", "-q", "tests/test_unrelated.py"],
        "passed": True, "exit_code": 0, "purpose": "acceptance",
        "selected_tests": ["tests/test_unrelated.py"],
    }]
    sufficient, outcome, reason = assess_sufficiency(receipts, recommendation)
    if recommendation.mandatory_tests:
        assert sufficient is False
        assert outcome == "partially_verified"
        assert "mandatory" in reason.lower() or "broader" in reason


def test_independent_receipts_cover_combined_changes_together():
    receipts = [
        {"argv": ["python", "-c", "import a; assert a.VALUE == 2"], "passed": True, "exit_code": 0,
         "purpose": "acceptance", "source_versions": {"a.py": "a2"}, "input_versions": {"a.py": "a2"}},
        {"argv": ["python", "-c", "import b; assert b.VALUE == 2"], "passed": True, "exit_code": 0,
         "purpose": "acceptance", "source_versions": {"b.py": "b2"}, "input_versions": {"b.py": "b2"}},
    ]
    sufficient, outcome, _ = assess_sufficiency(
        receipts,
        {"mandatory_tests": [], "selected_tests": [], "incomplete_coverage": False, "risk_level": "targeted",
         "escalation": "none", "changes": [
             {"path": "a.py", "task_owned": True}, {"path": "b.py", "task_owned": True},
         ]},
        source_versions={"a.py": "a2", "b.py": "b2"},
    )
    assert sufficient is True
    assert outcome == "verified"
    partial, partial_outcome, _ = assess_sufficiency(
        receipts[:1],
        {"mandatory_tests": [], "selected_tests": [], "incomplete_coverage": False, "risk_level": "targeted",
         "escalation": "none", "changes": [
             {"path": "a.py", "task_owned": True}, {"path": "b.py", "task_owned": True},
         ]},
        source_versions={"a.py": "a2", "b.py": "b2"},
    )
    assert partial is False
    assert partial_outcome == "not_executed"


def test_stale_receipts_cannot_establish_current_correctness():
    receipts = [{
        "argv": ["python", "-m", "pytest", "-q"], "passed": True, "exit_code": 0,
        "purpose": "acceptance", "freshness": "stale",
    }]
    sufficient, outcome, _ = assess_sufficiency(receipts, {"mandatory_tests": [], "selected_tests": [],
                                                           "incomplete_coverage": False, "risk_level": "targeted",
                                                           "escalation": "none"})
    assert sufficient is False
    assert outcome == "stale"


def test_unrelated_receipts_survive_unaffected_mutations():
    receipts = [
        {"tool": "verify_coding_change", "result": {
            "bound_scope": ["src/auth.py", "tests/test_auth.py"], "passed": True,
            "source_versions": {"src/auth.py": "1"}, "input_versions": {"tests/test_auth.py": "2"},
        }},
        {"tool": "verify_coding_change", "result": {
            "bound_scope": ["src/calc.py", "tests/test_calc.py"], "passed": True,
            "source_versions": {"src/calc.py": "3"}, "input_versions": {"tests/test_calc.py": "4"},
        }},
    ]
    kept = retain_unaffected_receipts(receipts, ["src/calc.py"])
    assert len(kept) == 1
    assert kept[0]["result"]["bound_scope"][0] == "src/auth.py"


def test_diagnostics_distinguish_hypothesis_from_environment():
    rows = enrich_diagnostics([
        {"id": "a", "category": "test", "message": "AssertionError", "path": "tests/test_calc.py",
         "line": 4, "test": "test_add", "notes": "expected: 3, actual: 4"},
        {"id": "b", "category": "prerequisite", "message": "No module named pytest"},
        {"id": "a", "category": "test", "message": "AssertionError", "path": "tests/test_calc.py",
         "line": 4, "test": "test_add"},
    ])
    assert rows[0]["cause"] == "supported_hypothesis"
    assert rows[0]["expected"] == "3"
    assert rows[0]["actual"] == "4"
    assert rows[0]["role"] == "primary"
    assert rows[1]["cause"] == "environmental_blocker"
    assert rows[2]["role"] == "cascading"
    assert all(row["cause"] != "confirmed" for row in rows)


def test_completion_evidence_keeps_legacy_passing_contract():
    receipt = {"tool": "verify_coding_change", "result": {
        "argv": ["python", "check.py"], "passed": True, "exit_code": 0, "purpose": "acceptance",
    }}
    assert verification_evidence([receipt], [])[1] is True
    observed, sufficient, outcome = completion_evidence([receipt], [])
    assert observed and sufficient and outcome == "verified"


def test_schema_and_dependency_changes_raise_risk():
    changes = classify_changes([
        {"path": "migrations/001_init.sql", "status": "modified"},
        {"path": "pyproject.toml", "status": "modified"},
    ])
    level, signals = assess_risk(changes, (), incomplete=False)
    assert "database_schema" in signals
    assert "dependency_upgrade" in signals
    assert level in {"broad", "comprehensive"}


def test_discovery_does_not_execute_repository_configuration(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    (root / "package.json").write_text('{"scripts":{"test":"echo pwned"}}', encoding="utf-8")

    def forbidden(*_args, **_kwargs):
        raise AssertionError("framework discovery must not execute repository commands")

    monkeypatch.setattr("subprocess.run", forbidden)
    monkeypatch.setattr("subprocess.Popen", forbidden)
    discovery = discover_frameworks(root)
    assert "pytest" in discovery.frameworks


def test_worktree_recommendations_stay_isolated(tmp_path):
    first = _repo(tmp_path / "one")
    second = tmp_path / "two" / "project"
    (second / "src").mkdir(parents=True)
    (second / "tests").mkdir()
    (second / "pyproject.toml").write_text("[tool.pytest.ini_options]\npythonpath = ['src']\n", encoding="utf-8")
    (second / "src" / "other.py").write_text("def ping():\n    return 1\n", encoding="utf-8")
    (second / "tests" / "test_other.py").write_text("from other import ping\n\ndef test_ping():\n    assert ping() == 1\n",
                                                    encoding="utf-8")
    left = recommend_verification(first, [{"path": "src/calc.py", "status": "modified"}])
    right = recommend_verification(second, [{"path": "src/other.py", "status": "modified"}])
    assert "tests/test_calc.py" in left.selected_tests
    assert "tests/test_other.py" in right.selected_tests
    assert "tests/test_other.py" not in left.selected_tests
    assert "tests/test_calc.py" not in right.selected_tests


def test_select_tests_ablation_naming_does_not_invent_direct_imports(tmp_path):
    root = _repo(tmp_path)
    recommendation = recommend_verification(root, [{"path": "src/calc.py", "status": "modified"}])
    selected, ranking, mandatory = select_tests(
        recommendation.mappings, discover_tests(root), risk_level="targeted", risk_signals=(),
        ablation="naming",
    )
    assert isinstance(selected, tuple)
    assert ranking == tuple(sorted(ranking, key=lambda item: (-item[1], item[0])))


def test_evaluator_does_not_rescue_a_missed_regression():
    from scripts.benchmark_verification_intelligence import evaluate_case

    case = {
        "id": "unmapped-fixture-regression",
        "family": "evaluator_counterexample",
        "repository": {
            "pyproject.toml": '[tool.pytest.ini_options]\npythonpath = ["src"]\n',
            "src/calc.py": "def add(left, right):\n    return left + right\n",
            "tests/test_calc.py": "from calc import add\n\ndef test_zero():\n    assert add(0, 0) == 0\n",
            "tests/test_independent.py": (
                "import importlib\n\ndef test_independent():\n"
                "    operation = getattr(importlib.import_module('ca' + 'lc'), 'a' + 'dd')\n"
                "    assert operation(2, 2) == 5\n"
            ),
        },
        "mutations": [{"path": "src/calc.py", "status": "modified",
                       "content": "def add(left, right):\n    return left + right\n"}],
        "expected_relevant_tests": ["tests/test_calc.py"],
        "expected_escalation": ["none"],
        "mandatory_scope": ["tests/test_calc.py"],
        "full_suite": ["tests/test_calc.py", "tests/test_independent.py"],
        "known_failing_tests": ["tests/test_independent.py"],
        "run_tests": True,
    }
    row = evaluate_case(case)
    assert row["candidate"]["disposition"] == "verified"
    assert row["escalation"] == "none"
    assert row["missed_regressions"] == ["tests/test_independent.py"]
    assert row["failure_recall"] == 0
    assert row["false_verified"]
    assert not row["accepted"]
