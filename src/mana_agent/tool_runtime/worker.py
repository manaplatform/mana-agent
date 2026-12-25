"""Bind a worker transport envelope to the parent's exact admitted call."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import hmac
import json
from typing import Any


def worker_proof(key: str, operation: dict[str, Any]) -> str:
    if not key:
        raise PermissionError("Worker operation has no parent admission key")
    encoded = json.dumps(operation, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return hmac.new(key.encode(), encoded, hashlib.sha256).hexdigest()


def validate_worker_proof(key: str, envelope: dict[str, Any]) -> dict[str, Any]:
    operation = envelope.get("operation")
    proof = envelope.get("proof")
    if not isinstance(operation, dict) or not isinstance(proof, str) or not hmac.compare_digest(
        worker_proof(key, operation), proof
    ):
        raise PermissionError("Worker operation lacks exact parent admission")
    expires = operation.get("deadline")
    if not isinstance(expires, str):
        raise PermissionError("Worker operation has an invalid admission deadline")
    try:
        deadline = datetime.fromisoformat(expires[:-1] + "+00:00" if expires.endswith("Z") else expires)
    except (ValueError, TypeError):
        raise PermissionError("Worker operation has an invalid admission deadline") from None
    if deadline.tzinfo is None or deadline <= datetime.now(timezone.utc):
        raise PermissionError("Worker operation admission expired")
    return operation
