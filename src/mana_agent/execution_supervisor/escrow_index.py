"""Durable identity indexes for execution result escrow.

Index files store result identities only. Authoritative payloads remain in
``results/{result_id}.json``. Incomplete or corrupt coverage is never treated as
proof that a result does not exist.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from mana_agent.execution_supervisor.errors import EscrowIndexError
from mana_agent.execution_supervisor.models import EscrowIndexLookup, EscrowIndexStatus, EscrowResult

INDEX_SCHEMA_VERSION = 1
MIGRATION_BATCH_SIZE = 50
_SAFE_IDENTITY = re.compile(r"^[A-Za-z0-9_.:@+-]{1,200}$")

INDEX_DIRECTORIES = (
    "results_by_execution",
    "results_by_task",
    "results_by_attempt",
    "results_by_parent",
    "results_by_turn",
    "results_by_session",
    "results_by_workspace",
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def safe_identity(value: str) -> str:
    identity = str(value or "").strip()
    if not identity or not _SAFE_IDENTITY.fullmatch(identity):
        raise EscrowIndexError(f"escrow index identity is invalid: {value!r}", code="RESULT_INDEX_IDENTITY_INVALID")
    return identity


def index_path(root: Path, directory: str, identity: str) -> Path:
    return root / directory / f"{safe_identity(identity)}.json"


def empty_coverage_meta(*, result_count: int = 0) -> dict[str, Any]:
    return {
        "schema_version": INDEX_SCHEMA_VERSION,
        "coverage": "complete" if result_count == 0 else "incomplete",
        "generation": 1,
        "result_count": result_count,
        "indexed_count": 0 if result_count else 0,
        "migration_cursor": "",
        "updated_at": utc_now_iso(),
        "repair_reason": "",
    }


def identity_record(result: EscrowResult, *, workspace_id: str = "") -> dict[str, Any]:
    execution_id = result.execution_id or result.task_id
    return {
        "result_id": result.result_id,
        "execution_id": execution_id,
        "task_id": result.task_id,
        "attempt_id": result.attempt_id,
        "parent_task_id": result.parent_task_id or "",
        "trigger_turn_id": result.trigger_turn_id,
        "session_id": result.session_id,
        "workspace_id": workspace_id,
        "created_at": result.created_at.isoformat() if result.created_at else "",
    }


def load_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise EscrowIndexError(f"escrow index is corrupt: {path.name}", code="RESULT_INDEX_CORRUPT") from exc
    except OSError as exc:
        raise EscrowIndexError(f"escrow index is unreadable: {path.name}", code="RESULT_INDEX_UNREADABLE") from exc
    if not isinstance(payload, dict):
        raise EscrowIndexError(f"escrow index is corrupt: {path.name}", code="RESULT_INDEX_CORRUPT")
    return payload


def result_ids_from_index(payload: dict[str, Any]) -> list[str]:
    if "result_ids" in payload:
        values = payload.get("result_ids") or []
        if not isinstance(values, list) or any(not isinstance(item, str) or not item for item in values):
            raise EscrowIndexError("escrow index result_ids are invalid", code="RESULT_INDEX_CORRUPT")
        return list(dict.fromkeys(values))
    result_id = payload.get("result_id")
    if isinstance(result_id, str) and result_id:
        return [result_id]
    return []


def merge_result_id(existing: Iterable[str], result_id: str) -> list[str]:
    rows = [item for item in existing if item]
    if result_id not in rows:
        rows.append(result_id)
    return rows


def lookup_payload(
    *,
    status: EscrowIndexStatus,
    identity: str,
    identity_kind: str,
    results: list[EscrowResult] | None = None,
    records_inspected: int = 0,
    coverage: str = "",
    error_code: str = "",
    error_message: str = "",
) -> EscrowIndexLookup:
    return EscrowIndexLookup(
        status=status,
        identity=identity,
        identity_kind=identity_kind,
        results=results or [],
        records_inspected=records_inspected,
        coverage=coverage,
        error_code=error_code,
        error_message=error_message,
    )
