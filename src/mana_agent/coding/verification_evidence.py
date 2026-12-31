"""Report observed verification receipts, independently of task status."""

from __future__ import annotations

import posixpath
import re
import shlex
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import Any, Mapping, Sequence

from mana_agent.coding.models import ISOLATED_CHECK_TOOL


class CompletionVerificationRequired(ValueError):
    """A valid completion proposal still needs current qualifying checks."""

    def __init__(self, message: str, *, evidence_revision: str) -> None:
        super().__init__(message)
        self.evidence_revision = evidence_revision


_PYTEST_ITEM = re.compile(r"^(.+?\.py)::.+?\s+(PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)(?:\s|$)")
_PYTEST_TOTAL = re.compile(r"^=+\s+(.+?)\s+in\s+\d+(?:\.\d+)?s\s+=+$")
_PYTEST_COUNTS = re.compile(r"(\d+)\s+(passed|failed|errors?|skipped|xfailed|xpassed|deselected)\b")
_PYTEST_STATUS = {"PASSED": "passed", "FAILED": "failed", "ERROR": "error", "SKIPPED": "skipped",
                  "XFAIL": "xfailed", "XPASS": "xpassed"}
_PYTEST_FORMAT_FLAGS = {"-v", "-vv", "--verbose", "-q", "--quiet", "--tb=no", "--tb=short", "--color=no"}
_PYTEST_CONFIG = ("pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml", "pyproject.toml",
                  "tox.ini", "setup.cfg")
_VITEST_RUN = re.compile(r"\s*RUN\s+v\d+\.\d+\.\d+\S*\s+.+")
_VITEST_FILE = re.compile(
    r" +([✓❯×↓]) (.+?) \((\d+) tests?((?: \| \d+ (?:failed|skipped|todo))*)\)"
    r"(?: \d+(?:\.\d+)?(?:ms|s))?"
)
_VITEST_SUMMARY = re.compile(
    r" *(Test Files|Tests) +((?:\d+ (?:passed|failed|skipped|todo))(?: \| \d+ (?:passed|failed|skipped|todo))*)"
    r" \((\d+)\)"
)
_VITEST_COUNT = re.compile(r"(\d+) (passed|failed|skipped|todo)")
_VITEST_TEST_FILE = re.compile(r"\.(?:test|spec)\.[cm]?[jt]sx?$")
_VITEST_CONFIG = (
    "package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml", "package-lock.json", "yarn.lock", "tsconfig.json",
    *(f"{name}.{extension}" for name in ("vitest.config", "vitest.workspace", "vite.config")
      for extension in ("js", "mjs", "cjs", "ts", "mts", "cts")),
)


def _executable(argv: Sequence[str]) -> str:
    return PurePosixPath(argv[0].replace("\\", "/")).name.lower().removesuffix(".exe").removesuffix(".cmd")


def pytest_arguments(argv: Sequence[str]) -> tuple[str, ...] | None:
    if not argv:
        return None
    executable = _executable(argv)
    if executable in {"pytest", "py.test"}:
        return tuple(argv[1:])
    if re.fullmatch(r"python(?:\d+(?:\.\d+)?)?", executable) and tuple(argv[1:3]) == ("-m", "pytest"):
        return tuple(argv[3:])
    return None


def vitest_arguments(argv: Sequence[str]) -> tuple[str, ...] | None:
    if not argv:
        return None
    executable = _executable(argv)
    if executable in {"vitest", "vitest.mjs"}:
        return tuple(argv[1:])
    if executable in {"pnpm", "npm"} and tuple(argv[1:3]) == ("exec", "vitest"):
        return tuple(argv[3:])
    if executable in {"npx", "pnpm", "yarn"} and tuple(argv[1:2]) == ("vitest",):
        return tuple(argv[2:])
    return None


def test_command_framework(argv: Sequence[str]) -> str:
    if pytest_arguments(argv) is not None:
        return "pytest"
    if vitest_arguments(argv) is not None:
        return "vitest"
    return ""


def _checkout_path(cwd: str, path: str) -> str | None:
    path = path.replace("\\", "/")
    relative = posixpath.normpath(posixpath.join(cwd, path))
    if path.startswith("/") or ":" in path or relative == ".." or relative.startswith(("../", "/")):
        return None
    return relative


def _pytest_selectors(args: Sequence[str], cwd: str) -> tuple[str, ...] | None:
    """Recognize file and directory invocations with reporting-only options."""
    selectors = []
    for arg in args:
        if arg in _PYTEST_FORMAT_FLAGS or arg == "--" or re.fullmatch(r"-r[AaEfFpsxXw]+", arg):
            continue
        if arg.startswith("-") or any(char in arg for char in "*?[]") or (path := _checkout_path(cwd, arg)) is None:
            return None
        selectors.append(path)
    return tuple(selectors)


def _within_selectors(path: str, selectors: Sequence[str]) -> bool:
    return any(selector == "." or path == selector or path.startswith(selector + "/") for selector in selectors)


def pytest_selects_files(argv: Sequence[str], cwd: str, tests: Sequence[str]) -> bool:
    args = pytest_arguments(argv)
    selectors = _pytest_selectors(args, cwd) if args is not None else None
    return selectors is not None and all(_within_selectors(path, selectors or (cwd,)) for path in tests)


def is_vitest_file(path: str) -> bool:
    return bool(_VITEST_TEST_FILE.search(path))


def _vitest_selectors(args: Sequence[str], cwd: str) -> tuple[str, ...] | None:
    if not args or args[0] != "run":
        return None
    paths = []
    for arg in args[1:]:
        if arg in {"--no-color", "--reporter=default"}:
            continue
        if arg.startswith("-") or any(char in arg for char in "*?[]") or (path := _checkout_path(cwd, arg)) is None:
            return None
        paths.append(path)
    return tuple(paths)


def test_report_selects_files(argv: Sequence[str], cwd: str, framework: str, files: Sequence[str]) -> bool:
    if framework == "pytest":
        return pytest_selects_files(argv, cwd, files)
    if framework == "vitest":
        args = vitest_arguments(argv)
        selectors = _vitest_selectors(args, cwd) if args is not None else None
        return selectors is not None and all(_within_selectors(path, selectors or (cwd,)) for path in files)
    return False


def pytest_input_paths(root: Path, argv: Sequence[str], cwd: str, tests: Sequence[str]) -> set[str]:
    args = pytest_arguments(argv)
    if args is None:
        return set()
    selectors = _pytest_selectors(args, cwd)
    inputs = {path for path in tests if selectors is None or _within_selectors(path, selectors or (cwd,))}
    directories = {PurePosixPath(cwd)}
    for path in inputs:
        directories.add(PurePosixPath(path).parent)
    # A new package initializer, fixture configuration or pytest config can change collection.
    ancestors = {parent for path in directories for parent in (path, *path.parents)}
    inputs.update((path / name).as_posix() for path in ancestors for name in (*_PYTEST_CONFIG, "conftest.py", "__init__.py")
                  if (root / path).is_dir())
    return inputs


def test_input_paths(root: Path, argv: Sequence[str], cwd: str, tests: Sequence[str]) -> set[str]:
    if pytest_arguments(argv) is not None:
        return pytest_input_paths(root, argv, cwd, tests)
    args = vitest_arguments(argv)
    if args is None:
        return set()
    selectors = _vitest_selectors(args, cwd)
    # Vitest selectors can match paths by substring. Bind all candidate files
    # under cwd unless an exact file or directory selector is established.
    inputs = {path for path in tests if _VITEST_TEST_FILE.search(path) and _within_selectors(path, (cwd,))}
    if selectors and all((root / path).exists() for path in selectors):
        inputs = {path for path in inputs if _within_selectors(path, selectors)}
    directory = PurePosixPath(cwd)
    inputs.update((path / name).as_posix() for path in (directory, *directory.parents) for name in _VITEST_CONFIG)
    return inputs


def pytest_observation(argv: Sequence[str], cwd: str, output: str, *, truncated: bool) -> dict[str, Any]:
    """Read per-file runtime outcomes from pytest's verbose terminal report."""
    args = pytest_arguments(argv)
    if args is None:
        return {}
    selectors = _pytest_selectors(args, cwd)
    # When options make the requested scope ambiguous, retain observed item
    # identities and the exact argv without inferring the selected files.
    files: dict[str, dict[str, int]] = {}
    totals = {}
    observed: dict[str, int] = {}
    collection_errors = set()
    for line in output.splitlines():
        if item := _PYTEST_ITEM.match(line):
            path = _checkout_path(cwd, item[1])
            if path is None or (path not in files and len(files) >= 512):
                truncated = True
                continue
            status = _PYTEST_STATUS[item[2]]
            counts = files.setdefault(path, {})
            counts[status] = counts.get(status, 0) + 1
            observed[status] = observed.get(status, 0) + 1
        elif summary := _PYTEST_TOTAL.match(line):
            totals = {kind.removesuffix("s") if kind == "errors" else kind: int(count)
                      for count, kind in _PYTEST_COUNTS.findall(summary[1])}
        elif match := re.match(r"^ERROR (.+?\.py)(?:\s*$|\s+-\s+)", line):
            if (path := _checkout_path(cwd, match[1])) is not None:
                collection_errors.add(path)
    complete = (not truncated and bool(observed) and totals == observed and not collection_errors)
    complete_files = sorted(path for path in files if complete and selectors is not None
                            and _within_selectors(path, selectors or (cwd,)))
    return {"framework": "pytest", "files": files, "collection_errors": sorted(collection_errors),
            "selected_tests": [path for path in selectors or () if path.endswith(".py")],
            "selection_known": selectors is not None,
            "coverage_status": "established" if complete_files else "incomplete" if files else "unknown",
            "complete_files": complete_files}


def vitest_observation(argv: Sequence[str], cwd: str, output: str, *, truncated: bool) -> dict[str, Any]:
    """Reconcile complete default-reporter file rows with Vitest's final counts."""
    args = vitest_arguments(argv)
    if args is None:
        return {}
    selectors = _vitest_selectors(args, cwd)
    files: dict[str, dict[str, int]] = {}
    file_counts: Counter[str] = Counter()
    test_counts: Counter[str] = Counter()
    summaries = {}
    banners = 0
    valid = not truncated
    for line in output.splitlines():
        if _VITEST_RUN.fullmatch(line):
            banners += 1
        elif row := _VITEST_FILE.fullmatch(line):
            mark, name, total, status = row.groups()
            path = _checkout_path(cwd, name)
            if path is None or not _VITEST_TEST_FILE.search(path) or path in files or len(files) >= 512:
                valid = False
                continue
            counts = {key: int(count) for count, key in _VITEST_COUNT.findall(status)}
            passed = int(total) - sum(counts.values())
            if passed < 0 or mark == "✓" and (not passed or counts.get("failed")):
                valid = False
                continue
            if passed:
                counts["passed"] = passed
            files[path] = counts
            file_status = {"✓": "passed", "❯": "failed", "×": "failed", "↓": "skipped"}[mark]
            file_counts[file_status] += 1
            test_counts.update(counts)
        elif summary := _VITEST_SUMMARY.fullmatch(line):
            name, body, total = summary.groups()
            counts = {key: int(count) for count, key in _VITEST_COUNT.findall(body)}
            if name in summaries or int(total) != sum(counts.values()):
                valid = False
            summaries[name] = counts
        elif re.fullmatch(r"\s*Errors\s+\d+ errors?", line):
            valid = False
    complete = (valid and banners == 1 and selectors is not None and bool(files)
                and summaries.get("Test Files") == file_counts and summaries.get("Tests") == test_counts)
    complete_files = sorted(path for path in files
                            if complete and _within_selectors(path, selectors or (cwd,)))
    return {"framework": "vitest", "files": files, "collection_errors": [],
            "selected_tests": [path for path in selectors or () if _VITEST_TEST_FILE.search(path)],
            "selection_known": selectors is not None,
            "coverage_status": "established" if complete_files else "incomplete" if files else "unknown",
            "complete_files": complete_files}


def check_identity(receipt: dict) -> tuple:
    return (tuple(receipt["argv"]), receipt.get("cwd", "."), receipt.get("image", ""),
            tuple(tuple(argv) for argv in receipt.get("setup_argv", ())),
            receipt.get("expected", "pass"), receipt.get("output_marker", ""))


def verification_kind(argv: list[str] | tuple[str, ...]) -> str:
    """Recognize commands that check syntax or types without exercising behavior."""
    if not argv:
        return "unknown"
    executable, *arguments = argv
    name = PurePosixPath(executable.replace("\\", "/")).name.lower().removesuffix(".exe")
    if (name in {"tsc", "mypy", "pyright", "ruff", "eslint", "compileall", "py_compile"}
            or name.startswith("python") and arguments[:2] in (
                ["-m", "compileall"], ["-m", "py_compile"], ["-m", "mypy"], ["-m", "ruff"],
            )):
        return "static"
    return "project_check"


def qualifies_for_completion(receipt: dict, *, require_runtime: bool = False) -> bool:
    if (not receipt.get("argv") or receipt.get("expected", "pass") != "pass"
            or receipt.get("purpose", "acceptance") != "acceptance" or receipt.get("passed") is not True
            or receipt.get("exit_code") != 0 or receipt.get("verification_available") is False):
        return False
    if require_runtime and verification_kind(receipt["argv"]) == "static":
        return False
    executable, *arguments = receipt["argv"]
    name = PurePosixPath(executable.replace("\\", "/")).name.lower().removesuffix(".exe")
    return (name not in {"echo", "true", "pwd", "printf", "ls", "cat", "rg", "grep", "git"}
            and arguments not in (["--help"], ["help"], ["--version"], ["version"])
            and not {"--collect-only", "--co", "--listTests", "--passWithNoTests", "--pass-with-no-tests"}.intersection(arguments))


def compare_check(current: dict, earlier: list[dict]) -> dict | None:
    """Compare receipts on the same command and environment, without inferring causality."""
    if not earlier or current.get("verification_available") is False or current.get("exit_code") is None:
        return None
    baseline = next((row for row in reversed(earlier) if row.get("purpose") == "baseline"
                     and row.get("verification_available") is not False and type(row.get("exit_code")) is int
                     and row["exit_code"] not in {126, 127}), None)
    previous = baseline or earlier[-1]
    if (previous.get("verification_available") is False or previous.get("exit_code") in {None, 126, 127}
            or current.get("exit_code") in {126, 127}):
        return None
    before, after = previous.get("passed"), current.get("passed")
    same_sources = (previous.get("source_versions") == current.get("source_versions")
                    and previous.get("input_versions", {}) == current.get("input_versions", {}))
    if before != after:
        status = ("inconsistent_on_observed_sources" if same_sources else
                  "passing_after_failure" if after else "failure_after_pass")
    elif baseline and before is False:
        old = {row["id"] for row in baseline.get("diagnostics", ()) if "id" in row}
        new = {row["id"] for row in current.get("diagnostics", ()) if "id" in row}
        status = "failure_observed_at_baseline" if old and old == new else "inconclusive"
    else:
        return None
    return {"status": status, "compared_operation_id": previous.get("operation_id"), "same_observed_sources": same_sources}


def isolated_verification_ids(task: Any) -> list[str]:
    """Return the host-owned receipt IDs adopted by a wiring verification result."""
    from mana_agent.human_inbox.models import canonical_digest

    provenance = getattr(task, "verification_provenance", None) or {}
    ids = provenance.get("isolated_operation_ids") or []
    results = getattr(task, "verification_results", ())
    if (getattr(task, "integration_role", "") != "wiring" or not isinstance(ids, list) or not ids or not results or not results[-1].passed
            or results[-1].verified_by_agent_id != "isolated_verifier"
            or not all(isinstance(identity, str) and identity for identity in ids)
            or results[-1].verification_id != provenance.get("verification_id")
            or canonical_digest(ids) != results[-1].verification_id):
        return []
    return list(ids)


def verification_evidence(receipts: list[dict[str, Any]], selected_commands: list[str]) -> tuple[list[str], bool]:
    observed: dict[str, bool] = {}
    selected = {command.strip() for command in selected_commands if command.strip()}
    for receipt in receipts:
        tool = receipt.get("tool")
        result = receipt.get("result")
        if not isinstance(result, dict):
            continue
        if tool == ISOLATED_CHECK_TOOL:
            argv = result.get("argv")
            if isinstance(argv, list) and argv and result.get("expected") != "fail":
                label = shlex.join(argv)
                cwd = result.get("cwd", ".")
                if cwd != ".":
                    label = f"{label} (in {cwd})"
                if result.get("purpose", "acceptance") == "acceptance":
                    observed[label] = qualifies_for_completion(result)
        elif tool == "verify_project":
            for check in result.get("checks") or []:
                if not isinstance(check, dict) or check.get("status") not in {"passed", "failed"}:
                    continue
                command = check.get("command")
                label = shlex.join(command) if isinstance(command, list) else str(command or check.get("name") or "")
                if label:
                    observed[label] = check["status"] == "passed"
        elif tool in {"run_command", "run_script_once", "shell"}:
            args = receipt.get("arguments") or {}
            command = str(args.get("command") or args.get("script") or args.get("cmd") or "").strip()
            if command in selected and isinstance(result.get("returncode"), int):
                observed[command] = result.get("ok") is True and result["returncode"] == 0
    return list(observed), bool(observed) and all(observed.values()) and selected.issubset(observed)


def completion_evidence(
    receipts: list[dict[str, Any]],
    selected_commands: list[str],
    *,
    recommendation: dict[str, Any] | None = None,
    source_versions: dict[str, str] | None = None,
) -> tuple[list[str], bool, str]:
    """Require current qualifying receipts and, when assessed, sufficient scope."""
    observed, passing = verification_evidence(receipts, selected_commands)
    if recommendation is None and source_versions is None:
        return observed, passing, "verified" if passing else "not_executed"
    from mana_agent.coding.verification_intelligence import assess_sufficiency

    sufficient, outcome, _reason = assess_sufficiency(receipts, recommendation, source_versions=source_versions)
    return observed, sufficient, outcome
