"""Atomic local persistence for supervised executions.

The interface deliberately exposes domain objects rather than filesystem paths so
a transactional database backend can implement the same contract later.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import re
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterator, NamedTuple, Protocol, TypeVar

from mana_agent.execution_supervisor.errors import (
    ConcurrentUpdateError,
    EscrowConflictError,
    EscrowCorruptError,
    EscrowError,
    EscrowIncompatibleVersionError,
    EscrowIndexError,
    EscrowNotFoundError,
    TaskNotFoundError,
)
from mana_agent.execution_supervisor.escrow_index import (
    INDEX_DIRECTORIES,
    MIGRATION_BATCH_SIZE,
    empty_coverage_meta,
    identity_record,
    index_path,
    load_json,
    lookup_payload,
    merge_result_id,
    result_ids_from_index,
    safe_identity,
    utc_now_iso,
)
from mana_agent.execution_supervisor.models import (
    AttemptRecord,
    ActionRecord,
    CheckpointRecord,
    EscrowIndexLookup,
    EscrowIndexStatus,
    EscrowResult,
    ExecutionEvent,
    RecoveryInterventionRecord,
    ResultAcknowledgement,
    TaskRecord,
)
from mana_agent.utils.redaction import redact_secrets

if os.name == "nt":  # pragma: no cover - Windows CI
    import msvcrt
else:  # pragma: no cover - platform branch
    import fcntl

T = TypeVar("T")
_SAFE_TOKEN_HASH = re.compile(r"^sha256:[0-9a-f]{64}$")
# Bind the primitive at module import so tests or platform adapters that patch
# another module's ``os.replace`` do not accidentally intercept supervisor
# persistence. Supervisor-specific fault injection patches this callable.
_atomic_replace = os.replace


class _ResultIdentity(NamedTuple):
    task_id: str
    execution_id: str
    parent_task_id: str | None


class _ResultFile(NamedTuple):
    version: tuple[int, int, int, int, int]
    identity: _ResultIdentity


def _redact_for_persistence(payload):
    from mana_agent.utils.tool_results import json_safe_tool_payload

    normalized = json_safe_tool_payload(payload)
    safe = redact_secrets(normalized)

    def restore_hashes(original, redacted) -> None:
        if isinstance(original, dict) and isinstance(redacted, dict):
            for key, value in original.items():
                if (
                    key in {"lease_token", "lease_token_hash", "idempotency_key"}
                    and (value == "" or (isinstance(value, str) and _SAFE_TOKEN_HASH.fullmatch(value)))
                ):
                    redacted[key] = value
                elif key in redacted:
                    restore_hashes(value, redacted[key])
        elif isinstance(original, list) and isinstance(redacted, list):
            for source, target in zip(original, redacted):
                restore_hashes(source, target)

    restore_hashes(normalized, safe)
    return json_safe_tool_payload(safe)


class ExecutionStore(Protocol):
    def create_task(self, task: TaskRecord) -> TaskRecord: ...
    def get_task(self, task_id: str) -> TaskRecord: ...
    def get_task_or_none(self, task_id: str) -> TaskRecord | None: ...
    def list_tasks(self, *, incomplete_only: bool = False) -> list[TaskRecord]: ...
    def list_expired(self, now: datetime) -> list[TaskRecord]: ...
    def compare_and_set(self, task: TaskRecord, expected_version: int) -> TaskRecord: ...
    def update_task(
        self, task_id: str, updater: Callable[[TaskRecord], T]
    ) -> tuple[TaskRecord, T]: ...
    def update_task_and_attempt(
        self, task_id: str, updater: Callable[[TaskRecord], AttemptRecord]
    ) -> tuple[TaskRecord, AttemptRecord]: ...
    def update_task_and_checkpoint(
        self, task_id: str, updater: Callable[[TaskRecord], CheckpointRecord | None]
    ) -> tuple[TaskRecord, CheckpointRecord | None]: ...
    def update_task_and_result(
        self, task_id: str, updater: Callable[[TaskRecord], EscrowResult]
    ) -> tuple[TaskRecord, EscrowResult]: ...
    def save_attempt(self, attempt: AttemptRecord) -> None: ...
    def save_recovery_intervention(self, intervention: RecoveryInterventionRecord) -> None: ...
    def get_recovery_intervention(self, intervention_id: str) -> RecoveryInterventionRecord | None: ...
    def recovery_interventions_for_task(self, task_id: str) -> list[RecoveryInterventionRecord]: ...
    def save_action(self, action: ActionRecord) -> None: ...
    def get_action(self, action_id: str) -> ActionRecord | None: ...
    def actions_for_task(self, task_id: str) -> list[ActionRecord]: ...
    def get_attempt(self, attempt_id: str) -> AttemptRecord | None: ...
    def save_checkpoint(self, checkpoint: CheckpointRecord) -> None: ...
    def get_checkpoint(self, checkpoint_id: str) -> CheckpointRecord | None: ...
    def checkpoints_for_task(self, task_id: str) -> list[CheckpointRecord]: ...
    def save_result(self, result: EscrowResult) -> None: ...
    def get_result(self, result_id: str) -> EscrowResult | None: ...
    def get_result_by_execution_id(self, execution_id: str) -> EscrowResult | None: ...
    def results_for_task(self, task_id: str) -> list[EscrowResult]: ...
    def results_for_turn(self, trigger_turn_id: str) -> list[EscrowResult]: ...
    def results_for_session(self, session_id: str) -> list[EscrowResult]: ...
    def unacknowledged_results(self, parent_task_id: str) -> list[EscrowResult]: ...
    def save_acknowledgement(self, acknowledgement: ResultAcknowledgement) -> None: ...
    def get_acknowledgement(self, result_id: str) -> ResultAcknowledgement | None: ...
    def save_artifact_manifest(self, task_id: str, payload: dict) -> None: ...
    def artifact_manifest(self, task_id: str) -> dict | None: ...
    def append_event(self, event: ExecutionEvent) -> None: ...
    def events_for_task(self, task_id: str, *, limit: int = 1000) -> list[dict]: ...



def _acquire_file_lock(handle) -> None:
    if os.name == "nt":  # pragma: no cover - Windows CI
        handle.seek(0)
        try:
            if not handle.read(1):
                handle.write(b"0")
                handle.flush()
        except (OSError, PermissionError):
            pass
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
    else:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)


def _release_file_lock(handle) -> None:
    if os.name == "nt":  # pragma: no cover - Windows CI
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


class _StorePathLock:
    """One reentrant thread and file lock for a canonical store path."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._mutex = threading.RLock()
        self._held = False

    @contextmanager
    def hold(self) -> Iterator[None]:
        with self._mutex:
            if self._held:
                # Only the same thread can reenter the mutex. A second file
                # descriptor would contend with this thread's existing lock.
                yield
                return
            with self.path.open("a+b") as handle:
                _acquire_file_lock(handle)
                self._held = True
                try:
                    yield
                finally:
                    self._held = False
                    _release_file_lock(handle)


_STORE_LOCKS_GUARD = threading.Lock()
_STORE_PATH_LOCKS: dict[Path, _StorePathLock] = {}


def _lock_for_store_path(path: Path) -> _StorePathLock:
    resolved = path.resolve()
    with _STORE_LOCKS_GUARD:
        lock = _STORE_PATH_LOCKS.get(resolved)
        if lock is None:
            lock = _STORE_PATH_LOCKS[resolved] = _StorePathLock(resolved)
        return lock


@contextmanager
def file_write_fence(path: Path) -> Iterator[None]:
    """Share the reentrant OS lock for a durable write fence."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock_for_store_path(path).hold():
        yield


def _retry_on_permission_error(operation: Callable[[], T]) -> T:
    """Allow a concurrent atomic replacement or read to release its Windows handle."""
    for attempt in range(5):
        try:
            return operation()
        except PermissionError:
            time.sleep(0.01 * (2**attempt))
    return operation()


def _read_task_record(path: Path) -> TaskRecord:
    content = _retry_on_permission_error(lambda: path.read_text(encoding="utf-8"))
    return TaskRecord.model_validate_json(content)


class LocalExecutionStore:
    """Cross-process, atomic JSON storage rooted below ``~/.mana/execution``."""

    _DIRECTORIES = (
        "tasks",
        "attempts",
        "recovery_interventions",
        "actions",
        "checkpoints",
        "results",
        *INDEX_DIRECTORIES,
        "acknowledgements",
        "artefacts",
        "events",
        "logs",
        "recovery_reconciliation",
    )

    def __init__(self, root: Path, *, max_log_bytes: int = 10 * 1024 * 1024) -> None:
        self.root = root.expanduser().resolve()
        self.max_log_bytes = max(4096, int(max_log_bytes))
        for name in self._DIRECTORIES:
            (self.root / name).mkdir(parents=True, exist_ok=True)
        self._lock_path = self.root / ".store.lock"
        try:
            if not self._lock_path.exists() or self._lock_path.stat().st_size == 0:
                self._lock_path.write_bytes(b"0")
        except OSError:
            pass
        self._store_lock = _lock_for_store_path(self._lock_path)
        self._result_files_lock = threading.Lock()
        self._result_files: dict[str, _ResultFile] = {}
        self._coverage_cache: tuple[tuple, str] | None = None
        self.last_index_lookup: EscrowIndexLookup | None = None
        self.index_repair_seconds: float = 0.0
        self.result_records_inspected: int = 0
        with self.locked():
            if self._meta_path().is_file() or self._json_count(self.root / "results"):
                self._ensure_result_index_unlocked()
            else:
                self._write_index_meta_unlocked(empty_coverage_meta(result_count=0))

    @contextmanager
    def locked(self) -> Iterator[None]:
        with self._store_lock.hold():
            yield

    @staticmethod
    def _atomic_write(path: Path, payload: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
        temporary = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                json.dump(_redact_for_persistence(payload), stream, sort_keys=True, ensure_ascii=False, default=str)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            _retry_on_permission_error(lambda: _atomic_replace(temporary, path))
            if os.name != "nt":  # directory fsync makes the rename crash-durable
                directory_descriptor = os.open(path.parent, os.O_RDONLY)
                try:
                    os.fsync(directory_descriptor)
                finally:
                    os.close(directory_descriptor)
        finally:
            temporary.unlink(missing_ok=True)

    def _task_path(self, task_id: str) -> Path:
        return self.root / "tasks" / f"{task_id}.json"

    def create_task(self, task: TaskRecord) -> TaskRecord:
        with self.locked():
            path = self._task_path(task.task_id)
            if path.exists():
                existing = _read_task_record(path)
                if existing.model_dump(mode="json") == task.model_dump(mode="json"):
                    return existing
                raise ConcurrentUpdateError(f"execution task already exists: {task.task_id}")
            self._atomic_write(path, task.model_dump(mode="json"))
        return task

    def get_task(self, task_id: str) -> TaskRecord:
        path = self._task_path(task_id)
        if not path.is_file():
            raise TaskNotFoundError(f"unknown execution task: {task_id}")
        try:
            return _read_task_record(path)
        except (ValueError, OSError) as exc:
            raise TaskNotFoundError(f"execution task is unreadable: {task_id}") from exc

    def get_task_or_none(self, task_id: str) -> TaskRecord | None:
        try:
            return self.get_task(task_id)
        except TaskNotFoundError:
            return None

    def list_tasks(self, *, incomplete_only: bool = False) -> list[TaskRecord]:
        from mana_agent.execution_supervisor.models import TERMINAL_STATES

        rows: list[TaskRecord] = []
        for path in sorted((self.root / "tasks").glob("*.json")):
            try:
                task = _read_task_record(path)
            except (ValueError, OSError) as exc:
                raise ConcurrentUpdateError(
                    f"execution task record is unreadable; recovery stopped: {path.name}"
                ) from exc
            if not incomplete_only or task.state not in TERMINAL_STATES:
                rows.append(task)
        return sorted(rows, key=lambda item: (item.created_at, item.task_id))

    def list_expired(self, now: datetime) -> list[TaskRecord]:
        return [
            task
            for task in self.list_tasks(incomplete_only=True)
            if task.lease_expires_at is not None and task.lease_expires_at <= now
        ]

    def compare_and_set(self, task: TaskRecord, expected_version: int) -> TaskRecord:
        with self.locked():
            current = self.get_task(task.task_id)
            if current.state_version != expected_version:
                raise ConcurrentUpdateError(
                    f"task {task.task_id} changed concurrently: expected version "
                    f"{expected_version}, found {current.state_version}"
                )
            task.state_version = expected_version + 1
            self._atomic_write(self._task_path(task.task_id), task.model_dump(mode="json"))
        return task

    def update_task(self, task_id: str, updater: Callable[[TaskRecord], T]) -> tuple[TaskRecord, T]:
        with self.locked():
            task = self.get_task(task_id)
            version = task.state_version
            result = updater(task)
            task.state_version = version + 1
            self._atomic_write(self._task_path(task_id), task.model_dump(mode="json"))
            return task, result

    def update_task_and_attempt(
        self, task_id: str, updater: Callable[[TaskRecord], AttemptRecord]
    ) -> tuple[TaskRecord, AttemptRecord]:
        with self.locked():
            task = self.get_task(task_id)
            version = task.state_version
            attempt = updater(task)
            task.state_version = version + 1
            self._atomic_write(
                self.root / "attempts" / f"{attempt.attempt_id}.json",
                attempt.model_dump(mode="json"),
            )
            self._atomic_write(self._task_path(task_id), task.model_dump(mode="json"))
            return task, attempt

    def update_task_and_checkpoint(
        self, task_id: str, updater: Callable[[TaskRecord], CheckpointRecord | None]
    ) -> tuple[TaskRecord, CheckpointRecord | None]:
        with self.locked():
            task = self.get_task(task_id)
            version = task.state_version
            checkpoint = updater(task)
            if checkpoint is not None:
                task.state_version = version + 1
                self._atomic_write(
                    self.root / "checkpoints" / f"{checkpoint.checkpoint_id}.json",
                    checkpoint.model_dump(mode="json"),
                )
                self._atomic_write(self._task_path(task_id), task.model_dump(mode="json"))
            return task, checkpoint

    def update_task_and_result(
        self, task_id: str, updater: Callable[[TaskRecord], EscrowResult]
    ) -> tuple[TaskRecord, EscrowResult]:
        with self.locked():
            task = self.get_task(task_id)
            version = task.state_version
            result = updater(task)
            task.state_version = version + 1
            # Result escrow is durable before the task advertises result availability.
            previous = None
            previous_path = self.root / "results" / f"{result.result_id}.json"
            if previous_path.is_file():
                try:
                    previous = self.get_result(result.result_id)
                except (EscrowCorruptError, EscrowIncompatibleVersionError):
                    previous = None
            self._atomic_write(
                self.root / "results" / f"{result.result_id}.json",
                result.model_dump(mode="json"),
            )
            if previous is not None:
                self._unindex_result_unlocked(previous)
            self._index_result_unlocked(result)
            self._atomic_write(self._task_path(task_id), task.model_dump(mode="json"))
            return task, result

    def save_attempt(self, attempt: AttemptRecord) -> None:
        with self.locked():
            self._atomic_write(
                self.root / "attempts" / f"{attempt.attempt_id}.json",
                attempt.model_dump(mode="json"),
            )

    def save_recovery_intervention(self, intervention: RecoveryInterventionRecord) -> None:
        with self.locked():
            self._atomic_write(
                self.root / "recovery_interventions" / f"{intervention.intervention_id}.json",
                intervention.model_dump(mode="json"),
            )

    def get_recovery_intervention(
        self, intervention_id: str
    ) -> RecoveryInterventionRecord | None:
        if not intervention_id:
            return None
        path = self.root / "recovery_interventions" / f"{intervention_id}.json"
        if not path.is_file():
            return None
        try:
            return RecoveryInterventionRecord.model_validate_json(
                path.read_text(encoding="utf-8")
            )
        except (ValueError, OSError):
            return None

    def recovery_interventions_for_task(
        self, task_id: str
    ) -> list[RecoveryInterventionRecord]:
        rows: list[RecoveryInterventionRecord] = []
        for path in (self.root / "recovery_interventions").glob("*.json"):
            try:
                item = RecoveryInterventionRecord.model_validate_json(
                    path.read_text(encoding="utf-8")
                )
            except (ValueError, OSError):
                continue
            if item.task_id == task_id:
                rows.append(item)
        return sorted(rows, key=lambda item: (item.created_at, item.intervention_id))

    def save_action(self, action: ActionRecord) -> None:
        with self.locked():
            self._atomic_write(
                self.root / "actions" / f"{action.action_id}.json",
                action.model_dump(mode="json"),
            )

    def get_action(self, action_id: str) -> ActionRecord | None:
        path = self.root / "actions" / f"{action_id}.json"
        if not path.is_file():
            return None
        try:
            return ActionRecord.model_validate_json(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            return None

    def actions_for_task(self, task_id: str) -> list[ActionRecord]:
        rows: list[ActionRecord] = []
        for path in (self.root / "actions").glob("*.json"):
            try:
                item = ActionRecord.model_validate_json(path.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                continue
            if item.execution_id == task_id:
                rows.append(item)
        return sorted(rows, key=lambda item: (item.created_at, item.action_id))

    def get_attempt(self, attempt_id: str) -> AttemptRecord | None:
        path = self.root / "attempts" / f"{attempt_id}.json"
        if not path.is_file():
            return None
        try:
            return AttemptRecord.model_validate_json(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            return None

    def save_checkpoint(self, checkpoint: CheckpointRecord) -> None:
        with self.locked():
            self._atomic_write(
                self.root / "checkpoints" / f"{checkpoint.checkpoint_id}.json",
                checkpoint.model_dump(mode="json"),
            )

    def get_checkpoint(self, checkpoint_id: str) -> CheckpointRecord | None:
        path = self.root / "checkpoints" / f"{checkpoint_id}.json"
        if not path.is_file():
            return None
        try:
            return CheckpointRecord.model_validate_json(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            return None

    def checkpoints_for_task(self, task_id: str) -> list[CheckpointRecord]:
        rows: list[CheckpointRecord] = []
        for path in (self.root / "checkpoints").glob("*.json"):
            try:
                item = CheckpointRecord.model_validate_json(path.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                continue
            if item.task_id == task_id:
                rows.append(item)
        return sorted(rows, key=lambda item: (item.created_at, item.checkpoint_id))

    @staticmethod
    def _directory_stamp(path: Path) -> tuple | None:
        try:
            stamp = path.stat()
        except OSError:
            return None
        return stamp.st_dev, stamp.st_ino, stamp.st_mtime_ns, stamp.st_ctime_ns, stamp.st_size

    def recovery_checkpoints(self, task_ids: set[str]) -> Callable[[str], tuple[CheckpointRecord | None, int]]:
        """Scan checkpoint history once per stable recovery snapshot."""
        directory = self.root / "checkpoints"
        snapshot: dict[str, tuple[CheckpointRecord, int]] = {}
        generation = None

        def latest(task_id: str) -> tuple[CheckpointRecord | None, int]:
            nonlocal generation, snapshot
            with self.locked():
                observed = self._directory_stamp(directory)
                if generation is None or observed != generation:
                    rows: dict[str, tuple[CheckpointRecord, int]] = {}
                    for path in directory.glob("*.json"):
                        item = self.get_checkpoint(path.stem)
                        if item is None or item.task_id not in task_ids:
                            continue
                        previous, count = rows.get(item.task_id, (item, 0))
                        newest = max(previous, item, key=lambda row: (row.created_at, row.checkpoint_id))
                        rows[item.task_id] = newest, count + 1
                    snapshot = rows
                    generation = observed if self._directory_stamp(directory) == observed else None
                return snapshot.get(task_id, (None, 0))

        return latest

    def save_result(self, result: EscrowResult) -> None:
        with self.locked():
            result_path = self.root / "results" / f"{result.result_id}.json"
            exec_id = result.execution_id or result.task_id
            exec_path = self.root / "results_by_execution" / f"{exec_id}.json"

            if result_path.is_file():
                try:
                    existing = self.get_result(result.result_id)
                    if existing is not None:
                        if (
                            existing.result_id == result.result_id
                            and (existing.execution_id == result.execution_id or existing.task_id == result.task_id)
                            and existing.attempt_id == result.attempt_id
                            and existing.attempt_generation == result.attempt_generation
                        ):
                            if existing.payload != result.payload and existing.result_kind == result.result_kind:
                                raise EscrowConflictError(
                                    f"Conflicting result payload for already persisted result {result.result_id}"
                                )
                        else:
                            raise EscrowConflictError(
                                f"Conflicting result write for result_id {result.result_id} (existing={existing.result_id})"
                            )
                except (EscrowCorruptError, EscrowIncompatibleVersionError):
                    pass

            if exec_path.is_file() and not result_path.is_file():
                try:
                    ids = result_ids_from_index(json.loads(exec_path.read_text(encoding="utf-8")))
                except (json.JSONDecodeError, OSError):
                    ids = []
                if ids:
                    existing, missing, _ = self._load_indexed_results(ids)
                    same_attempt = next((row for row in existing if row.attempt_id == result.attempt_id
                                         and row.attempt_generation == result.attempt_generation), None)
                    if (same_attempt is not None and same_attempt.task_id == result.task_id
                            and same_attempt.payload == result.payload and same_attempt.result_kind == result.result_kind):
                        return
                    task = self.get_task_or_none(result.task_id)
                    if (missing is not None or not result.attempt_id or task is None
                            or (task.attempt_id, task.attempt_generation) != (result.attempt_id, result.attempt_generation)
                            or any(row.task_id != result.task_id or row.attempt_generation >= result.attempt_generation
                                   for row in existing)):
                        raise EscrowConflictError(f"Conflicting result write for execution {exec_id}")

            previous = None
            if result_path.is_file():
                try:
                    previous = self.get_result(result.result_id)
                except (EscrowCorruptError, EscrowIncompatibleVersionError):
                    previous = None
            payload = _redact_for_persistence(result.model_dump(mode="json"))
            self._atomic_write(result_path, payload)
            if previous is not None:
                self._unindex_result_unlocked(previous)
            self._index_result_unlocked(result)

    def get_result(self, result_id: str) -> EscrowResult | None:
        if not result_id:
            return None
        path = self.root / "results" / f"{result_id}.json"
        if not path.is_file():
            return None
        try:
            content = path.read_text(encoding="utf-8")
        except OSError:
            return None
        try:
            raw = json.loads(content)
        except json.JSONDecodeError as exc:
            raise EscrowCorruptError(
                f"Escrow result {result_id} is corrupted JSON: {exc}"
            ) from exc
        if isinstance(raw, dict):
            version = raw.get("schema_version", 1)
            if isinstance(version, int) and version > 2:
                raise EscrowIncompatibleVersionError(
                    f"Escrow result {result_id} has unsupported schema version {version}"
                )
        try:
            return EscrowResult.model_validate(raw)
        except Exception as exc:
            if isinstance(exc, EscrowIncompatibleVersionError):
                raise
            raise EscrowCorruptError(
                f"Escrow result {result_id} failed validation: {exc}"
            ) from exc

    def _find_results(
        self, matches: Callable[[_ResultIdentity], bool], *, first_only: bool = False
    ) -> list[EscrowResult]:
        # Checkpoints frequently query active tasks with no result yet. Reuse
        # identities for unchanged files and load matching payloads from disk.
        with self._result_files_lock, os.scandir(self.root / "results") as entries:
            files = {entry.name[:-5]: entry for entry in entries if entry.name.endswith(".json")}
            for result_id in self._result_files.keys() - files.keys():
                del self._result_files[result_id]
            found: list[EscrowResult] = []
            for result_id, entry in files.items():
                try:
                    stat = entry.stat()
                except OSError:
                    continue
                version = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
                cached = self._result_files.get(result_id)
                if cached is not None and cached.version == version and not matches(cached.identity):
                    continue
                item = self.get_result(result_id)
                if item is None:
                    continue
                identity = _ResultIdentity(item.task_id, item.execution_id, item.parent_task_id)
                self._result_files[result_id] = _ResultFile(version, identity)
                if matches(identity):
                    found.append(item)
                    if first_only:
                        break
            return found

    def get_result_by_execution_id(self, execution_id: str) -> EscrowResult | None:
        lookup = self.lookup_results_for_execution(execution_id)
        return max(lookup.results, key=lambda item: (item.attempt_generation, item.created_at, item.result_id), default=None)

    def results_for_task(self, task_id: str) -> list[EscrowResult]:
        return self.lookup_results_for_task(task_id).results

    def results_for_turn(self, trigger_turn_id: str) -> list[EscrowResult]:
        return self._lookup_indexed("results_by_turn", trigger_turn_id, "turn").results

    def results_for_session(self, session_id: str) -> list[EscrowResult]:
        return self._lookup_indexed("results_by_session", session_id, "session").results

    def save_acknowledgement(self, acknowledgement: ResultAcknowledgement) -> None:
        with self.locked():
            self._atomic_write(
                self.root / "acknowledgements" / f"{acknowledgement.result_id}.json",
                acknowledgement.model_dump(mode="json"),
            )

    def get_acknowledgement(self, result_id: str) -> ResultAcknowledgement | None:
        if not result_id:
            return None
        path = self.root / "acknowledgements" / f"{result_id}.json"
        if not path.is_file():
            return None
        try:
            return ResultAcknowledgement.model_validate_json(
                path.read_text(encoding="utf-8")
            )
        except (ValueError, OSError):
            return None

    def unacknowledged_results(self, parent_task_id: str) -> list[EscrowResult]:
        lookup = self._lookup_indexed("results_by_parent", parent_task_id, "parent_task")
        rows = [
            item for item in lookup.results
            if item.acknowledged_at is None and self.get_acknowledgement(item.result_id) is None
        ]
        return sorted(rows, key=lambda item: (item.created_at, item.result_id))

    def lookup_results_for_task(self, task_id: str, *, workspace_id: str = "") -> EscrowIndexLookup:
        lookup = self._lookup_indexed("results_by_task", task_id, "task")
        if lookup.status is EscrowIndexStatus.CONFIRMED_ABSENCE:
            execution_lookup = self._lookup_indexed("results_by_execution", task_id, "execution")
            if execution_lookup.results:
                lookup = execution_lookup
        if workspace_id and lookup.results:
            filtered = [
                item for item in lookup.results
                if self._workspace_for_result(item) in {"", workspace_id}
            ]
            if not filtered:
                lookup = lookup_payload(
                    status=EscrowIndexStatus.CONFIRMED_ABSENCE,
                    identity=task_id,
                    identity_kind="task",
                    coverage=lookup.coverage,
                    records_inspected=lookup.records_inspected,
                )
            else:
                lookup = lookup.model_copy(update={"results": filtered})
        self.last_index_lookup = lookup
        return lookup

    def lookup_results_for_execution(self, execution_id: str) -> EscrowIndexLookup:
        if not execution_id:
            lookup = lookup_payload(
                status=EscrowIndexStatus.CONFIRMED_ABSENCE,
                identity="",
                identity_kind="execution",
            )
            self.last_index_lookup = lookup
            return lookup
        lookup = self._lookup_indexed("results_by_execution", execution_id, "execution")
        if lookup.status is EscrowIndexStatus.CONFIRMED_ABSENCE:
            task_lookup = self._lookup_indexed("results_by_task", execution_id, "task")
            if task_lookup.results:
                lookup = task_lookup
            else:
                try:
                    direct = self.get_result(execution_id)
                except (EscrowCorruptError, EscrowIncompatibleVersionError):
                    raise
                if direct is not None and execution_id in {direct.execution_id, direct.task_id, direct.result_id}:
                    lookup = lookup_payload(
                        status=EscrowIndexStatus.HIT,
                        identity=execution_id,
                        identity_kind="execution",
                        results=[direct],
                        records_inspected=1,
                        coverage=task_lookup.coverage,
                    )
        self.last_index_lookup = lookup
        return lookup

    def lookup_results_for_attempt(self, attempt_id: str) -> EscrowIndexLookup:
        lookup = self._lookup_indexed("results_by_attempt", attempt_id, "attempt")
        self.last_index_lookup = lookup
        return lookup

    def ensure_result_index(self) -> dict:
        started = time.perf_counter()
        with self.locked():
            meta = self._ensure_result_index_unlocked()
        self.index_repair_seconds = time.perf_counter() - started
        return meta

    def _meta_path(self) -> Path:
        return self.root / "results_index_meta.json"

    def _result_file_ids(self) -> list[str]:
        results_dir = self.root / "results"
        if not results_dir.is_dir():
            return []
        return sorted(path.stem for path in results_dir.glob("*.json"))

    def _read_index_meta_unlocked(self) -> dict:
        path = self._meta_path()
        if not path.is_file():
            return empty_coverage_meta(result_count=self._json_count(self.root / "results"))
        try:
            payload = load_json(path)
        except EscrowIndexError:
            meta = empty_coverage_meta(result_count=self._json_count(self.root / "results"))
            meta["coverage"] = "corrupt"
            meta["repair_reason"] = "results_index_meta_corrupt"
            return meta
        payload.setdefault("schema_version", 1)
        payload.setdefault("coverage", "incomplete")
        payload.setdefault("generation", 1)
        payload.setdefault("result_count", 0)
        payload.setdefault("indexed_count", 0)
        payload.setdefault("migration_cursor", "")
        payload.setdefault("repair_reason", "")
        return payload

    def _write_index_meta_unlocked(self, meta: dict) -> None:
        self._coverage_cache = None
        meta = dict(meta)
        meta["updated_at"] = utc_now_iso()
        self._atomic_write(self._meta_path(), meta)

    @staticmethod
    def _json_count(directory: Path) -> int:
        try:
            with os.scandir(directory) as entries:
                return sum(os.path.normcase(entry.name).endswith(".json") for entry in entries)
        except FileNotFoundError:
            return 0

    def _coverage_status_unlocked(self, *, fresh: bool = False, meta: dict | None = None) -> str:
        paths = (self._meta_path(), self.root / "results", *(self.root / name for name in INDEX_DIRECTORIES))
        signature = tuple(self._directory_stamp(path) for path in paths)
        if not fresh and self._coverage_cache is not None and self._coverage_cache[0] == signature:
            return self._coverage_cache[1]
        if meta is None:
            meta = self._read_index_meta_unlocked()
        if meta.get("coverage") == "corrupt":
            return "corrupt"
        if meta.get("coverage") != "complete":
            return "incomplete"
        result_count = self._json_count(self.root / "results")
        if int(meta.get("result_count") or 0) != result_count:
            return "incomplete"
        if int(meta.get("indexed_count") or 0) != result_count:
            return "incomplete"
        expected_counts = meta.get("index_counts") or {}
        if expected_counts:
            for directory, expected in expected_counts.items():
                if directory not in INDEX_DIRECTORIES or int(expected) != self._json_count(self.root / directory):
                    return "incomplete"
        if None not in signature and tuple(self._directory_stamp(path) for path in paths) == signature:
            self._coverage_cache = signature, "complete"
        return "complete"

    def _ensure_result_index_unlocked(self) -> dict:
        meta = self._read_index_meta_unlocked()
        coverage = self._coverage_status_unlocked(fresh=True, meta=meta)
        if coverage == "complete":
            return meta
        inventory_drift = meta.get("coverage") == "complete"
        result_ids = self._result_file_ids()
        meta["coverage"] = "migrating" if coverage != "corrupt" else "corrupt"
        meta["result_count"] = len(result_ids)
        meta["repair_reason"] = meta.get("repair_reason") or (
            "corrupt_index" if coverage == "corrupt" else "legacy_or_incomplete_coverage"
        )
        self._write_index_meta_unlocked(meta)
        cursor = str(meta.get("migration_cursor") or "")
        pending = [result_id for result_id in result_ids if result_id > cursor]
        indexed = int(meta.get("indexed_count") or 0)
        processed = 0
        for result_id in pending:
            item = self.get_result(result_id)
            self.result_records_inspected += 1
            if item is None:
                raise EscrowIndexError(
                    f"escrow result disappeared during index migration: {result_id}",
                    code="RESULT_INDEX_MISSING_RESULT",
                )
            self._index_result_unlocked(item, update_meta=False)
            cursor = result_id
            indexed += 1
            processed += 1
            if processed >= MIGRATION_BATCH_SIZE:
                meta["migration_cursor"] = cursor
                meta["indexed_count"] = min(indexed, len(result_ids))
                meta["coverage"] = "migrating"
                self._write_index_meta_unlocked(meta)
                processed = 0
        # Finish remaining coverage, including a rebuild when counts drifted.
        if (inventory_drift or coverage == "corrupt" or int(meta.get("indexed_count") or 0) != len(result_ids)
                or cursor != (result_ids[-1] if result_ids else "")):
            indexed = 0
            for result_id in result_ids:
                item = self.get_result(result_id)
                self.result_records_inspected += 1
                if item is None:
                    raise EscrowIndexError(
                        f"escrow result disappeared during index repair: {result_id}",
                        code="RESULT_INDEX_MISSING_RESULT",
                    )
                self._index_result_unlocked(item, update_meta=False)
                indexed += 1
        meta.update(
            {
                "coverage": "complete",
                "generation": int(meta.get("generation") or 1) + 1,
                "result_count": len(result_ids),
                "indexed_count": len(result_ids),
                "migration_cursor": result_ids[-1] if result_ids else "",
                "repair_reason": "",
                "index_counts": self._index_file_counts_unlocked(),
            }
        )
        self._write_index_meta_unlocked(meta)
        return meta

    def _index_file_counts_unlocked(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for directory in INDEX_DIRECTORIES:
            path = self.root / directory
            counts[directory] = len(list(path.glob("*.json"))) if path.is_dir() else 0
        return counts

    def _workspace_for_result(self, result: EscrowResult) -> str:
        task = self.get_task_or_none(result.task_id)
        if task is not None and task.workspace_id:
            return task.workspace_id
        return ""

    def _write_multi_index_unlocked(self, directory: str, identity: str, record: dict) -> None:
        if not identity:
            return
        path = index_path(self.root, directory, identity)
        existing_ids: list[str] = []
        if path.is_file():
            try:
                existing_ids = result_ids_from_index(load_json(path))
            except EscrowIndexError:
                path.unlink(missing_ok=True)
                existing_ids = []
        payload = {
            **record,
            "result_ids": merge_result_id(existing_ids, record["result_id"]),
        }
        self._atomic_write(path, payload)

    def _remove_result_id_from_index_unlocked(self, directory: str, identity: str, result_id: str) -> None:
        if not identity:
            return
        path = index_path(self.root, directory, identity)
        if not path.is_file():
            return
        try:
            payload = load_json(path)
            remaining = [item for item in result_ids_from_index(payload) if item != result_id]
        except EscrowIndexError:
            path.unlink(missing_ok=True)
            return
        if remaining:
            payload["result_ids"] = remaining
            if payload.get("result_id") == result_id:
                payload["result_id"] = remaining[-1]
            self._atomic_write(path, payload)
        else:
            path.unlink(missing_ok=True)

    def _unindex_result_unlocked(self, result: EscrowResult) -> None:
        record = identity_record(result, workspace_id=self._workspace_for_result(result))
        execution_id = record["execution_id"]
        self._remove_result_id_from_index_unlocked("results_by_execution", execution_id, result.result_id)
        self._remove_result_id_from_index_unlocked("results_by_task", result.task_id, result.result_id)
        if result.attempt_id:
            self._remove_result_id_from_index_unlocked("results_by_attempt", result.attempt_id, result.result_id)
        if result.parent_task_id:
            self._remove_result_id_from_index_unlocked("results_by_parent", result.parent_task_id, result.result_id)
        if result.trigger_turn_id:
            self._remove_result_id_from_index_unlocked("results_by_turn", result.trigger_turn_id, result.result_id)
        if result.session_id:
            self._remove_result_id_from_index_unlocked("results_by_session", result.session_id, result.result_id)
        if record["workspace_id"]:
            self._remove_result_id_from_index_unlocked("results_by_workspace", record["workspace_id"], result.result_id)

    def _index_result_unlocked(self, result: EscrowResult, *, update_meta: bool = True) -> None:
        record = identity_record(result, workspace_id=self._workspace_for_result(result))
        execution_id = record["execution_id"]
        self._write_multi_index_unlocked("results_by_execution", execution_id, record)
        self._write_multi_index_unlocked("results_by_task", result.task_id, record)
        if result.attempt_id:
            self._write_multi_index_unlocked("results_by_attempt", result.attempt_id, record)
        if result.parent_task_id:
            self._write_multi_index_unlocked("results_by_parent", result.parent_task_id, record)
        if result.trigger_turn_id:
            self._write_multi_index_unlocked("results_by_turn", result.trigger_turn_id, record)
        if result.session_id:
            self._write_multi_index_unlocked("results_by_session", result.session_id, record)
        if record["workspace_id"]:
            self._write_multi_index_unlocked("results_by_workspace", record["workspace_id"], record)
        if update_meta:
            meta = self._read_index_meta_unlocked()
            result_ids = self._result_file_ids()
            meta["result_count"] = len(result_ids)
            if meta.get("coverage") in {"complete", None, ""} or not self._meta_path().is_file():
                meta["coverage"] = "complete"
                meta["indexed_count"] = len(result_ids)
                meta["index_counts"] = self._index_file_counts_unlocked()
                meta["repair_reason"] = ""
            meta["generation"] = int(meta.get("generation") or 1) + 1
            self._write_index_meta_unlocked(meta)

    def _load_indexed_results(self, result_ids: list[str]) -> tuple[list[EscrowResult], EscrowIndexStatus | None, int]:
        rows: list[EscrowResult] = []
        inspected = 0
        for result_id in result_ids:
            inspected += 1
            self.result_records_inspected += 1
            try:
                item = self.get_result(result_id)
            except (EscrowCorruptError, EscrowIncompatibleVersionError):
                raise
            if item is None:
                return rows, EscrowIndexStatus.MISSING_REFERENCED_RESULT, inspected
            rows.append(item)
        rows.sort(key=lambda item: (item.created_at, item.result_id))
        return rows, None, inspected

    def _lookup_indexed(self, directory: str, identity: str, identity_kind: str) -> EscrowIndexLookup:
        if not identity:
            return lookup_payload(
                status=EscrowIndexStatus.CONFIRMED_ABSENCE,
                identity="",
                identity_kind=identity_kind,
            )
        try:
            safe_identity(identity)
        except EscrowIndexError as exc:
            raise EscrowIndexError(str(exc), code=exc.code) from exc

        def resolve() -> EscrowIndexLookup:
            path = index_path(self.root, directory, identity)
            # A negative answer needs fresh inventory coverage, including on
            # filesystems with coarse directory timestamps.
            indexed = path.is_file()
            coverage = self._coverage_status_unlocked(fresh=not indexed)
            if indexed and not path.is_file():
                coverage = self._coverage_status_unlocked(fresh=True)
                indexed = False
            if coverage != "complete":
                self._ensure_result_index_unlocked()
                coverage = self._coverage_status_unlocked(fresh=True)
            if coverage != "complete":
                return lookup_payload(
                    status=EscrowIndexStatus.INCOMPLETE_COVERAGE
                    if coverage != "corrupt"
                    else EscrowIndexStatus.CORRUPT_INDEX,
                    identity=identity,
                    identity_kind=identity_kind,
                    coverage=coverage,
                    error_code="RESULT_INDEX_INCOMPLETE",
                    error_message="escrow index coverage is incomplete; absence is not confirmed",
                )
            if not path.is_file():
                # Coverage may have been cached for a path that disappeared
                # after the first stat. Confirm the negative with a fresh scan.
                if indexed and self._coverage_status_unlocked(fresh=True) != "complete":
                    raise EscrowIndexError("escrow coverage changed during lookup", code="RESULT_INDEX_INCOMPLETE")
                return lookup_payload(
                    status=EscrowIndexStatus.CONFIRMED_ABSENCE,
                    identity=identity,
                    identity_kind=identity_kind,
                    coverage=coverage,
                )
            try:
                payload = load_json(path)
                result_ids = result_ids_from_index(payload)
                if not result_ids:
                    raise EscrowIndexError("escrow index entry is empty", code="RESULT_INDEX_CORRUPT")
            except EscrowIndexError:
                meta = self._read_index_meta_unlocked()
                meta["coverage"] = "corrupt"
                meta["repair_reason"] = "corrupt_index_entry"
                self._write_index_meta_unlocked(meta)
                path.unlink(missing_ok=True)
                self._ensure_result_index_unlocked()
                coverage = self._coverage_status_unlocked(fresh=True)
                if coverage != "complete":
                    raise EscrowIndexError("escrow coverage is incomplete after repair", code="RESULT_INDEX_INCOMPLETE")
                if not path.is_file():
                    return lookup_payload(
                        status=EscrowIndexStatus.CONFIRMED_ABSENCE,
                        identity=identity,
                        identity_kind=identity_kind,
                        coverage=coverage,
                    )
                payload = load_json(path)
                result_ids = result_ids_from_index(payload)
            rows, missing_status, inspected = self._load_indexed_results(result_ids)
            if missing_status is not None:
                self._ensure_result_index_unlocked()
                if path.is_file():
                    result_ids = result_ids_from_index(load_json(path))
                    rows, missing_status, inspected = self._load_indexed_results(result_ids)
                if missing_status is not None:
                    return lookup_payload(
                        status=missing_status,
                        identity=identity,
                        identity_kind=identity_kind,
                        results=rows,
                        records_inspected=inspected,
                        coverage=self._coverage_status_unlocked(),
                        error_code="RESULT_INDEX_MISSING_RESULT",
                        error_message="indexed escrow result is missing",
                    )
            if not rows:
                raise EscrowIndexError("escrow index entry has no valid payloads", code="RESULT_INDEX_CORRUPT")
            stale = [
                item for item in rows
                if identity_kind == "task" and identity not in {item.task_id, item.execution_id}
                or identity_kind == "execution" and identity not in {item.execution_id, item.task_id, item.result_id}
                or identity_kind == "attempt" and item.attempt_id != identity
            ]
            if stale:
                return lookup_payload(
                    status=EscrowIndexStatus.STALE_INDEX_ENTRY,
                    identity=identity,
                    identity_kind=identity_kind,
                    results=rows,
                    records_inspected=inspected,
                    coverage=coverage,
                    error_code="RESULT_INDEX_STALE",
                    error_message="indexed escrow identity does not match the stored result",
                )
            return lookup_payload(
                status=EscrowIndexStatus.HIT,
                identity=identity,
                identity_kind=identity_kind,
                results=rows,
                records_inspected=inspected,
                coverage=coverage,
            )

        with self.locked():
            lookup = resolve()
        if lookup.status in {
            EscrowIndexStatus.INCOMPLETE_COVERAGE,
            EscrowIndexStatus.CORRUPT_INDEX,
            EscrowIndexStatus.MISSING_REFERENCED_RESULT,
            EscrowIndexStatus.STALE_INDEX_ENTRY,
        }:
            raise EscrowIndexError(
                lookup.error_message or f"escrow index lookup failed for {identity_kind} {identity}",
                code=lookup.error_code or "RESULT_INDEX_ERROR",
            )
        self.last_index_lookup = lookup
        return lookup

    def save_recovery_fingerprint(self, task_id: str, payload: dict) -> None:
        with self.locked():
            self._atomic_write(
                self.root / "recovery_reconciliation" / f"{safe_identity(task_id)}.json",
                payload,
            )

    def get_recovery_fingerprint(self, task_id: str) -> dict | None:
        path = self.root / "recovery_reconciliation" / f"{task_id}.json"
        if not path.is_file():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None
        return payload if isinstance(payload, dict) else None

    def save_artifact_manifest(self, task_id: str, payload: dict) -> None:
        with self.locked():
            self._atomic_write(self.root / "artefacts" / f"{task_id}.json", payload)

    def artifact_manifest(self, task_id: str) -> dict | None:
        path = self.root / "artefacts" / f"{task_id}.json"
        if not path.is_file():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None
        return payload if isinstance(payload, dict) else None

    def append_event(self, event: ExecutionEvent) -> None:
        payload = _redact_for_persistence(event.model_dump(mode="json"))
        line = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str) + "\n"
        task_path = self.root / "events" / f"{event.task_id}.jsonl"
        all_path = self.root / "logs" / "execution.jsonl"
        with self.locked():
            for path in (task_path, all_path):
                if path.exists() and path.stat().st_size + len(line.encode("utf-8")) > self.max_log_bytes:
                    rotated = path.with_suffix(path.suffix + ".1")
                    rotated.unlink(missing_ok=True)
                    os.replace(path, rotated)
                with path.open("a", encoding="utf-8") as stream:
                    stream.write(line)
                    stream.flush()
                    os.fsync(stream.fileno())

    def events_for_task(self, task_id: str, *, limit: int = 1000) -> list[dict]:
        path = self.root / "events" / f"{task_id}.jsonl"
        if not path.is_file():
            return []
        rows: list[dict] = []
        for line in path.read_text(encoding="utf-8").splitlines()[-max(1, limit):]:
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                rows.append(payload)
        return rows
