"""Bounded, observed command diagnostics for the native coding loop."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import PurePosixPath

from mana_agent.human_inbox.models import canonical_digest
from mana_agent.chat.activity import safe_text
from mana_agent.utils.redaction import redact_json_line

_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_LOCATION = re.compile(
    r"^\s*(?:\[ERROR\]\s+)?(?P<path>.+?\.[\w+]+)"
    r"(?:\((?P<tsline>\d+),(?P<tscol>\d+)\)|:\[(?P<jline>\d+),(?P<jcol>\d+)\]"
    r"|:(?P<line>\d+)(?::(?P<col>\d+))?):?\s+(?P<message>.+)$"
)
_SEVERITY = re.compile(r"^(?:fatal )?(error|warning|note)(?:\[([\w-]+)\]|\s+([A-Z]+\d+))?\s*:\s*(.+)", re.I)
_TEST = re.compile(r"^(?:FAILED\s+(\S+)|--- FAIL:\s+(\S+)|FAIL\s+(.+)|[✕×]\s+(.+))")
_EXCEPTION = re.compile(r"^(?:E\s+)?(?:[\w.]+(?:Error|Exception)|Error|Exception|panic|fatal error|PHP Fatal error)(?::|\b)")
_PREREQUISITE = re.compile(r"command not found|no such executable|modulenotfounderror|cannot find module|no module named", re.I)
_SKIP_ONLY = re.compile(r"^\s*(?:=+\s*)?(?:(?:0 passed,?\s*)?\d+\s+(?:skipped|deselected|xfailed)\b|(?:all |no )tests? (?:skipped|collected|found|to run)\b)", re.I)
_PASSED = re.compile(r"\b[1-9]\d*\s+passed\b|^\s*(?:PASS\b|ok\s+\S+)", re.M)
_RUST_LOCATION = re.compile(r"^\s*-->\s+(.+):(\d+):(\d+)\s*$")
_PY_LOCATION = re.compile(r'^\s*File "([^"]+)", line (\d+)')
_VOLATILE = re.compile(
    r"\b0x[\da-fA-F]+\b|\b\d+(?:\.\d+)?\s*(?:ms|seconds?|s)\b"
    r"|\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?\b"
)
_VERIFY_MOUNT = re.compile(r"^.*?/(?:mana-mode-verify-[^/]+|verification-tmp)/")
_PYTEST_ITEM = re.compile(r"^(\S+::.+?)\s+(PASSED|FAILED)(?:\s|$)")
_PYTEST_TOTAL = re.compile(r"^=+\s+(.+?)\s+in\s+\d+(?:\.\d+)?s\s+=+$")
_DIAGNOSTIC_SET_LIMIT = 96  # Fits the ToolRunner projection without clipping.
_ASSERTION = re.compile(r"^E\s+(?:assert\b|[-+])")
_PHP_LOCATION = re.compile(r"(?: in | at )(.+?\.php)(?: on line |:)(\d+)\b")


@dataclass
class VerificationDiagnostic:
    category: str
    message: str
    backend: str
    severity: str = "error"
    code: str = ""
    path: str = ""
    line: int | None = None
    column: int | None = None
    test: str = ""
    notes: str = ""

    def observation(self) -> dict:
        path = _VERIFY_MOUNT.sub("", self.path.replace("\\", "/"))
        identity = canonical_digest([
            self.category, self.code, path, self.test,
            " ".join(_VOLATILE.sub("#", self.message).split()),
        ])
        payload = {**{key: value for key, value in asdict(self).items() if value not in (None, "")},
                   "id": identity, "cause": "unresolved"}
        from mana_agent.coding.verification_intelligence import classify_diagnostic_cause

        payload["cause"] = classify_diagnostic_cause(payload)
        return payload


def _backend(argv: tuple[str, ...]) -> str:
    executable = PurePosixPath(argv[0].replace("\\", "/")).name.lower().removesuffix(".exe")
    if len(argv) > 2 and argv[1] == "-m":
        return argv[2]
    if len(argv) > 1 and executable in {"npx", "npm", "pnpm", "yarn"}:
        return next((name for name in argv[1:4] if name in {"tsc", "eslint", "jest", "vitest"}), executable)
    return executable


def _machine_readable(output: str) -> tuple[list[VerificationDiagnostic], bool, str]:
    """Use common structured formats when a selected tool already emits them."""
    try:
        value = json.loads(output) if output.lstrip().startswith(("{", "[")) else None
    except (ValueError, RecursionError):
        value = None
    if isinstance(value, list):
        rows = [VerificationDiagnostic(
            "diagnostic", str(message.get("message") or "")[:350], "eslint",
            severity="error" if message.get("severity") == 2 else "warning",
            code=str(message.get("ruleId") or ""), path=str(file.get("filePath") or ""),
            line=message.get("line") if isinstance(message.get("line"), int) else None,
            column=message.get("column") if isinstance(message.get("column"), int) else None,
        ) for file in value[:1000] if isinstance(file, dict) and isinstance(file.get("messages"), list)
          for message in file["messages"][:20] if isinstance(message, dict)]
        return rows, False, output
    if isinstance(value, dict) and isinstance(value.get("testResults"), list):
        rows = []
        for suite in value["testResults"][:100]:
            if not isinstance(suite, dict) or not isinstance(suite.get("assertionResults"), list):
                continue
            for result in suite["assertionResults"][:100]:
                if isinstance(result, dict) and result.get("status") == "failed":
                    failures = result.get("failureMessages")
                    rows.append(VerificationDiagnostic("test", "Test assertion failed.", "jest/vitest",
                        path=str(suite.get("name") or ""), test=str(result.get("fullName") or result.get("title") or "")[:240],
                        notes="\n".join(str(line) for line in failures[:2])[:650] if isinstance(failures, list) else ""))
        unavailable = value.get("numPassedTests") == 0 and value.get("numFailedTests") == 0
        return rows, unavailable, output
    if not output.lstrip().startswith("{"):
        return [], False, output
    rows, go = [], []
    for line in output.splitlines()[:20_000]:
        if not line.startswith("{"):
            continue
        try:
            record = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if not isinstance(record, dict):
            continue
        if isinstance(record.get("Output"), str) and record.get("Action") == "output":
            go.append(record["Output"])
        message = record.get("message")
        if record.get("reason") != "compiler-message" or not isinstance(message, dict) or len(rows) >= 5:
            continue
        spans = message.get("spans")
        span = next((item for item in spans[:50] if isinstance(item, dict) and item.get("is_primary")), {}) if isinstance(spans, list) else {}
        code = message.get("code")
        rows.append(VerificationDiagnostic("diagnostic", str(message.get("message") or "")[:350], "rustc",
            severity=str(message.get("level") or "error"), code=str(code.get("code") or "") if isinstance(code, dict) else "",
            path=str(span.get("file_name") or ""), line=span.get("line_start"), column=span.get("column_start"),
            notes=str(message.get("rendered") or "")[:650]))
    return rows, False, "".join(go) if go else output


def describe_output(argv, output: str, *, passed: bool, exit_code: int | None, setup: bool = False) -> dict:
    """Read diagnostic groups in capture order and retain compact stable observations."""
    backend = _backend(tuple(argv))
    output = _ANSI.sub("", output)
    machine, unavailable, output = _machine_readable(output)
    if machine:
        machine.sort(key=lambda row: row.severity != "error")
        if setup:
            for row in machine:
                row.category = "setup"
        return {"diagnostics": [row.observation() for row in machine[:5]], "verification_available": not unavailable}
    lines = output.splitlines()
    diagnostics = []
    current = None
    notes = []
    saw_skip = False
    category = "setup" if setup else "prerequisite" if exit_code in {126, 127} else "command"

    def finish():
        if current is not None:
            current.notes = "\n".join(notes)[:650]
            observation = current.observation()
            if all(row["id"] != observation["id"] for row in diagnostics):
                diagnostics.append(observation)
        notes.clear()

    for raw_line in lines:
        line = raw_line.strip()
        saw_skip |= bool(_SKIP_ONLY.search(line))
        if len(diagnostics) >= 5:
            continue
        severity = _SEVERITY.match(line)
        location = _LOCATION.match(line)
        failed_test = _TEST.match(line) if not passed else None
        rust_location = _RUST_LOCATION.match(line)
        py_location = _PY_LOCATION.match(line)
        if rust_location or py_location:
            if current is not None:
                match = rust_location or py_location
                current.path, current.line = match[1], int(match[2])
                current.column = int(match[3]) if rust_location else None
        elif (line.startswith(("Traceback (", "Caused by:")) or severity or failed_test or _EXCEPTION.match(line)
              or _ASSERTION.match(line) or (location and not passed)):
            if severity and severity[1].lower() == "note" and current is not None:
                if len(notes) < 6:
                    notes.append(line[:300])
                continue
            # Keep the terminating exception and pytest assertion with their frames.
            if current is not None and (current.message.startswith("Traceback (") or line.startswith(("E ", "Caused by:"))):
                if len(notes) < 6:
                    notes.append(line[:300])
                if _EXCEPTION.match(line):
                    current.message = line[:350]
                    if _PREREQUISITE.search(line) and not setup:
                        current.category = "prerequisite"
                continue
            finish()
            if location:
                severity = _SEVERITY.match(location["message"])
            kind = ("setup" if setup else "prerequisite" if exit_code in {126, 127} or _PREREQUISITE.search(line)
                    else "test" if failed_test or line.startswith(("E ", "AssertionError")) else "diagnostic")
            current = VerificationDiagnostic(
                kind, (severity[4] if severity else location["message"] if location else line)[:350], backend,
                severity=severity[1].lower() if severity else "error",
                code=(severity[2] or severity[3] or "") if severity else "",
                test=next((group for group in failed_test.groups() if group), "")[:240] if failed_test else "",
            )
            if location:
                current.path = location["path"]
                current.line = int(location["line"] or location["tsline"] or location["jline"])
                column = location["col"] or location["tscol"] or location["jcol"]
                current.column = int(column) if column else None
            elif php_location := _PHP_LOCATION.search(line):
                current.path, current.line = php_location[1], int(php_location[2])
        elif current is not None and len(notes) < 6 and line and (raw_line[:1].isspace() or line.startswith(("+", "-", "^", "Expected", "Received"))):
            notes.append(line[:300])

    if len(diagnostics) < 5:
        finish()
    if not passed and not diagnostics:
        excerpt = [line.strip()[:240] for line in lines if line.strip()][:4]
        diagnostics.append(VerificationDiagnostic(category, excerpt[0] if excerpt else "Command did not complete successfully.",
                                                  backend, notes="\n".join(excerpt[1:])).observation())
    return {"diagnostics": diagnostics,
            "verification_available": not (unavailable or passed and saw_skip and not _PASSED.search(output))}


def failure_coverage(argv, output: str, *, capture_truncated: bool) -> dict | None:
    """Prove a complete comparable set only from individually reported test outcomes."""
    if capture_truncated:
        return None
    backend = _backend(tuple(argv))
    items = {}
    total = None
    if backend == "pytest":
        for line in _ANSI.sub("", output).splitlines():
            if "stopping after" in line.lower() or "interrupted:" in line.lower():
                return None
            if item := _PYTEST_ITEM.match(line):
                if not item[1].startswith("/") and item[1] not in items:
                    items[item[1]] = item[2] == "FAILED"
                else:
                    return None
            elif summary := _PYTEST_TOTAL.match(line):
                counts = re.findall(r"(\d+)\s+(failed|passed|errors?|skipped|xfailed|xpassed)", summary[1])
                if any(status not in {"passed", "failed"} for _, status in counts):
                    return None
                total = sum(int(count) for count, _ in counts)
            if len(items) > _DIAGNOSTIC_SET_LIMIT:
                return None
    elif backend in {"jest", "vitest"}:
        try:
            value = json.loads(output)
        except (ValueError, RecursionError):
            return None
        if not isinstance(value, dict) or not isinstance(value.get("testResults"), list):
            return None
        total = value.get("numTotalTests")
        for suite in value["testResults"]:
            if not isinstance(suite, dict) or not isinstance(suite.get("assertionResults"), list):
                return None
            path = _VERIFY_MOUNT.sub("", str(suite.get("name", "")).replace("\\", "/"))
            for test in suite["assertionResults"]:
                if not isinstance(test, dict) or test.get("status") not in {"passed", "failed"} or not test.get("fullName"):
                    return None
                identity = f"{path}::{test['fullName']}"
                if identity in items or len(items) >= _DIAGNOSTIC_SET_LIMIT:
                    return None
                items[identity] = test["status"] == "failed"
    if type(total) is not int or total != len(items) or not items:
        return None
    identities = {canonical_digest(name): failed for name, failed in items.items()}
    return {"inventory": canonical_digest(sorted(identities)), "count": total,
            "failed": sorted(identity for identity, failed in identities.items() if failed)}


def command_observation(argv, output: str, *, passed: bool, exit_code: int | None,
                        operation=None, capture_truncated: bool = False, setup: bool = False, cwd: str = ".") -> dict:
    protected = getattr(operation, "protected", ())
    output = safe_text(redact_json_line(output), limit=None, protected=protected)
    observation = describe_output(argv, output, passed=passed, exit_code=exit_code, setup=setup)
    if not setup and exit_code in {0, 1, 2}:
        from mana_agent.coding.verification_evidence import pytest_observation, vitest_observation

        plain_output = _ANSI.sub("", output)
        execution = (pytest_observation(argv, cwd, plain_output, truncated=capture_truncated)
                     or vitest_observation(argv, cwd, plain_output, truncated=capture_truncated))
        if execution:
            observation["test_execution"] = execution
            if execution["collection_errors"]:
                observation["verification_available"] = False
    if operation is not None and output:
        before = len(operation.references.get("verification", ()))
        operation.retain("verification", output)
        entries = operation.references.get("verification", ())
        entry = entries[-1] if len(entries) > before else {}
        if entry.get("reference"):
            observation["output_artifact_ref"] = entry["reference"]
        capture_truncated |= entry.get("length", 0) < len(output) or not entry.get("reference")
    # Preserve the compatibility preview. Structured groups carry earlier diagnostics.
    coverage = None if setup or exit_code not in {0, 1} else failure_coverage(argv, output, capture_truncated=capture_truncated)
    from mana_agent.coding.verification_intelligence import group_diagnostics

    diagnostics = group_diagnostics(observation.get("diagnostics") or ())
    return {**observation, "diagnostics": diagnostics, **({"failure_coverage": coverage} if coverage else {}),
            "output": output[-2000:], "capture_truncated": capture_truncated,
            "preview_truncated": len(output) > 2000}
