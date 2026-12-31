"""Source stamps captured by registered read implementations and host ingestion."""

from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
from hashlib import sha256
import json
from os import stat_result
from pathlib import Path
from time import monotonic

from mana_agent.repository_evidence.models import (
    EvidenceSource, InvestigationCitation, has_unknown_evidence, relative_source,
    supported_observation,
)

SOURCE_OUTPUT_BYTES = 48_000


@dataclass(frozen=True)
class SourceSnapshot:
    checkout: Path
    path: str
    revision: tuple[int, ...]
    data: bytes
    digest: str

    def matches(self, root: Path, path: str, revision: tuple[int, ...]) -> bool:
        return self.checkout == root and self.path == path and self.revision == revision


_retained_lookup: ContextVar[Callable[[str], tuple[dict, ...]] | None] = ContextVar(
    "retained_source_lookup", default=None,
)
_snapshot_lookup: ContextVar[Callable[[str], SourceSnapshot | None] | None] = ContextVar(
    "retained_snapshot_lookup", default=None,
)


def bind_source_reuse(*, retained=None, snapshot=None):
    """Bind assignment-local retained coverage for the current admitted read."""
    tokens = (_retained_lookup.set(retained), _snapshot_lookup.set(snapshot))
    return tokens


def reset_source_reuse(tokens) -> None:
    retained_token, snapshot_token = tokens
    _retained_lookup.reset(retained_token)
    _snapshot_lookup.reset(snapshot_token)


def cached_source_snapshot(root: Path, path: str) -> SourceSnapshot | None:
    """Return a current retained snapshot without another physical source read."""
    root = Path(root).resolve()
    try:
        revision = source_revision(root, path)
    except (OSError, ValueError):
        return None
    lookup = _snapshot_lookup.get()
    if lookup is not None:
        try:
            snapshot = lookup(path)
        except Exception:
            snapshot = None
        if snapshot is not None and snapshot.matches(root, path, revision):
            return snapshot
    reconstructed = _reconstruct_from_retained(
        path, _retained_for(path, ()), start_line=1, end_line=None, max_chars=None, revision=revision,
    )
    if (reconstructed and reconstructed.get("ok") and reconstructed.get("complete")
            and isinstance(reconstructed.get("content"), str) and isinstance(reconstructed.get("sha256"), str)):
        data = reconstructed["content"].encode("utf-8")
        if sha256(data).hexdigest() == reconstructed["sha256"]:
            return SourceSnapshot(root, path, revision, data, reconstructed["sha256"])
    return None


def read_directory(root: Path, path: str = ".") -> dict:
    from mana_agent.tools.repository import _is_skipped_dir

    relative_source(path)
    root = Path(root).resolve()
    target = (root / path).resolve()
    if not target.is_relative_to(root) or not target.is_dir():
        raise PermissionError("Directory source escapes its assigned checkout")
    relative_source(target.relative_to(root).as_posix())
    entries = []
    truncated = False
    for entry in target.iterdir():
        if len(entries) >= 500:
            truncated = True
            break
        if entry.name.startswith(".") or _is_skipped_dir(entry.name):
            continue
        try:
            relative_source(entry.relative_to(root).as_posix())
        except ValueError:
            continue
        entries.append((entry.name, "symlink" if entry.is_symlink() else "directory" if entry.is_dir() else "file"))
    entries.sort()
    result = {"ok": True, "path": path, "directories": [name for name, kind in entries if kind == "directory"],
              "files": [name for name, kind in entries if kind == "file"], "truncated": truncated}
    if truncated:
        return result
    encoded = json.dumps(entries, ensure_ascii=False, separators=(",", ":"))
    source = EvidenceSource(path=path, source_kind="directory", sha256=sha256(encoded.encode()).hexdigest(), excerpt=encoded[:12000])
    return {**result, "content": encoded, "source_evidence": source.model_dump(mode="json")}


def validate_selected_source(runner, source: InvestigationCitation, *, decision_id: str) -> dict:
    from mana_agent.agent.plan_service import FileListEvidence, FileReadEvidence
    if source.source_kind == "directory":
        request = FileListEvidence(tool="list_files", paths=(source.path,), level=1,
                                   reason="Validate the selected directory observation")
        implementation = lambda _: read_directory(runner.authority.workspace.worktree_path, source.path)
    else:
        request = FileReadEvidence(tool="read_file", paths=(source.path,), level=1,
            reason="Validate the selected source citation", start_line=source.start_line or 1, end_line=source.end_line)
        implementation = lambda _: read_source(runner.authority.workspace.worktree_path, source.path,
                                               start_line=source.start_line, end_line=source.end_line)
    schema = runner.authority.schemas.get(request.tool)
    if schema is None:
        raise PermissionError(f"Source citation requires {request.tool}, which is unavailable in the assigned scope. "
                              "Cite an authorized observation or request a scoped investigation.")
    properties = schema["properties"]
    arguments = request.model_dump(mode="json", include=set(properties))
    if "path" in properties:
        arguments["path"] = source.path
    arguments = {key: value for key, value in arguments.items() if value is not None}
    invocation = runner.request(request.tool, arguments,
        call_id=f"{decision_id}:source:{source.source_kind}:{source.path}:{source.start_line}:{source.end_line}", decision_id=decision_id)
    return runner.execute(invocation, implementation).result


def _source_target(root: Path, path: str) -> Path:
    relative_source(path)
    root = Path(root).resolve()
    target = (root / path).resolve()
    if not target.is_relative_to(root) or target != root / path:
        raise PermissionError("Source must stay inside the assigned checkout and cannot use symlinks")
    relative_source(target.relative_to(root).as_posix())
    if not target.is_file():
        raise ValueError("Source must be an existing regular file")
    return target


def stat_revision(stat: stat_result) -> tuple[int, ...]:
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def source_revision(root: Path, path: str) -> tuple[int, ...]:
    return stat_revision(_source_target(root, path).stat())


def source_digest(root: Path, path: str) -> str:
    return source_snapshot(root, path).digest


def _source_bytes(root: Path, path: str) -> bytes:
    from mana_agent.tools.structural_analysis import checkout_source_bytes

    return checkout_source_bytes(root, path)


def _managed_source_identity(operation, checkout, path):
    from mana_agent.coding.read_share import SourceIdentity, authorization_identity, path_authorized
    from mana_agent.multi_agent.core.types import AgentRole

    if operation is None or operation.authority.actor_role != AgentRole.CODING:
        return None
    authority = operation.authority
    request = operation.request
    registration = authority.registrations.get(request.tool_name)
    scope = authority.coding_assignment.get("allowed_scope") or ()
    context = authority.activity
    if (context is None or context.supervisor is None or authority.taskboard is None
            or registration is None or not registration.repository or registration.effect != "read_only"
            or str(checkout) != request.workspace_root or not path_authorized(path, scope)):
        return None
    return SourceIdentity(
        workspace=operation.runner.workspace_id, repository=context.repository_id,
        worktree=str(checkout), path=path, source_view="working_tree", conversation_id=context.conversation_id,
        authorization=authorization_identity(worktree=str(checkout), sandbox=authority.workspace.sandbox,
                                             scope=scope, conversation_id=context.conversation_id,
                                             root_task_id=request.root_task_id),
    )


def remember_settled_snapshots(operation) -> None:
    from mana_agent.coding.read_share import coverage_for

    request = operation.request.model_dump(mode="json", exclude={"arguments"})
    for path, snapshot in operation.source_snapshots.items():
        identity = _managed_source_identity(operation, snapshot.checkout, path)
        if identity is not None and len(snapshot.data) <= SOURCE_OUTPUT_BYTES:
            coverage_for(identity.worktree, identity.conversation_id).remember_snapshot(
                identity, snapshot, producer_request=request,
            )


def _managed_snapshot(operation, checkout, path, revision):
    from mana_agent.coding.read_share import coverage_for, path_authorized
    from mana_agent.coding.runtime_observations import observation_registration

    identity = _managed_source_identity(operation, checkout, path)
    if identity is None:
        return None

    def current(origin):
        binding = observation_registration(origin["tool_name"], origin)
        if (binding is None or binding.identity != origin["tool_identity"]
                or binding.revision != origin["registration_revision"]
                or not operation.runner.producer_observation_is_current(origin)):
            return False
        task = operation.authority.taskboard.get_task(origin["task_id"])
        return path_authorized(path, (task.coding_assignment or {}).get("allowed_scope") or task.investigation_scope)

    snapshot = coverage_for(identity.worktree, identity.conversation_id).current_snapshot(
        identity, revision, validate_origin=current,
    )
    if snapshot is not None:
        operation.validate_live()
    return snapshot


def source_snapshot(root: Path, path: str) -> SourceSnapshot:
    from mana_agent.coding.read_share import coverage_for
    from mana_agent.multi_agent.agents.tool_runner_agent import current_operation

    checkout = Path(root).resolve()
    revision = source_revision(checkout, path)
    operation = current_operation()
    snapshot = _managed_snapshot(operation, checkout, path, revision)
    if snapshot is not None:
        return snapshot

    def read():
        data = _source_bytes(checkout, path)
        if source_revision(checkout, path) != revision:
            raise ValueError("Source changed during the read")
        return SourceSnapshot(checkout, path, revision, data, sha256(data).hexdigest())

    identity = _managed_source_identity(operation, checkout, path)
    if identity is None:
        return read()
    return coverage_for(identity.worktree, identity.conversation_id).read_snapshot(
        identity, revision, operation, read, current_revision=lambda: source_revision(checkout, path),
    )


def _retained_for(path: str, retained: tuple[dict, ...]) -> tuple[dict, ...]:
    extra = _retained_lookup.get()
    if extra is None:
        return retained
    try:
        found = extra(path) or ()
    except Exception:
        found = ()
    merged = list(retained)
    for row in found:
        if isinstance(row, dict) and row not in merged:
            merged.append(row)
    return tuple(merged)


def matches_retained_source(retained: str, current: str) -> bool:
    """Allow the CRLF-to-LF projection used in ToolRunner receipts."""
    return retained == current or retained == current.replace("\r\n", "\n")


def source_byte_boundaries(row: dict) -> dict[int, int]:
    """Derive byte offsets only from a complete, round-trippable source slice."""
    bounds = row.get("byte_range")
    revision = row.get("source_revision")
    content = row.get("content")
    first, last = row.get("start_line"), row.get("end_line")
    if (not isinstance(bounds, (list, tuple)) or len(bounds) != 2
            or not all(type(offset) is int for offset in bounds)
            or not isinstance(revision, (list, tuple)) or len(revision) != 5 or type(revision[2]) is not int
            or not 0 <= bounds[0] < bounds[1] <= revision[2]
            or not isinstance(content, str) or "\ufffd" in content or "\0" in content
            or type(first) is not int or type(last) is not int or not 1 <= first <= last
            or row.get("truncated") or row.get("model_context_truncated")):
        return {}
    lines = content.splitlines(keepends=True)
    ends_at_eof = bounds[1] == revision[2]
    if len(lines) != last - first + 1 or any(
        not line.endswith("\n") for line in (lines[:-1] if ends_at_eof else lines)
    ):
        return {}
    offsets = {first: bounds[0]}
    for number, line in enumerate(lines, first):
        offsets[number + 1] = offsets[number] + len(line.encode("utf-8"))
    return offsets if offsets[last + 1] == bounds[1] else {}


def _reconstruct_from_retained(path: str, retained: tuple[dict, ...], *, start_line, end_line,
                               max_chars, revision: tuple[int, ...]) -> dict | None:
    matching = []
    for row in retained:
        if not isinstance(row, dict) or row.get("path", path) != path or not isinstance(row.get("content"), str):
            continue
        row_revision = row.get("source_revision")
        if not isinstance(row_revision, (list, tuple)) or tuple(row_revision) != revision:
            continue
        encoded = row["content"].encode("utf-8")
        # A projected range may have lost CRLF bytes. Use a current snapshot
        # for byte accounting whenever the retained text cannot supply them.
        if len(encoded) != row.get("bytes_read") and not (
            row.get("complete") is True and len(encoded) == revision[2]
            and sha256(encoded).hexdigest() == row.get("sha256")
        ):
            continue
        start_value, end_value = row.get("start_line"), row.get("end_line")
        if row.get("complete") is True and row.get("total_lines") == 0 and row.get("content") == "":
            matching.append({**row, "start_line": 1, "end_line": 0})
        elif type(start_value) is int and type(end_value) is int:
            matching.append(row)
    if not matching:
        return None
    digest = next((row.get("sha256") for row in matching if isinstance(row.get("sha256"), str)), "")
    if len(digest) != 64:
        return None
    total = next((row.get("total_lines") for row in matching if type(row.get("total_lines")) is int), None)
    if total is None:
        total = max((row["end_line"] for row in matching), default=0)
        if not any(row.get("complete") for row in matching):
            return None
    if total == 0:
        if start_line not in (None, 1) or end_line not in (None, 0, 1):
            return None
        source = EvidenceSource(path=path, sha256=digest, excerpt="")
        return {"ok": True, "path": path, "content": "", "start_line": 1, "end_line": 0,
                "total_lines": 0, "sha256": digest, "file_size_bytes": 0, "bytes_read": 0,
                "source_revision": list(revision), "complete": True, "partial": False, "truncated": False,
                "reused": True, "cache_hit": True, "reused_source_lines": 0, "new_source_lines": 0,
                "source_evidence": source.model_dump(mode="json")}
    start = max(1, int(start_line or 1))
    end = min(int(end_line or total), total)
    if end_line is not None and int(end_line) < start:
        raise ValueError("Source range is reversed")
    if start > max(1, total):
        return {"ok": False, "path": path, "total_lines": total, "error_code": "SOURCE_RANGE_NOT_FOUND",
                "error": f"Requested start line {start} is beyond the end of this file."}
    covered: dict[int, str] = {}
    boundaries: dict[int, int] = {}
    retained_refs = []
    for row in matching:
        if row.get("sha256") != digest or row.get("total_lines", total) != total:
            continue
        first, last = max(start, row["start_line"]), min(end, row["end_line"])
        if first > last:
            continue
        retained_lines = row["content"].splitlines(keepends=True)
        if len(retained_lines) != row["end_line"] - row["start_line"] + 1:
            continue
        for number in range(first, last + 1):
            line = retained_lines[number - row["start_line"]]
            if number in covered and covered[number] != line:
                return None
            covered[number] = line
        for number, offset in source_byte_boundaries(row).items():
            if number in boundaries and boundaries[number] != offset:
                return None
            boundaries[number] = offset
        for ref in row.get("repository_evidence_refs") or ():
            if ref not in retained_refs:
                retained_refs.append(ref)
    if any(number not in covered for number in range(start, end + 1)):
        return None
    selected_lines = []
    remaining = max_chars
    requested_end = end
    for number in range(start, end + 1):
        line = covered[number]
        size = len(line.encode("utf-8"))
        if remaining is not None:
            if size > remaining:
                break
            remaining -= size
        selected_lines.append(line)
    content = "".join(selected_lines)
    actual_end = start + len(selected_lines) - 1
    truncated = actual_end < requested_end
    complete = start == 1 and actual_end == total
    source = EvidenceSource(path=path, sha256=digest,
                            start_line=start if actual_end >= start else None,
                            end_line=actual_end if actual_end >= start else None, excerpt=content[:12000])
    result = {"ok": True, "path": path, "content": content, "start_line": start,
              "end_line": actual_end, "total_lines": total, "sha256": digest,
              "file_size_bytes": revision[2],
              "bytes_read": len(content.encode("utf-8")), "source_revision": list(revision),
              "complete": complete, "partial": not complete, "truncated": truncated,
              "reused": True, "cache_hit": True, "reused_source_lines": len(selected_lines),
              "new_source_lines": 0, "source_revalidated": True,
              "source_evidence": source.model_dump(mode="json")}
    if actual_end >= start and all(
        number in boundaries and number + 1 in boundaries
        and boundaries[number + 1] - boundaries[number] == len(covered[number].encode("utf-8"))
        for number in range(start, actual_end + 1)
    ):
        result["byte_range"] = [boundaries[start], boundaries[actual_end + 1]]
    if retained_refs:
        result["reused_source_refs"] = retained_refs
    if truncated:
        result.update(content_truncated=True, next_start_line=actual_end + 1)
    return result


def _read_retained_gaps(root, path, retained, revision, *, start_line, end_line, max_chars, check_active=None):
    """Seek to missing lines when current retained text supplies byte offsets."""
    import os

    from mana_agent.coding.read_share import missing_intervals

    candidates = [
        row for row in retained if isinstance(row, dict) and tuple(row.get("source_revision") or ()) == revision
        and isinstance(row.get("byte_range"), (list, tuple)) and len(row["byte_range"]) == 2
        and isinstance(row.get("content"), str) and type(row.get("total_lines")) is int
        and type(row.get("start_line")) is int and type(row.get("end_line")) is int
        and not row.get("truncated")
    ]
    if not candidates or not isinstance(digest := candidates[0].get("sha256"), str) or len(digest) != 64:
        return None
    total = candidates[0]["total_lines"]
    start, end = max(1, int(start_line or 1)), min(int(end_line or total), total)
    if end < start:
        return None
    offsets, coverage, usable = {1: 0, total + 1: revision[2]}, [], []
    for row in candidates:
        if row.get("sha256") != digest or row["total_lines"] != total:
            continue
        first, last = row["start_line"], row["end_line"]
        boundaries = source_byte_boundaries(row)
        if not boundaries or not 1 <= first <= last <= total:
            continue
        if any(offsets.get(number, offset) != offset for number, offset in boundaries.items()):
            return None
        offsets.update(boundaries)
        coverage.append((first, last))
        usable.append(row)
    missing = missing_intervals((start, end), coverage)
    if not coverage or not missing or any(first not in offsets for first, _ in missing):
        return None
    added = []
    room = min(revision[2] + 1, max_chars if max_chars is not None else SOURCE_OUTPUT_BYTES)
    target = _source_target(root, path)
    try:
        # Buffered readline can read beyond the requested interval. Use a
        # single bounded byte read when both ends are proven.
        with target.open("rb", buffering=0) as stream:
            if stat_revision(os.fstat(stream.fileno())) != revision:
                return None
            for first, last in missing:
                if check_active is not None:
                    check_active()
                stream.seek(offsets[first])
                if last + 1 in offsets:
                    length = offsets[last + 1] - offsets[first]
                    if not 0 < length <= room:
                        return None
                    chunks = [stream.read(length)]
                    if len(chunks[0]) != length:
                        return None
                    room -= length
                else:
                    chunks = []
                    for _ in range(first, last + 1):
                        if room <= 0:
                            return None
                        if check_active is not None:
                            check_active()
                        line = stream.readline(room + 1)
                        if not line or len(line) > room:
                            return None
                        chunks.append(line)
                        room -= len(line)
                data = b"".join(chunks)
                right = stream.tell()
                if (last + 1 in offsets and right != offsets[last + 1]
                        or right > revision[2] or b"\0" in data):
                    return None
                content = data.decode("utf-8")
                if len(content.splitlines()) != last - first + 1:
                    return None
                added.append({
                    "path": path, "sha256": digest, "source_revision": list(revision), "total_lines": total,
                    "start_line": first, "end_line": last, "content": content, "bytes_read": len(data),
                    "byte_range": [offsets[first], right],
                })
            if stat_revision(os.fstat(stream.fileno())) != revision or source_revision(root, path) != revision:
                return None
    except (InterruptedError, TimeoutError):
        raise
    except (OSError, ValueError):
        return None

    result = _reconstruct_from_retained(
        path, tuple([*usable, *added]), start_line=start, end_line=end, max_chars=max_chars, revision=revision,
    )
    if not result or not result.get("ok"):
        return None
    new = sum(max(0, min(last, result["end_line"]) - first + 1) for first, last in missing)
    result.update(new_source_lines=new, reused_source_lines=result["end_line"] - start + 1 - new)
    result.update(reused=False, cache_hit=False, physical_line_ranges=missing,
                  physical_bytes_read=sum(row["bytes_read"] for row in added))
    return result


def read_source(root: Path, path: str, *, start_line=None, end_line=None, max_chars=None,
                retained: tuple[dict, ...] = (), snapshot: SourceSnapshot | None = None,
                remember_snapshot: Callable[[SourceSnapshot], None] | None = None) -> dict:
    from mana_agent.multi_agent.agents.tool_runner_agent import current_operation

    root = Path(root).resolve()
    operation = current_operation()
    capture = operation is not None and operation.request.tool_name in FILE_EVIDENCE_READS | {
        "read_symbol", "context_read_artifact", "retrieve_repository_evidence",
    }
    retained = _retained_for(path, retained)
    if snapshot is None:
        lookup = _snapshot_lookup.get()
        if lookup is not None:
            try:
                snapshot = lookup(path)
            except Exception:
                snapshot = None
        if snapshot is None and capture:
            snapshot = operation.source_snapshots.get(path)
    current_revision = source_revision(root, path)
    if snapshot is None:
        snapshot = _managed_snapshot(operation, root, path, current_revision)
    snapshot_hit = snapshot is not None and snapshot.matches(root, path, current_revision)
    def report(kind, **fields):
        if operation is not None:
            from mana_agent.observability.events import emit

            emit("coding.source_read", task_id=operation.request.task_id, operation_id=operation.request.operation_id,
                 source_read=kind, **fields)

    if not snapshot_hit:
        reconstructed = _reconstruct_from_retained(
            path, retained, start_line=start_line, end_line=end_line, max_chars=max_chars,
            revision=current_revision,
        )
        if reconstructed is not None:
            if capture and reconstructed.get("ok"):
                operation.revalidated_source_ranges[path] = (current_revision, reconstructed["sha256"])
            report("retained_hit", lines=reconstructed.get("reused_source_lines", 0))
            return reconstructed
        gap_result = _read_retained_gaps(root, path, retained, current_revision, start_line=start_line,
                                         end_line=end_line, max_chars=max_chars,
                                         check_active=operation.check_active if operation is not None else None)
        if gap_result is not None:
            if capture:
                operation.revalidated_source_ranges[path] = (current_revision, gap_result["sha256"])
            report("missing_intervals", lines=gap_result.get("new_source_lines", 0),
                   retained_lines=gap_result.get("reused_source_lines", 0),
                   intervals=gap_result.get("physical_line_ranges"), bytes_read=gap_result.get("physical_bytes_read"))
            return gap_result
        if retained:
            report("fallback", source_read_reason="no_current_seekable_boundary")
        snapshot = source_snapshot(root, path)
        if remember_snapshot is not None and len(snapshot.data) <= SOURCE_OUTPUT_BYTES:
            remember_snapshot(snapshot)
    if snapshot_hit:
        report("snapshot_hit")
    if capture:
        operation.source_snapshots[path] = snapshot
    data, digest = snapshot.data, snapshot.digest
    text = data.decode("utf-8", errors="replace")
    lines = text.splitlines(keepends=True)
    start = max(1, int(start_line or 1))
    end = min(int(end_line or len(lines)), len(lines))
    if end_line is not None and int(end_line) < start:
        raise ValueError("Source range is reversed")
    if start > max(1, len(lines)):
        return {"ok": False, "path": path, "total_lines": len(lines), "error_code": "SOURCE_RANGE_NOT_FOUND",
                "error": f"Requested start line {start} is beyond the end of this file."}
    requested_end = end
    selected_lines = []
    covered: set[int] = set()
    retained_refs = []
    for row in retained:
        if (not isinstance(row, dict) or row.get("sha256") != digest
                or type(row.get("start_line")) is not int or type(row.get("end_line")) is not int
                or not isinstance(row.get("content"), str)):
            continue
        first, last = max(start, row["start_line"]), min(end, row["end_line"])
        if first > last:
            continue
        retained_lines = row["content"].splitlines(keepends=True)
        if len(retained_lines) != row["end_line"] - row["start_line"] + 1:
            continue
        matched = False
        for number in range(first, last + 1):
            current_line = lines[number - 1]
            # A persisted result can have been redacted or compacted after the receipt.
            if matches_retained_source(retained_lines[number - row["start_line"]], current_line):
                covered.add(number)
                matched = True
        if matched:
            for ref in row.get("repository_evidence_refs") or ():
                if ref not in retained_refs:
                    retained_refs.append(ref)
    remaining = max_chars
    for number in range(start, end + 1):
        line = lines[number - 1]
        size = len(line.encode("utf-8"))
        if remaining is not None:
            if size > remaining:
                break
            remaining -= size
        selected_lines.append(line)
    content = "".join(selected_lines)
    end = start + len(selected_lines) - 1
    content_truncated = end < requested_end
    complete = start == 1 and end == len(lines)
    source = EvidenceSource(path=path, sha256=digest,
                            start_line=start if end >= start else None,
                            end_line=end if end >= start else None, excerpt=content[:12000])
    result = {"ok": True, "path": path, "content": content, "start_line": start,
              "end_line": end, "total_lines": len(lines), "sha256": source.sha256,
              "file_size_bytes": len(data), "bytes_read": len(content.encode("utf-8")),
              "source_revision": list(snapshot.revision),
              "complete": complete, "partial": not complete, "truncated": content_truncated,
              "source_evidence": source.model_dump(mode="json")}
    if selected_lines and text.encode("utf-8") == data and all(line.endswith("\n") for line in lines[:-1]):
        byte_start = sum(len(line.encode("utf-8")) for line in lines[:start - 1])
        result["byte_range"] = [byte_start, byte_start + result["bytes_read"]]
    reused_lines = sum(number <= end for number in covered)
    if reused_lines:
        result["reused_source_lines"] = reused_lines
        result["new_source_lines"] = len(selected_lines) - reused_lines
        if reused_lines == len(selected_lines):
            result.update(reused=True, cache_hit=True)
            if not snapshot_hit:
                result["source_revalidated"] = True
            if retained_refs:
                result["reused_source_refs"] = retained_refs
    if content_truncated:
        result.update(content_truncated=True, next_start_line=end + 1)
        if not selected_lines:
            result.update(ok=False, error_code="SOURCE_LINE_EXCEEDS_BUDGET",
                          error="No full line fits the remaining output budget. Use a focused search or a smaller tool group.")
    return result


_SOURCE_GROUPS = ("files", "symbols", "edges", "references", "relationships", "locations",
                  "source_locations", "candidates")
FILE_EVIDENCE_READS = frozenset({"read_file", "read_symbol", "batch_read_files", "repo_batch_read"})
SOURCE_OBSERVATION_TOOLS = frozenset({
    "read_file", "read_symbol", "ls", "list_files", "find_symbols", "call_graph", "navigate_symbol",
    "repository_map", "retrieve_repository_evidence", "batch_read_files", "repo_batch_read",
})


def source_rows(result: dict):
    """Individual observations with source stamps, including projected tool results."""
    if "source_evidence" in result:
        yield result
    for key in _SOURCE_GROUPS:
        rows = result.get(key)
        if isinstance(rows, list):
            yield from (row for row in rows if isinstance(row, dict) and "source_evidence" in row)


def exact_source_rows(tool: str, result: dict):
    """Yield complete returned ranges from admitted reads, keeping search previews separate."""
    from mana_agent.repository_evidence.models import supported_observation

    if result.get("model_context_truncated") or result.get("stale"):
        return
    if tool == "investigate_repository":
        for observation in result.get("observations") or ():
            if isinstance(observation, dict) and isinstance(payload := observation.get("result"), dict):
                child = observation.get("tool")
                if isinstance(child, str) and child in FILE_EVIDENCE_READS:
                    yield from exact_source_rows(child, payload)
        return
    if tool not in FILE_EVIDENCE_READS | {
        "context_read_artifact", "retrieve_repository_evidence", "read_symbol",
    }:
        return
    for row in source_rows(result):
        stamp = row.get("source_evidence")
        revision, content = row.get("source_revision"), row.get("content")
        if (not isinstance(stamp, dict) or not supported_observation(row)
                or not isinstance(stamp.get("sha256"), str) or len(stamp["sha256"]) != 64
                or row.get("truncated") or row.get("model_context_truncated") or row.get("coverage") == "excerpt"
                or not isinstance(revision, (list, tuple)) or len(revision) != 5
                or not all(type(value) is int for value in revision) or not isinstance(content, str)):
            continue
        start, end = stamp.get("start_line"), stamp.get("end_line")
        if (type(start) is int and type(end) is int and 0 < start <= end
                and len(content.splitlines()) == end - start + 1):
            yield row
        elif row.get("complete") is True and row.get("total_lines") == 0 and content == "":
            yield row


def project_source_observations(result: dict) -> dict:
    """Keep independent supported rows and the tool receipt when discovery is incomplete."""
    projected = dict(result)
    for key in _SOURCE_GROUPS:
        rows = result.get(key)
        if isinstance(rows, list):
            projected[key] = [row for row in rows if not isinstance(row, dict)
                              or (supported_observation(row) if "source_evidence" in row
                                  else not has_unknown_evidence(row))]
    metadata = {k: v for k, v in projected.items() if k not in ("execution", "mutations")}
    if has_unknown_evidence(metadata) or ("source_evidence" in projected and not supported_observation(metadata)):
        return {key: projected[key] for key in ("ok", "execution", "mutations", "error", "error_code")
                if key in projected}
    return projected


def source_stamps(row: dict):
    """Return the source locations a single observation depends on."""
    for key in ("source_evidence", "target_evidence"):
        if isinstance(stamp := row.get(key), dict):
            yield stamp


def ingest_operation(authority, result, *, snapshots=None, revalidated_ranges=None) -> None:
    """Maintain evidence once from the admitted read or settled mutation."""
    from mana_agent.coding.file_evidence import (
        EvidenceConflict, assignment_state, ensure_evidence, record_agent_edit, store_for,
    )
    from mana_agent.observability.events import emit
    from mana_agent.workspaces.paths import repository_id_for_path

    context = authority.activity
    if result.tool_name == "context_read_artifact":
        return
    root = Path(result.result.get("execution", {}).get("workspace_root") or authority.workspace.worktree_path)
    repository_id = getattr(context, "repository_id", None) or repository_id_for_path(
        getattr(authority.workspace, "repository_path", None) or root,
    )
    store = store_for(root, repository_id)
    assignment = assignment_state(repository_id, result.task_id)
    snapshots = snapshots or {}
    result.result["repository_evidence_refs"] = []
    result.result["file_evidence"] = []
    measurements = []

    if result.mutations and result.status == "success":
        for mutation in result.mutations:
            if mutation.status != "applied":
                continue
            observed = {}
            started = monotonic()
            try:
                if mutation.old_path and mutation.old_path != mutation.path:
                    record_agent_edit(store, mutation.old_path, assignment=assignment, deleted=True)
                record = record_agent_edit(
                    store, mutation.path, assignment=assignment, deleted=mutation.operation == "delete",
                    expected_digest=mutation.after_sha256, snapshot=snapshots.get(mutation.path),
                    metrics=observed,
                )
            except (OSError, ValueError, EvidenceConflict):
                result.result["repository_evidence_warning"] = "Evidence could not be refreshed from the mutation receipt."
                measurements.append(({"evidence_reason": "conflict"}, (monotonic() - started) * 1000))
                continue
            if mutation.operation == "delete":
                observed["evidence_reason"] = "deleted"
            if record is not None and observed.get("evidence_refreshed"):
                result.result["file_evidence"].append(record)
            measurements.append((observed, (monotonic() - started) * 1000))

    if not result.mutations and result.tool_name in FILE_EVIDENCE_READS:
        seen = set()
        for row in result.result.get("files", [result.result]):
            if not isinstance(row, dict) or not row.get("ok") or not (path := row.get("path")) or path in seen:
                continue
            seen.add(path)
            observed = {}
            started = monotonic()
            try:
                record = ensure_evidence(
                    store, path, assignment=assignment, snapshot=snapshots.get(path),
                    expected_digest=row.get("sha256") or (row.get("source_evidence") or {}).get("sha256"),
                    observed_range=(revalidated_ranges or {}).get(path), metrics=observed,
                )
            except (OSError, ValueError, EvidenceConflict):
                result.result["repository_evidence_warning"] = "Evidence could not be refreshed from the source receipt."
                measurements.append(({"evidence_reason": "conflict"}, (monotonic() - started) * 1000))
                continue
            if record is not None and observed.get("evidence_refreshed"):
                result.result["file_evidence"].append(record)
            if row.get("cache_hit") or row.get("reused"):
                observed["redundant_read_avoided"] = True
            measurements.append((observed, (monotonic() - started) * 1000))

    if measurements:
        reasons = {row["evidence_reason"] for row, _ in measurements if row.get("evidence_reason")}
        emit(
            "coding.evidence", task_id=result.task_id, operation_id=result.operation_id,
            tool_name=result.tool_name,
            evidence_needed=any(row.get("evidence_needed") for row, _ in measurements),
            evidence_cache_hit=any(row.get("evidence_cache_hit") for row, _ in measurements),
            evidence_reason=next(iter(reasons)) if len(reasons) == 1 else "mixed",
            evidence_lookup_ms=sum(elapsed for row, elapsed in measurements if not row.get("evidence_refreshed")),
            evidence_refresh_ms=sum(elapsed for row, elapsed in measurements if row.get("evidence_refreshed")),
            evidence_files_reused=sum(bool(row.get("evidence_cache_hit")) for row, _ in measurements),
            evidence_files_refreshed=sum(bool(row.get("evidence_refreshed")) for row, _ in measurements),
            redundant_reads_avoided=sum(bool(row.get("redundant_read_avoided")) for row, _ in measurements),
        )
