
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
    assert diagnostic["cause"] == "unconfirmed"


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
