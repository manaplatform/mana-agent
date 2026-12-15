"""Acceptance checks for disposable Eval Lab fixtures."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def check_fixture(specification: str, workspace: Path, result: Any) -> bool:
    """Check candidate data with a harness-owned contract and never execute it."""
    contract_path = Path(specification).resolve()
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    if contract_path.is_relative_to(workspace.resolve()):
        raise ValueError("An independent fixture verifier must live outside the candidate workspace")
    for name, expected in contract.get("files", {}).items():
        target = workspace / name
        if target.is_symlink() or not target.resolve().is_relative_to(workspace.resolve()) or not target.is_file():
            return False
        try:
            actual = json.loads(target.read_text(encoding="utf-8")) if name.endswith(".json") else target.read_text(encoding="utf-8").strip()
        except (OSError, ValueError):
            return False
        if actual != expected:
            return False
    answer = str(getattr(result, "answer", "") or "")
    if any(value not in answer for value in contract.get("answer_contains", ())):
        return False
    error = str(getattr(result, "error", "") or "")
    if contract.get("error") not in {None, error}:
        return False
    return True
