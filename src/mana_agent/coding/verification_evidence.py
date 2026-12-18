"""Report observed verification receipts, independently of task status."""

from __future__ import annotations

import shlex
from pathlib import PurePosixPath
from typing import Any

from mana_agent.coding.models import ISOLATED_CHECK_TOOL


def check_identity(receipt: dict) -> tuple:
    return (tuple(receipt["argv"]), receipt.get("cwd", "."), receipt.get("image", ""),
            tuple(tuple(argv) for argv in receipt.get("setup_argv", ())),
            receipt.get("expected", "pass"), receipt.get("output_marker", ""))


def verification_kind(argv: list[str] | tuple[str, ...]) -> str:
    """Recognize commands that check syntax or types without exercising behavior."""
    executable, *arguments = argv
    name = PurePosixPath(executable.replace("\\", "/")).name.lower().removesuffix(".exe")
    if (name in {"tsc", "mypy", "pyright", "ruff", "eslint", "compileall", "py_compile"}
            or name.startswith("python") and arguments[:2] in (
                ["-m", "compileall"], ["-m", "py_compile"], ["-m", "mypy"], ["-m", "ruff"],
            )):
        return "static"
    return "project_check"


def qualifies_for_completion(receipt: dict, *, require_runtime: bool = False) -> bool:
    if (receipt.get("purpose", "acceptance") != "acceptance" or receipt.get("passed") is not True
            or receipt.get("exit_code") != 0 or receipt.get("verification_available") is False):
        return False
    if require_runtime and verification_kind(receipt["argv"]) == "static":
        return False
    executable, *arguments = receipt["argv"]
    name = PurePosixPath(executable.replace("\\", "/")).name.lower().removesuffix(".exe")
    return (name not in {"echo", "true", "pwd", "printf"}
            and arguments not in (["--help"], ["--version"], ["version"])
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
    if not passing:
        return observed, False, "not_executed"
    if recommendation is None:
        return observed, True, "verified"
    from mana_agent.coding.verification_intelligence import VerificationRecommendation, assess_sufficiency

    sufficient, outcome, _reason = assess_sufficiency(receipts, recommendation, source_versions=source_versions)
    return observed, sufficient, outcome
