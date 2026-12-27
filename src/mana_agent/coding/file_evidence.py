"""File-based coding evidence under ~/.mana/repository/<repo-id>/evidence/."""

from __future__ import annotations

import ast
import json
import os
import re
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from mana_agent.repository_evidence.models import relative_source
from mana_agent.workspaces.paths import mana_home, repository_id_for_path
from mana_agent.workspaces.store import atomic_write_json

EvidenceStatus = Literal["current", "stale"]
ModifiedBy = Literal["agent", "external"] | None

_MAX_SOURCE_BYTES = 2_000_000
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
    r"^[A-Za-z_][\w\s\*]*\s+([A-Za-z_][A-Za-z0-9_]*)\s*\([^;]*\)\s*\{?\s*$",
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
    """Paths touched or edited in one coding assignment."""

    def __init__(self) -> None:
        self.modified: set[str] = set()
        self.touched: set[str] = set()
        self._lock = threading.Lock()

    def mark_touched(self, path: str) -> None:
        with self._lock:
            self.touched.add(path)

    def mark_modified(self, path: str) -> None:
        with self._lock:
            self.modified.add(path)
            self.touched.add(path)

    def was_modified(self, path: str) -> bool:
        with self._lock:
            return path in self.modified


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
        relative = relative_source(path)
        checkout = Path(root).resolve()
        target = checkout / relative
        if target.resolve() != target or not target.is_file() or target.is_symlink():
            return None
        if target.stat().st_size > _MAX_SOURCE_BYTES:
            return None
        digest = sha256()
        with target.open("rb") as stream:
            for chunk in iter(lambda: stream.read(65536), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except (OSError, ValueError):
        return None


def gather_stats(root: Path, path: str) -> dict[str, Any] | None:
    """Lightweight hash, symbols, and summary. Missing or unreadable sources yield nothing."""
    digest = source_digest(root, path)
    if digest is None:
        return None
    target = Path(root).resolve() / relative_source(path)
    try:
        text = target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    symbols = _extract_symbols(path, text)
    summary = _extract_summary(text, symbols)
    return {"path": relative_source(path), "sha256": digest, "symbols": symbols, "summary": summary}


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


@contextmanager
def _file_lock(path: Path, *, exclusive: bool = True):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    with os.fdopen(fd, "r+b") as handle:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
            try:
                yield
            finally:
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
        payload = self._read_json(self.index_path) or {}
        paths = payload.get("paths")
        return {"paths": paths if isinstance(paths, dict) else {}}

    def _write_index_entry(self, path: str, record: dict[str, Any] | None) -> None:
        with _file_lock(self._index_lock()):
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
            payload = self._read_json(target)
        if payload is None:
            return None
        try:
            return self._validated(payload)
        except (ValueError, KeyError):
            return None

    def create(self, path: str, data: dict[str, Any]) -> dict[str, Any]:
        relative = relative_source(path)
        digest = source_digest(self.root, relative)
        if digest is None:
            raise ValueError("Evidence cannot be created without a verified source hash")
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
            atomic_write_json(target, record, indent=None)
        self._write_index_entry(relative, record)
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
            live = source_digest(self.root, relative)
            if record["status"] == "current" and (live is None or live != record["sha256"]):
                raise ValueError("Current evidence requires a verified matching source hash")
            atomic_write_json(target, record, indent=None)
        self._write_index_entry(relative, record)
        return record

    def delete(self, path: str) -> bool:
        relative = relative_source(path)
        target = self._record_path(relative)
        removed = False
        with _file_lock(self._path_lock(relative)):
            if target.exists():
                target.unlink()
                removed = True
        self._write_index_entry(relative, None)
        return removed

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
        return self.update(path, {"status": "stale", "sha256": current["sha256"]})


def ensure_evidence(store: FileEvidenceStore, path: str, *, assignment: AssignmentEvidence | None = None,
                    modified_by: ModifiedBy = None, refresh: bool = False) -> dict[str, Any] | None:
    """Gather once when evidence is missing or the source hash changed."""
    relative = relative_source(path)
    if assignment is not None:
        assignment.mark_touched(relative)
        if assignment.was_modified(relative) and not refresh:
            return store.read(relative)
    digest = source_digest(store.root, relative)
    if digest is None:
        return None
    existing = store.read(relative)
    if existing and existing["sha256"] == digest and existing["status"] == "current" and not refresh:
        try:
            return store.update(relative, {"last_read": utc_now()}, expected_sha256=existing["sha256"])
        except EvidenceConflict:
            return store.read(relative)
    stats = gather_stats(store.root, relative)
    if stats is None:
        return None
    payload = {
        **stats,
        "status": "current",
        "last_read": utc_now(),
        "last_modified_by": modified_by if modified_by is not None else (existing or {}).get("last_modified_by"),
        "notes": list((existing or {}).get("notes") or []),
        "updated_at": utc_now(),
    }
    if existing is None:
        try:
            return store.create(relative, payload)
        except FileExistsError:
            existing = store.read(relative)
            if existing is None:
                raise
    return store.update(relative, payload, expected_sha256=existing["sha256"])


def record_agent_edit(store: FileEvidenceStore, path: str, *, assignment: AssignmentEvidence | None = None,
                      deleted: bool = False) -> dict[str, Any] | None:
    relative = relative_source(path)
    if deleted:
        store.delete(relative)
        if assignment is not None:
            assignment.mark_modified(relative)
        return None
    record = ensure_evidence(store, relative, assignment=assignment, modified_by="agent", refresh=True)
    if assignment is not None:
        assignment.mark_modified(relative)
    return record


def current_summaries(store: FileEvidenceStore, paths: list[str] | None = None) -> str:
    rows = []
    for entry in store.query(paths=paths) if paths else store.list():
        if entry.get("status") != "current":
            continue
        record = store.read(entry["path"])
        if record is None or record["status"] != "current":
            continue
        symbols = ", ".join(record.get("symbols") or [])
        line = f"{record['path']}: {record.get('summary') or 'current'}"
        if symbols:
            line += f" [{symbols}]"
        rows.append(line)
        if len(rows) >= _MAX_CONTEXT_FILES:
            break
    text = "Current file evidence: " + " | ".join(rows) if rows else ""
    return text[:_MAX_CONTEXT_CHARS]


def investigation_needed(store: FileEvidenceStore, paths: list[str]) -> bool:
    """Investigate only when a requested location is not a known current file."""
    for path in paths:
        try:
            relative = relative_source(path)
        except ValueError:
            return True
        target = store.root / relative
        if not target.exists() or target.is_dir():
            return True
        # A known file is a known location. Gather or read it directly.
        continue
    return False
