
import pytest

from mana_agent.coding.verification_diagnostics import command_observation, describe_output
from mana_agent.coding.verification_evidence import compare_check, qualifies_for_completion


@pytest.mark.parametrize(("argv", "output", "path", "code"), [
    (("npx", "tsc"), "src/f.ts(8,5): error TS2322: Unexpected type", "src/f.ts", "TS2322"),
    (("go", "test"), "./handler.go:7:2: undefined: handler", "./handler.go", ""),
    (("cargo", "check"), "error[E0308]: mismatched types\n --> src/lib.rs:4:9\n  | expected bool", "src/lib.rs", "E0308"),
    (("cc",), "main.c:2:7: fatal error: missing.h: No such file", "main.c", ""),
    (("mvn", "test"), "[ERROR] /src/Main.java:[8,2] cannot find symbol", "/src/Main.java", ""),
    (("php",), "PHP Fatal error: bad operand in src/index.php on line 11", "src/index.php", ""),
    (("eslint",), '[{"filePath":"app.js","messages":[{"line":8,"column":1,"severity":2,"ruleId":"no-undef","message":"missing"}]}]',
     "app.js", "no-undef"),
])
def test_diagnostic_locations(argv, output, path, code):
    result = describe_output(argv, output, passed=False, exit_code=1)
    diagnostic = result["diagnostics"][0]
    assert diagnostic["path"] == path and diagnostic["line"] > 0
    assert diagnostic.get("code", "") == code
    assert diagnostic["cause"] in {"unresolved", "supported_hypothesis", "environmental_blocker"}


def test_redacted_large_output_retains_early_assertion_and_artifact():
    saved = []

    class Operation:
        protected = ("fixture-only-sensitive-value",)
        references = {}

        def retain(self, channel, output):
            saved.append(output)
            self.references.setdefault(channel, []).append({"reference": "sha256:fixture", "length": len(output)})

    output = ('Traceback (most recent call last):\n  File "tests/test_api.py", line 4, in test_api\n'
              '    assert actual == expected\nAssertionError: expected ready, received waiting\n'
              'E    + expected: ready\nE    - actual: waiting\nfixture-only-sensitive-value\n' + 'build line\n' * 8_000)
    result = command_observation(("python", "-m", "pytest"), output, passed=False, exit_code=1, operation=Operation())
    assert "expected ready, received waiting" in result["diagnostics"][0]["message"]
    assert result["diagnostics"][0]["path"] == "tests/test_api.py"
    assert "actual: waiting" in result["diagnostics"][0]["notes"]
    assert "AssertionError" not in result["output"] and result["preview_truncated"]
    assert not result["capture_truncated"]
    assert result["output_artifact_ref"] == "sha256:fixture"
    assert "fixture-only-sensitive-value" not in saved[0] and saved[0].endswith("build line\n" * 8_000)


def test_prerequisite_and_generic_failure_have_distinct_classifications():
    unavailable = describe_output(("missing",), "command not found: missing", passed=False, exit_code=127)
    generic = describe_output(("app-check",), "unexpected fixture condition", passed=False, exit_code=2)
    assert unavailable["diagnostics"][0]["category"] == "prerequisite"
    assert generic["diagnostics"][0]["message"] == "unexpected fixture condition"


@pytest.mark.parametrize("line", ["================ 2 skipped in 0.01s ================", "No tests found", "0 passed, 3 deselected"])
def test_success_status_without_exercised_tests_is_inconclusive(line):
    result = describe_output(("pytest",), line, passed=True, exit_code=0)
    assert not result["verification_available"]
    assert not qualifies_for_completion({"argv": ["pytest"], "passed": True, "exit_code": 0, **result})


def test_completion_and_regression_comparisons_require_observed_results():
    baseline = {"argv": ["pytest", "tests/test_app.py"], "passed": True, "exit_code": 0,
                "purpose": "baseline", "source_versions": {}, "operation_id": "original"}
    assert not qualifies_for_completion(baseline)
    assert not qualifies_for_completion({**baseline, "purpose": "acceptance", "argv": ["echo", "passed"]})
    assert not qualifies_for_completion({**baseline, "purpose": "acceptance", "argv": ["./app", "help"]})
    assert qualifies_for_completion({**baseline, "purpose": "acceptance"})
    failure = {**baseline, "passed": False, "exit_code": 1, "source_versions": {"app.py": "changed"}}
    assert compare_check(failure, [baseline])["status"] == "failure_after_pass"
    assert compare_check({**failure, "source_versions": {}}, [baseline])["status"] == "inconsistent_on_observed_sources"
    assert compare_check({**failure, "exit_code": 127}, [baseline]) is None


def test_provider_schema_projection_keeps_constraints_and_property_names():
    from mana_agent.coding.adaptive import compact_tool_schema

    original = {"title": "Tool", "type": "object", "required": ["title"], "additionalProperties": False,
                "properties": {"title": {"title": "Field", "type": "string", "enum": ["value"]}}}
    assert compact_tool_schema(original) == {
        "type": "object", "required": ["title"], "additionalProperties": False,
        "properties": {"title": {"type": "string", "enum": ["value"]}},
    }
    assert original["properties"]["title"]["title"] == "Field"


def test_verbose_pytest_captures_complete_comparable_inventory():
    from mana_agent.coding.verification_diagnostics import command_observation

    argv = ["pytest", "-v", "tests/test_app.py"]
    rows = [f"tests/test_app.py::test_{index} {'FAILED' if index < 8 else 'PASSED'} [10%]"
            for index in range(10)]
    output = "\n".join([*rows, "===== 8 failed, 2 passed in 0.42s ====="])
    structured = command_observation(argv, output, passed=False, exit_code=1)
    assert len(structured["diagnostics"]) <= 5
    assert len(structured["failure_coverage"]["failed"]) == 8
    assert structured["failure_coverage"]["count"] == 10

    truncated = command_observation(argv, output, passed=False, exit_code=1, capture_truncated=True)
    assert "failure_coverage" not in truncated
    incomplete = command_observation(argv, "\n".join(rows[:2] + [
        "stopping after 2 failures", "===== 2 failed in 0.02s =====",
    ]), passed=False, exit_code=1)
    assert "failure_coverage" not in incomplete


@pytest.mark.parametrize("case", ["passing", "skipped", "filtered", "truncated", "missing_row", "unhandled_error"])
def test_vitest_default_report_requires_complete_unfiltered_file_coverage(case):
    from mana_agent.coding.verification_intelligence import verification_assessment

    argv = ["pnpm", "exec", "vitest", "run", "tests/providers.test.ts"]
    if case == "filtered":
        argv += ["-t", "catalog"]
    row = " \x1b[32m✓\x1b[0m tests/providers.test.ts (2 tests) 5ms"
    totals = "      Tests  2 passed (2)"
    if case == "skipped":
        row = row.replace("2 tests", "2 tests | 1 skipped")
        totals = "      Tests  1 passed | 1 skipped (2)"
    output = "\n".join([
        " RUN  v3.2.7 /repository/apps/api",
        row if case != "missing_row" else "",
        " Test Files  1 passed (1)",
        totals,
        "     Errors  1 error" if case == "unhandled_error" else "",
    ])
    report = command_observation(argv, output, passed=True, exit_code=0, cwd="apps/api",
                                 capture_truncated=case == "truncated")
    required = "apps/api/tests/providers.test.ts"
    receipt = {"argv": argv, "cwd": "apps/api", "passed": True, "exit_code": 0,
               "input_versions": {required: "test-source"}, **report}
    assessment = verification_assessment([receipt], {"mandatory_tests": [required]})
    assert assessment["sufficient"] is (case == "passing")
    assert assessment["verified_scope"] == ([required] if case == "passing" else [])
    if case == "skipped":
        assert assessment["passed_tests"] == assessment["skipped_tests"] == [required]


def test_comparable_failures_use_coverage_and_keep_locations():
    from mana_agent.coding.adaptive_progress import AdaptiveProgress, ProgressKind
    from mana_agent.coding.models import ISOLATED_CHECK_TOOL
    from mana_agent.coding.verification_diagnostics import VerificationDiagnostic

    progress = AdaptiveProgress()
    selection = {"argv": ["pytest", "-v", "tests/test_app.py"]}

    def assess(version, failed, *, inventory="complete-inventory", environment="fixture-venv"):
        return progress.assess(ISOLATED_CHECK_TOOL, selection, {
            "ok": False, "passed": False, "exit_code": 1, "verification_progress_digest": version,
            "command_identity": "same-command", "environment_identity": environment,
            "source_versions": {"app.py": version},
            "failure_coverage": {"count": 8, "inventory": inventory, "failed": failed},
            "diagnostics": [{"id": test} for test in failed],
        }, goal="Repair app.py", targets={"app.py"})

    assert assess("v1", ["a", "b", "c"]).classification == ProgressKind.DIAGNOSTIC_PROGRESS
    reduction = assess("v2", ["a", "b"])
    assert reduction.reason == "fewer_comparable_failures"
    assert reduction.receipt_credit
    regression = assess("v3", ["a", "c", "d"])
    assert regression.classification == ProgressKind.REGRESSION
    assert not regression.receipt_credit
    assert assess("v4", ["a"], inventory="different-tests").classification == ProgressKind.INSUFFICIENT_EVIDENCE
    assert assess("v5", ["d"], environment="different-environment").classification == ProgressKind.INSUFFICIENT_EVIDENCE
    before = VerificationDiagnostic("diagnostic", "Failed at 1ms at 0xaaaa", "pytest", path="app.py", line=8).observation()
    after = VerificationDiagnostic("diagnostic", "Failed at 9 ms at 0xbbbb", "pytest", path="app.py", line=10).observation()
    assert before["id"] == after["id"]
    assert before["line"] == 8 and after["line"] == 10
