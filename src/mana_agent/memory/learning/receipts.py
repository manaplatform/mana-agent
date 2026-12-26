"""Source-bound learning observations assembled after gateway verification."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from mana_agent.coding.verification_evidence import pytest_input_paths, qualifies_for_completion
from mana_agent.evals.ids import stable_hash
from mana_agent.memory.freshness import WorkspaceFreshness
from mana_agent.utils.redaction import redact_secrets


@dataclass(frozen=True, slots=True)
class VerifiedRepair:
    task_id: str
    project_id: str
    receipt_id: str
    baseline_id: str
    check_identity: str
    check: str
    changed_paths: tuple[str, ...]
    failed_tests: tuple[str, ...]
    binding: dict[str, Any]


def verified_repairs(
    *, task_id: str, project_id: str, snapshot: WorkspaceFreshness,
    receipts: list[dict], changed: dict[str, str],
) -> list[VerifiedRepair]:
    """Use matched host outcomes. Exclude a passing rerun with unchanged sources."""
    if not changed or len(changed) > 24:
        return []
    baseline = {}
    repairs = {}
    revision = snapshot.revision
    dependencies = snapshot.dependencies()
    if not revision or "unavailable" in dependencies.values():
        return []
    recent = receipts[-40:]
    latest_acceptance = {row.get("command_identity"): row for row in recent
                         if row.get("purpose") == "acceptance" and row.get("expected") == "pass"}
    for receipt in recent:
        identity = receipt.get("command_identity")
        operation = receipt.get("operation_id")
        attempt = receipt.get("attempt_id")
        if (not identity or not operation or not attempt or not receipt.get("verification_progress_digest")
                or receipt.get("workspace") != str(snapshot.root)
                or receipt.get("learning_dependencies") != dependencies
                or receipt.get("learning_revision") != revision
                or receipt.get("verification_available") is not True
                or receipt.get("outcome_classification") == "stale"):
            continue
        if (receipt.get("purpose") == "baseline" and receipt.get("passed") is False
                and receipt.get("expected") == "pass" and receipt.get("exit_code") == 1):
            report = receipt.get("test_execution") or {}
            cases = report.get("files", {})
            failed_tests = [path for path in report.get("complete_files", ()) if cases.get(path, {}).get("failed", 0) > 0]
            if failed_tests:
                baseline[identity] = {**receipt, "failed_tests": failed_tests}
            continue
        before = baseline.get(identity)
        if (not before or latest_acceptance.get(identity) is not receipt or before["operation_id"] == operation
                or not qualifies_for_completion(receipt, require_runtime=True)):
            continue
        sources = receipt.get("source_versions") or {}
        inputs = receipt.get("input_versions") or {}
        previous = (before.get("source_versions") or {}) | (before.get("input_versions") or {})
        # Require a host-bound source change and independently exercised tests
        # whose own inputs were held fixed between the two checks.
        repaired = tuple(sorted(path for path, digest in changed.items()
                                if sources.get(path) == digest and path in previous and previous[path] != digest))
        tests = tuple(sorted(test for test in set(before["failed_tests"]) & set(receipt.get("verified_scope", ()))
                             if test in inputs and previous.get(test) == inputs[test] and test not in changed))
        bound = sources | inputs
        if not repaired or not tests or len(bound) > 48:
            continue
        # A changed pytest configuration, fixture module or verifier input can
        # turn a failure into a pass independently of the source repair.
        harness = pytest_input_paths(snapshot.root, receipt["argv"], receipt.get("cwd", "."), before["failed_tests"])
        check_inputs = set(before.get("input_versions") or {}) | inputs.keys()
        fixed_inputs = (check_inputs - set(repaired)) | harness
        if (any(path in changed or path not in previous or previous[path] != bound.get(path) for path in fixed_inputs)
                or not snapshot.matches(bound)):
            continue
        key = stable_hash([task_id, attempt, operation])
        argv = redact_secrets(" ".join(receipt["argv"])[:500])
        repairs[identity] = VerifiedRepair(
            task_id=task_id, project_id=project_id, receipt_id=key,
            baseline_id=stable_hash([task_id, before["attempt_id"], before["operation_id"]]),
            check_identity=identity, check=str(argv), changed_paths=repaired, failed_tests=tests,
            binding={"workspace": str(snapshot.root), "revision": revision,
                     "dependencies": dependencies, "sources": bound},
        )
    return list(repairs.values())[-3:]
