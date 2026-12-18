"""Process-scoped single-flight initialization recovery.

Recovery sharing is keyed by execution-store identity and recovery namespace.
A boolean skip flag is not used: callers join an in-flight operation and only
observe success after that operation completes.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Callable, TypeVar

T = TypeVar("T")


class InitializationRecoveryState(str, Enum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    INVALIDATED = "invalidated"


@dataclass
class _DomainRecord:
    state: InitializationRecoveryState = InitializationRecoveryState.NOT_STARTED
    condition: threading.Condition = field(default_factory=threading.Condition)
    result: object | None = None
    error: BaseException | None = None
    invocation_count: int = 0
    join_count: int = 0


_GUARD = threading.Lock()
_DOMAINS: dict[tuple[str, str], _DomainRecord] = {}


def recovery_domain_key(store_root: Path | str, namespace: str = "execution") -> tuple[str, str]:
    root = Path(store_root).expanduser().resolve()
    return (str(root), str(namespace or "execution"))


def initialization_recovery_state(
    store_root: Path | str, namespace: str = "execution"
) -> InitializationRecoveryState:
    key = recovery_domain_key(store_root, namespace)
    with _GUARD:
        record = _DOMAINS.get(key)
        return record.state if record is not None else InitializationRecoveryState.NOT_STARTED


def initialization_recovery_stats(
    store_root: Path | str, namespace: str = "execution"
) -> dict[str, int | str]:
    key = recovery_domain_key(store_root, namespace)
    with _GUARD:
        record = _DOMAINS.get(key)
        if record is None:
            return {
                "state": InitializationRecoveryState.NOT_STARTED.value,
                "invocation_count": 0,
                "join_count": 0,
            }
        return {
            "state": record.state.value,
            "invocation_count": record.invocation_count,
            "join_count": record.join_count,
        }


def invalidate_initialization_recovery(store_root: Path | str, namespace: str = "execution") -> None:
    key = recovery_domain_key(store_root, namespace)
    with _GUARD:
        record = _DOMAINS.setdefault(key, _DomainRecord())
    with record.condition:
        if record.state is InitializationRecoveryState.IN_PROGRESS:
            return
        record.state = InitializationRecoveryState.INVALIDATED
        record.result = None
        record.error = None
        record.condition.notify_all()


def reset_initialization_recovery_for_tests() -> None:
    with _GUARD:
        _DOMAINS.clear()


def run_initialization_recovery(
    store_root: Path | str,
    operation: Callable[[], T],
    *,
    namespace: str = "execution",
) -> T:
    """Run initialization recovery once per process and recovery domain.

    Concurrent callers join the in-flight operation. A failed operation stays
    failed until a later caller retries. Success is recorded only after the
    operation returns.
    """
    key = recovery_domain_key(store_root, namespace)
    with _GUARD:
        record = _DOMAINS.setdefault(key, _DomainRecord())

    with record.condition:
        while record.state is InitializationRecoveryState.IN_PROGRESS:
            record.join_count += 1
            record.condition.wait()
        if record.state is InitializationRecoveryState.SUCCEEDED:
            record.join_count += 1
            return record.result  # type: ignore[return-value]
        record.state = InitializationRecoveryState.IN_PROGRESS
        record.error = None
        record.invocation_count += 1

    try:
        result = operation()
    except BaseException as exc:
        with record.condition:
            record.state = InitializationRecoveryState.FAILED
            record.error = exc
            record.result = None
            record.condition.notify_all()
        raise

    with record.condition:
        record.state = InitializationRecoveryState.SUCCEEDED
        record.result = result
        record.error = None
        record.condition.notify_all()
    return result
