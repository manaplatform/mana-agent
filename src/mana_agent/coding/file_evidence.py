"""File-based coding evidence under ~/.mana/repository/<repo-id>/evidence/."""

from __future__ import annotations

import ast
import json
import os
import re
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any, BinaryIO, Iterator, Literal
from weakref import WeakValueDictionary

from pydantic import BaseModel, ConfigDict, Field, field_validator

from mana_agent.repository_evidence.models import relative_source
from mana_agent.repository_evidence.observations import SourceSnapshot, source_revision, source_snapshot
from mana_agent.workspaces.paths import mana_home, repository_id_for_path
from mana_agent.workspaces.store import atomic_write_json

EvidenceStatus = Literal["current", "stale"]
ModifiedBy = Literal["agent", "external"] | None

_MAX_SUMMARY = 240
_MAX_SYMBOLS = 16
_MAX_NOTES = 8
_MAX_NOTE = 160
_MAX_CONTEXT_FILES = 6
_MAX_CONTEXT_CHARS = 1200
_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_PY_SYMBOL = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
_DECL = re.compile(
    r"^\s*(?:export\s+)?(?:async\s+)?(?:def|class|function|fn|func|pub\s+fn|struct|enum|interface|type)\s+"
    r"([A-Za-z_][A-Za-z0-9_]*)",
    re.M,
)
_C_FUNC = re.compile(
    r"^[A-Za-z_][\w\s\*]*\s+([A-Za-z_][A-Za-z0-9_]*)\s*\([^;]*\)\s*(?:\{.*)?\s*$",
    re.M,
)

_ASSIGNMENTS: dict[tuple[str, str], "AssignmentEvidence"] = {}
_ASSIGNMENTS_LOCK = threading.Lock()
_STORES: dict[tuple[str, str, str], "FileEvidenceStore"] = {}
_STORES_LOCK = threading.Lock()


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def evidence_root(repository_id: str) -> Path:
    identity = str(repository_id or "").strip()
    if not identity or "/" in identity or "\\" in identity or identity in {".", ".."}:
        raise ValueError("Repository evidence requires a canonical repository id")
    return mana_home() / "repository" / identity / "evidence"


def store_for(root: Path, repository_id: str | None = None) -> "FileEvidenceStore":
    checkout = Path(root).resolve()
    repo_id = repository_id or repository_id_for_path(checkout)
    key = (str(checkout), repo_id, str(mana_home()))
    with _STORES_LOCK:
        store = _STORES.get(key)
        if store is None:
            store = FileEvidenceStore(checkout, repo_id)
            _STORES[key] = store
        return store


def assignment_state(repository_id: str, task_id: str) -> "AssignmentEvidence":
    key = (str(repository_id), str(task_id or ""))
    with _ASSIGNMENTS_LOCK:
        state = _ASSIGNMENTS.get(key)
        if state is None:
            state = AssignmentEvidence()
            _ASSIGNMENTS[key] = state
        return state


class AssignmentEvidence:
    """Verified digests for the observed revisions in one coding assignment."""

    def __init__(self) -> None:
        self._revisions: dict[tuple[Path, str], tuple[tuple[int, ...], str]] = {}
        self._lock = threading.Lock()

    def digest(self, root: Path, path: str, revision: tuple[int, ...]) -> str | None:
        with self._lock:
            settled = self._revisions.get((root, path))
        return settled[1] if settled is not None and settled[0] == revision else None

    def remember(self, snapshot: SourceSnapshot) -> None:
        with self._lock:
            self._revisions[snapshot.checkout, snapshot.path] = (snapshot.revision, snapshot.digest)

    def forget(self, root: Path, path: str) -> None:
        with self._lock:
            self._revisions.pop((root, path), None)


class EvidenceConflict(RuntimeError):
    """A same-file evidence update did not match the stored hash."""


class FileEvidenceRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    status: EvidenceStatus
    last_read: str
    last_modified_by: Literal["agent", "external"] | None = None
    summary: str = Field(default="", max_length=_MAX_SUMMARY)
    symbols: list[str] = Field(default_factory=list, max_length=_MAX_SYMBOLS)
    notes: list[str] = Field(default_factory=list, max_length=_MAX_NOTES)
    updated_at: str

    _path = field_validator("path")(relative_source)

    @field_validator("status")
    @classmethod
    def known_status(cls, value: str) -> str:
        if value not in {"current", "stale"}:
            raise ValueError("Evidence status must be current or stale")
        return value

    @field_validator("symbols")
    @classmethod
    def bound_symbols(cls, values: list[str]) -> list[str]:
        cleaned = []
        for item in values:
            text = str(item).strip()
            if text and text not in cleaned:
                cleaned.append(text[:80])
            if len(cleaned) >= _MAX_SYMBOLS:
                break
        return cleaned

    @field_validator("notes")
    @classmethod
    def bound_notes(cls, values: list[str]) -> list[str]:
        return [str(item).strip()[:_MAX_NOTE] for item in values if str(item).strip()][:_MAX_NOTES]

    @field_validator("summary")
    @classmethod
    def bound_summary(cls, value: str) -> str:
        return str(value or "").strip()[:_MAX_SUMMARY]


def source_digest(root: Path, path: str) -> str | None:
    """Return the current source hash, or None when it cannot be verified."""
    try:
        revision = source_revision(root, path)
        from mana_agent.coding.read_share import coverage_for
        from mana_agent.services.activity_context import current_activity_context

        activity = current_activity_context()
        conversation = str(getattr(activity, "conversation_id", "") or "")
        index = coverage_for(str(Path(root).resolve()), conversation)
        identity = index.identity_for_path(path, worktree=str(Path(root).resolve()))
        if identity is not None:
            rows = index.observations(identity, revision=tuple(revision))
            if rows:
                return rows[-1].digest
        snapshot = index.current_snapshot(identity, tuple(revision)) if identity is not None else None
        if snapshot is not None:
            return snapshot.digest
        return source_snapshot(root, path).digest
    except (OSError, ValueError):
        return None


def gather_stats(root: Path, path: str, *, snapshot: SourceSnapshot | None = None) -> dict[str, Any] | None:
    """Lightweight hash, symbols, and summary. Missing or unreadable sources yield nothing."""
    try:
        observed = snapshot if snapshot is not None else source_snapshot(root, path)
        from mana_agent.tools.structural_analysis import MAX_SOURCE_BYTES

        if len(observed.data) > MAX_SOURCE_BYTES or b"\0" in observed.data:
            return None
        text = observed.data.decode("utf-8")
    except (OSError, ValueError):
        return None
    from mana_agent.chat.activity import safe_text
    from mana_agent.services.activity_context import current_activity_context

    symbols = _extract_symbols(path, text)
    protected = getattr(current_activity_context(), "protected_text", ())
    summary = _extract_summary(safe_text(text, None, protected=protected), symbols)
    return {"path": observed.path, "sha256": observed.digest, "symbols": symbols, "summary": summary}


def _extract_symbols(path: str, text: str) -> list[str]:
    names: list[str] = []
    if path.endswith((".py", ".pyi")):
        try:
            tree = ast.parse(text)
        except SyntaxError:
            tree = None
        if tree is not None:
            for node in tree.body:
                if isinstance(node, _PY_SYMBOL) and node.name not in names:
                    names.append(node.name)
                if len(names) >= _MAX_SYMBOLS:
                    return names
            return names
    for match in _DECL.finditer(text):
        name = match.group(1)
        if name not in names:
            names.append(name)
        if len(names) >= _MAX_SYMBOLS:
            return names
    if path.endswith((".c", ".h", ".cc", ".cpp", ".hpp")):
        for match in _C_FUNC.finditer(text):
            name = match.group(1)
            if name not in names and name not in {"if", "for", "while", "switch", "return"}:
                names.append(name)
            if len(names) >= _MAX_SYMBOLS:
                break
    return names


def _extract_summary(text: str, symbols: list[str]) -> str:
    for line in text.splitlines():
        stripped = line.strip().lstrip("#/* ").rstrip("*/ ").strip()
        if stripped and not stripped.startswith(("import ", "from ", "using ", "#include")):
            if symbols:
                return f"{stripped[:160]} ({', '.join(symbols[:6])})"[:_MAX_SUMMARY]
            return stripped[:_MAX_SUMMARY]
    if symbols:
        return ", ".join(symbols[:8])[:_MAX_SUMMARY]
    return "source file"


_LOCK_TIMEOUT = 10.0
_LOCK_RETRY = 0.025
_lock_owners = threading.local()
_windows_mutexes = WeakValueDictionary()
_windows_mutexes_guard = threading.Lock()


def _lock_budget(path: Path, deadline: float, stop: threading.Event | None) -> float:
    if stop is not None and stop.is_set():
        raise InterruptedError(f"Cancelled waiting for evidence lock {path}")
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError(f"Timed out waiting for evidence lock {path}")
    return min(remaining, _LOCK_RETRY)


if os.name == "nt":
    import ctypes
    import msvcrt
    from ctypes import wintypes

    class _Overlapped(ctypes.Structure):
        _fields_ = [
            ("Internal", ctypes.c_size_t),
            ("InternalHigh", ctypes.c_size_t),
            ("Offset", wintypes.DWORD),
            ("OffsetHigh", wintypes.DWORD),
            ("hEvent", wintypes.HANDLE),
        ]

    _LOCKFILE_EXCLUSIVE_LOCK = 0x00000002
    _LOCKFILE_FAIL_IMMEDIATELY = 0x00000001
    _ERROR_LOCK_VIOLATION = 33
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _lock_file_ex = _kernel32.LockFileEx
    _lock_file_ex.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
        wintypes.DWORD, ctypes.POINTER(_Overlapped),
    )
    _lock_file_ex.restype = wintypes.BOOL
    _unlock_file_ex = _kernel32.UnlockFileEx
    _unlock_file_ex.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
        ctypes.POINTER(_Overlapped),
    )
    _unlock_file_ex.restype = wintypes.BOOL

    @contextmanager
    def _windows_file_lock(handle: BinaryIO, *, path: Path, deadline: float,
                           stop: threading.Event | None) -> Iterator[None]:
        # Keep exclusion with clients using the CRT's exclusive byte-zero lock.
        os_handle = msvcrt.get_osfhandle(handle.fileno())
        region = ctypes.byref(_Overlapped())
        flags = _LOCKFILE_EXCLUSIVE_LOCK | _LOCKFILE_FAIL_IMMEDIATELY
        while True:
            _lock_budget(path, deadline, stop)
            if _lock_file_ex(os_handle, flags, 0, 1, 0, region):
                break
            error = ctypes.get_last_error()
            if error != _ERROR_LOCK_VIOLATION:
                raise ctypes.WinError(error)
            delay = _lock_budget(path, deadline, stop)
            if stop is None:
                time.sleep(delay)
            else:
                stop.wait(delay)
        try:
            yield
        finally:
            if not _unlock_file_ex(os_handle, 0, 1, 0, region):
                raise ctypes.WinError(ctypes.get_last_error())


@contextmanager
def _file_lock(path: Path, *, exclusive: bool = True) -> Iterator[None]:
    from mana_agent.coding.scheduler import dispatch_cancellation

    path = path.resolve()
    key = os.path.normcase(str(path))
    held = getattr(_lock_owners, "paths", None)
    if held is None:
        held = _lock_owners.paths = {}
    if key in held:
        if exclusive and not held[key]:
            raise RuntimeError(f"Cannot upgrade shared evidence lock {path}")
        yield
        return
    # Writers take one record lock before the index. List never takes a record
    # lock. Windows contenders for that same path queue before opening a handle.
    if held and (path.name != "index.lock" or any(Path(item).name == "index.lock" for item in held)):
        raise RuntimeError("Evidence locks must be acquired in record-then-index order")

    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        stop = dispatch_cancellation()
        deadline = time.monotonic() + _LOCK_TIMEOUT
        with _windows_mutexes_guard:
            mutex = _windows_mutexes.get(key)
            if mutex is None:
                mutex = _windows_mutexes[key] = threading.Lock()
        while not mutex.acquire(timeout=_lock_budget(path, deadline, stop)):
            pass
        try:
            fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
            with os.fdopen(fd, "r+b") as handle, _windows_file_lock(
                handle, path=path, deadline=deadline, stop=stop,
            ):
                held[key] = exclusive
                try:
                    yield
                finally:
                    del held[key]
        finally:
            mutex.release()
        return

    import fcntl

    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    with os.fdopen(fd, "r+b") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        held[key] = exclusive
        try:
            yield
        finally:
            del held[key]
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


class FileEvidenceStore:
    def __init__(self, root: Path, repository_id: str):
        self.root = Path(root).resolve()
        self.repository_id = repository_id
        self.directory = evidence_root(repository_id)
        self.index_path = self.directory / "index.json"
        self._locks = self.directory / ".locks"

    def _record_path(self, path: str) -> Path:
        relative = relative_source(path)
        if relative == "index.json" or relative.endswith("/index.json"):
            raise ValueError("index.json is reserved for the evidence index")
        target = (self.directory / f"{relative}.json").resolve()
        if not target.is_relative_to(self.directory.resolve()):
            raise ValueError("Evidence path escapes the repository evidence directory")
        return target

    def _path_lock(self, path: str) -> Path:
        digest = sha256(relative_source(path).encode()).hexdigest()
        return self._locks / f"{digest}.lock"

    def _index_lock(self) -> Path:
        return self._locks / "index.lock"

    def _read_json(self, path: Path) -> dict[str, Any] | None:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return payload if isinstance(payload, dict) else None

    def _load_index(self) -> dict[str, Any]:
        try:
            payload = json.loads(self.index_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {"paths": {}}
        if not isinstance(payload, dict) or not isinstance(payload.get("paths"), dict):
            raise ValueError(f"Invalid evidence index {self.index_path}")
        return payload

    def _write_index_entry(self, path: str, record: dict[str, Any] | None) -> None:
        index = self._load_index()
        if record is None:
            index["paths"].pop(path, None)
        else:
            index["paths"][path] = {
                "sha256": record["sha256"],
                "status": record["status"],
                "updated_at": record["updated_at"],
                "symbols": list(record.get("symbols") or [])[:_MAX_SYMBOLS],
            }
        atomic_write_json(self.index_path, index, indent=None)

    def _validated(self, data: dict[str, Any]) -> dict[str, Any]:
        # Unknown is never saved: a missing or unverified observation would look
        # like a fact and cause the coding agent to gather the same path again.
        status = str(data.get("status") or "").strip().casefold()
        if status not in {"current", "stale"}:
            raise ValueError("Evidence status must be current or stale")
        record = FileEvidenceRecord.model_validate({
            "path": data["path"],
            "sha256": data["sha256"],
            "status": status,
            "last_read": data.get("last_read") or utc_now(),
            "last_modified_by": data.get("last_modified_by"),
            "summary": data.get("summary") or "",
            "symbols": list(data.get("symbols") or []),
            "notes": list(data.get("notes") or []),
            "updated_at": data.get("updated_at") or utc_now(),
        })
        return record.model_dump(mode="json")

    def read(self, path: str) -> dict[str, Any] | None:
        relative = relative_source(path)
        target = self._record_path(relative)
        with _file_lock(self._path_lock(relative), exclusive=False):
            return self._read_record(target, relative)

    def _read_record(self, target: Path, path: str) -> dict[str, Any] | None:
        payload = self._read_json(target)
        if payload is None:
            return None
        try:
            record = self._validated(payload)
            return record if record["path"] == path else None
        except (ValueError, KeyError, TypeError):
            return None

    def _publish(self, path: str, target: Path, record: dict[str, Any] | None) -> None:
        """Publish both files while the caller holds the path lock."""
        previous = self._read_json(target)
        if record is None:
            target.unlink(missing_ok=True)
        else:
            atomic_write_json(target, record, indent=None)
        committed = False
        try:
            with _file_lock(self._index_lock()):
                self._write_index_entry(path, record)
                committed = True
        except BaseException:
            if not committed:
                if previous is None:
                    target.unlink(missing_ok=True)
                else:
                    atomic_write_json(target, previous, indent=None)
            raise

    def create(self, path: str, data: dict[str, Any]) -> dict[str, Any]:
        relative = relative_source(path)
        try:
            snapshot = source_snapshot(self.root, relative)
        except (OSError, ValueError) as exc:
            raise ValueError("Evidence cannot be created without a verified source hash") from exc
        digest = snapshot.digest
        record = self._validated({
            "path": relative,
            "sha256": data.get("sha256") or digest,
            "status": data.get("status") or "current",
            "last_read": data.get("last_read") or utc_now(),
            "last_modified_by": data.get("last_modified_by"),
            "summary": data.get("summary") or "",
            "symbols": list(data.get("symbols") or []),
            "notes": list(data.get("notes") or []),
            "updated_at": data.get("updated_at") or utc_now(),
        })
        if record["sha256"] != digest:
            raise EvidenceConflict("Evidence hash does not match the current source")
        target = self._record_path(relative)
        with _file_lock(self._path_lock(relative)):
            if target.exists():
                raise FileExistsError(f"Evidence already exists for {relative}")
            if source_revision(self.root, relative) != snapshot.revision:
                raise EvidenceConflict("Source changed before evidence publication")
            self._publish(relative, target, record)
        return record

    def update(self, path: str, data: dict[str, Any], *, expected_sha256: str | None = None) -> dict[str, Any]:
        relative = relative_source(path)
        target = self._record_path(relative)
        with _file_lock(self._path_lock(relative)):
            current = self._read_json(target)
            if current is None:
                raise FileNotFoundError(f"No evidence file exists for {relative}")
            stored = str(current.get("sha256") or "")
            expected = expected_sha256 or data.get("expected_sha256") or data.get("sha256")
            if not expected:
                raise EvidenceConflict("Evidence update requires the stored sha256")
            if stored and expected != stored:
                raise EvidenceConflict("Evidence hash changed; reload before updating")
            merged = {**current, **{key: value for key, value in data.items()
                                   if value is not None and key != "expected_sha256"}}
            merged["path"] = relative
            merged["updated_at"] = utc_now()
            record = self._validated(merged)
            if record["status"] == "current":
                try:
                    snapshot = source_snapshot(self.root, relative)
                except (OSError, ValueError) as exc:
                    raise ValueError("Current evidence requires a verified matching source hash") from exc
                if snapshot.digest != record["sha256"] or source_revision(self.root, relative) != snapshot.revision:
                    raise ValueError("Current evidence requires a verified matching source hash")
            self._publish(relative, target, record)
        return record

    def delete(self, path: str, *, source_deleted: bool = False) -> bool:
        relative = relative_source(path)
        target = self._record_path(relative)
        with _file_lock(self._path_lock(relative)):
            if source_deleted and (self.root / relative).exists():
                raise EvidenceConflict("Deleted source was recreated before evidence publication")
            existed = target.exists()
            self._publish(relative, target, None)
            return existed

    def list(self) -> list[dict[str, Any]]:
        with _file_lock(self._index_lock(), exclusive=False):
            index = self._load_index()
        rows = []
        for path, entry in sorted(index["paths"].items()):
            if not isinstance(entry, dict):
                continue
            status = entry.get("status")
            if status not in {"current", "stale"}:
                continue
            rows.append({"path": path, **entry})
        return rows

    def query(self, *, paths: list[str] | None = None, symbols: list[str] | None = None) -> list[dict[str, Any]]:
        selected = {relative_source(path) for path in paths or ()}
        wanted = {str(symbol) for symbol in symbols or () if str(symbol).strip()}
        rows = []
        for entry in self.list():
            path = entry["path"]
            if selected and path not in selected and not any(path.startswith(item + "/") for item in selected):
                continue
            if wanted and not wanted.intersection(entry.get("symbols") or ()):
                continue
            rows.append(entry)
        return rows

    def mark_stale(self, path: str) -> dict[str, Any] | None:
        current = self.read(path)
        if current is None:
            return None
        live = source_digest(self.root, path)
        if live is None:
            return current
        if live == current["sha256"] and current["status"] == "current":
            return current
        updated = self.update(path, {"status": "stale", "sha256": current["sha256"]})
        try:
            from mana_agent.multi_agent.communication.broadcast import publish_board_change
            from mana_agent.services.activity_context import current_activity_context
            activity = current_activity_context()
            task_id = str(getattr(activity, "task_id", "") or "")
            root_task_id = str(getattr(activity, "root_task_id", "") or task_id)
            if task_id:
                publish_board_change(
                    root=self.root, producer="evidence", topic="invalidation", event_type="evidence.stale",
                    task_id=task_id, root_task_id=root_task_id,
                    payload={"path": path, "sha256": current["sha256"]},
                    revision=str(current["sha256"]), priority="invalidation",
                )
                publish_board_change(
                    root=self.root, producer="evidence", topic="invalidation", event_type="evidence.invalidated",
                    task_id=task_id, root_task_id=root_task_id,
                    payload={"path": path, "sha256": current["sha256"]},
                    revision=str(current["sha256"]), priority="invalidation",
                )
        except Exception:
            pass
        return updated


def evidence_needed(record: dict[str, Any] | None, digest: str) -> bool:
    """Decide freshness for an already verified, readable source revision."""
    return record is None or record.get("status") != "current" or record.get("sha256") != digest


def ensure_evidence(
    store: FileEvidenceStore,
    path: str,
    *,
    assignment: AssignmentEvidence | None = None,
    snapshot: SourceSnapshot | None = None,
    modified_by: ModifiedBy = None,
    expected_digest: str | None = None,
    observed_range: tuple[tuple[int, ...], str] | None = None,
    metrics: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Reuse a current record or publish evidence from one verified source snapshot."""
    relative = relative_source(path)
    try:
        revision = source_revision(store.root, relative)
        if snapshot is not None and not snapshot.matches(store.root, relative, revision):
            raise EvidenceConflict("Source changed after the tool observed it")
        digest = snapshot.digest if snapshot is not None else (
            assignment.digest(store.root, relative, revision) if assignment is not None else None
        )
        if observed_range is not None:
            observed_revision, observed_digest = observed_range
            if observed_revision != revision or digest is not None and digest != observed_digest:
                raise EvidenceConflict("Source changed after the retained range was read")
            digest = observed_digest
        if digest is None:
            snapshot = source_snapshot(store.root, relative)
            revision, digest = snapshot.revision, snapshot.digest
    except (OSError, ValueError):
        if metrics is not None:
            metrics.update(evidence_needed=False, evidence_reason="source_unavailable")
        return None

    if expected_digest is not None and digest != expected_digest:
        raise EvidenceConflict("Source no longer matches the confirmed mutation or read")

    existing = store.read(relative)
    needs_refresh = evidence_needed(existing, digest) or (
        modified_by is not None and existing is not None and existing["last_modified_by"] != modified_by
    )
    if metrics is not None:
        if existing is None:
            reason = "missing_or_invalid"
        elif existing["sha256"] != digest:
            reason = "revision_changed"
        elif needs_refresh:
            reason = "agent_mutation" if modified_by else "stale"
        else:
            reason = "current"
        metrics.update(evidence_needed=needs_refresh, evidence_reason=reason)
    if assignment is not None and snapshot is not None:
        assignment.remember(snapshot)
    if not needs_refresh:
        if source_revision(store.root, relative) != revision:
            raise EvidenceConflict("Source changed during evidence lookup")
        if metrics is not None:
            metrics["evidence_cache_hit"] = True
        return existing

    if snapshot is None and observed_range is not None:
        if metrics is not None:
            metrics["evidence_reason"] = "refresh_deferred_for_partial_source"
        return None

    target = store._record_path(relative)
    with _file_lock(store._path_lock(relative)):
        existing = store._read_record(target, relative)
        if source_revision(store.root, relative) != revision:
            raise EvidenceConflict("Source changed before evidence refresh")
        if not evidence_needed(existing, digest) and (
            modified_by is None or existing["last_modified_by"] == modified_by
        ):
            if metrics is not None:
                metrics["evidence_cache_hit"] = True
            return existing
        if snapshot is None:
            snapshot = source_snapshot(store.root, relative)
        if not snapshot.matches(store.root, relative, revision):
            raise EvidenceConflict("Source changed during evidence refresh")
        stats = gather_stats(store.root, relative, snapshot=snapshot)
        if stats is None:
            return None
        previous = existing or {}
        author = modified_by or previous.get("last_modified_by")
        if modified_by is None and existing is not None and existing["sha256"] != digest:
            author = "external"
        record = store._validated({
            **stats, "status": "current", "last_modified_by": author,
            "notes": previous.get("notes") or [],
        })
        if source_revision(store.root, relative) != revision:
            raise EvidenceConflict("Source changed before evidence publication")
        store._publish(relative, target, record)
        if metrics is not None:
            metrics["evidence_refreshed"] = True
    try:
        from mana_agent.multi_agent.communication.broadcast import publish_board_change
        from mana_agent.services.activity_context import current_activity_context
        activity = current_activity_context()
        task_id = str(getattr(activity, "task_id", "") or "")
        if task_id:
            publish_board_change(
                root=store.root, producer="evidence", topic="evidence", event_type="evidence.validated",
                task_id=task_id, root_task_id=str(getattr(activity, "root_task_id", "") or task_id),
                payload={"path": relative, "sha256": digest}, revision=str(digest),
            )
    except Exception:
        pass
    return record


def record_agent_edit(
    store: FileEvidenceStore,
    path: str,
    *,
    assignment: AssignmentEvidence | None = None,
    deleted: bool = False,
    snapshot: SourceSnapshot | None = None,
    expected_digest: str | None = None,
    metrics: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    relative = relative_source(path)
    if deleted:
        store.delete(relative, source_deleted=True)
        if assignment is not None:
            assignment.forget(store.root, relative)
        return None
    return ensure_evidence(
        store, relative, assignment=assignment, modified_by="agent",
        snapshot=snapshot, expected_digest=expected_digest, metrics=metrics,
    )


def current_summaries(store: FileEvidenceStore, paths: list[str] | None = None, *, scope=(),
                      assignment: AssignmentEvidence | None = None) -> str:
    """Project only current, explicitly relevant and scoped source records."""
    from mana_agent.coding.evidence_tools import scoped_paths

    rows = []
    for path in dict.fromkeys(paths or ()):
        try:
            scoped_paths(store.root, (path,), authority=scope)
            record = store.read(path)
            if record is None or record["status"] != "current":
                continue
            revision = source_revision(store.root, path)
            digest = assignment.digest(store.root, path, revision) if assignment is not None else None
            if digest is None:
                observed = source_snapshot(store.root, path)
                digest = observed.digest
                if assignment is not None:
                    assignment.remember(observed)
        except (OSError, ValueError):
            continue
        if record["sha256"] != digest:
            continue
        symbols = ", ".join(record.get("symbols") or ())
        line = f"{path}: {record.get('summary') or 'current'}"
        if symbols:
            line += f" [{symbols}]"
        rows.append(line)
        if len(rows) >= _MAX_CONTEXT_FILES:
            break
    text = "Current file evidence: " + " | ".join(rows) if rows else ""
    return text[:_MAX_CONTEXT_CHARS]
