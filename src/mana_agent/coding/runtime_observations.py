"""Deliver retained native observations at a legal model decision boundary."""

from __future__ import annotations

import asyncio
from bisect import bisect_left, bisect_right
from contextlib import contextmanager
from dataclasses import replace
from itertools import islice
import json
import re
from time import monotonic
from pathlib import Path
from threading import Event

from mana_agent.coding.observation_requirements import BATCH_READ_TOOLS
from mana_agent.multi_agent.communication.broadcast import BroadcastScope, Subscription
from mana_agent.tools.repository_search import BATCH_SEARCH_TOOLS, effective_text_search_options


WAIT_FOR_SOURCE = "wait_for_sibling_source"
INLINE_SOURCE_BYTES = 64_000
_RESTORED_SOURCE_FIELDS = frozenset({
    "ok", "path", "symbol", "source_view", "sha256", "content", "start_line", "end_line",
    "source_evidence", "source_revision", "total_lines",
})
SOURCE_OBSERVATION_TOOLS = frozenset({
    "read_file", "repo_search", "read_symbol", "find_symbols", "navigate_symbol", "call_graph",
})


class ObservationUnavailable(RuntimeError):
    """A selected prerequisite failed revalidation before another model decision."""

    def __init__(self, event_ids, reason=None):
        super().__init__("The required sibling result is unavailable at the decision boundary")
        self.event_ids = sorted(event_ids)
        self.reason = reason or {"code": "OBSERVATION_NO_CURRENT_RECEIPT"}


def source_wait_tool() -> dict:
    """The native continuation can suspend at a tool boundary without a worker."""
    from mana_agent.coding.observation_requirements import ObservationRequirement

    observation = ObservationRequirement.model_json_schema()
    definitions = observation.pop("$defs", {})
    return {"type": "function", "function": {
        "name": WAIT_FOR_SOURCE,
        "description": ("Wait for a sibling's current, authorized result. Select alone. "
                        "Use a typed requirement for a particular result, or tool and path for a literal source read."),
        "parameters": {
            "type": "object", "additionalProperties": False,
            "$defs": definitions,
            "properties": {
                "tool": {"type": "string", "enum": sorted(SOURCE_OBSERVATION_TOOLS)},
                "path": {"type": "string", "minLength": 1, "maxLength": 500},
                "observation": observation,
            },
        },
    }}


def observation_grant(root_task_id: str) -> str:
    return f"tool-results:{root_task_id}"


def literal_source_versions(root: Path, name: str, arguments: dict) -> dict[str, str] | None:
    """Identify bounded current-source observations with a recheckable input."""
    from mana_agent.tools.repository import selected_file_versions

    if name not in SOURCE_OBSERVATION_TOOLS:
        return None
    if arguments.get("backend") == "lsp" or arguments.get("repository_reason"):
        return None
    paths = arguments.get("paths") or ([arguments["path"]] if arguments.get("path") else [])
    if not isinstance(paths, list) or not 0 < len(paths) <= 16:
        return None
    return selected_file_versions(root, paths)


def observation_input_versions(root: Path, registration, arguments: dict, *, repository_root=None) -> dict[str, str] | None:
    """Fingerprint bounded inputs for sharing and exact execution joins."""
    from mana_agent.tools.repository import selected_file_versions

    policy = registration.observation_policy
    name = registration.name
    if registration.observation_input_fields:
        return declared_input_versions(root, registration.observation_input_fields, arguments)
    if policy in {"source", "evidence"}:
        if arguments.get("backend") == "lsp" or arguments.get("repository_reason"):
            return None
        if name in SOURCE_OBSERVATION_TOOLS:
            versions = literal_source_versions(root, name, arguments)
            if versions:
                return versions
        if name in BATCH_SEARCH_TOOLS:
            # A batch must bind every delegated query to explicit bounded inputs.
            patterns = arguments.get("patterns") or ()
            paths = [path for pattern in patterns for path in (pattern.get("paths") or ())]
            if not patterns or any(not pattern.get("paths") or pattern.get("repository_reason")
                                   for pattern in patterns):
                return None
            paths = list(dict.fromkeys(paths))
            if not paths or len(paths) > 64 or "." in _normalized_paths(paths):
                return None
            return (selected_file_versions(root, paths) or scoped_namespace_versions(
                root, paths, shallow=False, repository_root=repository_root,
            ))
        paths = arguments.get("files") or arguments.get("paths")
        if isinstance(paths, list) and name in {"repo_batch_read", "batch_read_files"}:
            paths = [item.get("path") or item.get("file_path") if isinstance(item, dict) else item for item in paths]
        if policy == "evidence" and arguments.get("mode") == "exact_path" and not paths:
            paths = [arguments.get("query")]
        versions = selected_file_versions(root, paths) if isinstance(paths, list) and 0 < len(paths) <= 32 else None
        if (versions or not paths or name == "repo_search" and "." in _normalized_paths(paths)
                or name in {"read_file", "read_symbol", "repo_batch_read", "batch_read_files"}):
            return versions
        return scoped_namespace_versions(root, paths, shallow=False, repository_root=repository_root)
    if policy == "git":
        from mana_agent.multi_agent.tools.git_tools import git_read_revision

        if Path(root / (arguments.get("repo_path") or ".")).resolve() != root:
            return None
        revision = git_read_revision(root, repository_root=repository_root)
        if not revision:
            return None
        if name == "git.diff" and arguments.get("path"):
            paths = selected_file_versions(root, [arguments["path"]])
            return {"@git": revision, **paths} if paths else None
        if name == "git.log":
            return {"@git": revision}
        if name == "git.show" and re.fullmatch(r"(?:[a-fA-F0-9]{40}|[a-fA-F0-9]{64})",
                                                arguments.get("revision") or ""):
            return {"@git": revision}
        if name == "git.status":
            namespace = scoped_namespace_versions(root, ["."], shallow=False, repository_root=repository_root)
            return {"@git": revision, **namespace} if namespace else None
        return None
    if policy != "listing":
        return None
    # Listings are namespace observations. Include directory fingerprints so a
    # newly created or removed entry invalidates an otherwise identical query.
    paths = arguments.get("paths") or (["."] if name == "ls" or not arguments.get("glob") else [])
    if not paths or arguments.get("repository_reason"):
        return None
    shallow = name == "ls" or (
        paths == ["."] and arguments.get("glob", "**/*") == "**/*"
        and not arguments.get("globs") and not arguments.get("exclude_dirs")
    )
    return scoped_namespace_versions(root, paths, shallow=shallow, directories_only=name == "ls",
                                     repository_root=repository_root)


def declared_input_versions(root, fields, arguments):
    from mana_agent.tools.repository import selected_file_versions

    paths = []
    for field in fields:
        selected = arguments.get(field)
        if isinstance(selected, str) and selected:
            paths.append(selected)
        elif isinstance(selected, list) and selected and all(isinstance(path, str) for path in selected):
            paths.extend(selected)
        else:
            return None
    return selected_file_versions(root, paths) if 0 < len(paths) <= 16 else None


def equivalent_read_arguments(registration, arguments):
    """Normalize only defaults whose registered implementation has fixed semantics."""
    defaults = {
        "repo_search": {"glob": "**/*", "regex": False, "case_sensitive": True, "context": 0, "limit": 100},
        "list_files": {"glob": "**/*", "limit": 200},
        "git.diff": {"staged": False},
        "git.log": {"limit": 10, "oneline": True},
    }.get(registration.name, {})
    return defaults | arguments


def scoped_namespace_versions(root: Path, paths, *, shallow, directories_only=False, repository_root=None):
    """Bound exact execution sharing to inputs with an enumerable namespace."""
    from mana_agent.human_inbox.models import canonical_digest
    from mana_agent.multi_agent.tools.git_tools import git_read_revision
    from mana_agent.tools.repository import normalize_discovery_path

    pending = list(paths)
    if len(pending) > 32 or not all(isinstance(path, str) for path in pending):
        return None
    versions = {}
    try:
        while pending:
            path = normalize_discovery_path(pending.pop(), allow_root_listing=True)
            target = root / path
            if target.resolve() != target or len(versions) >= 512:
                return None
            stat = target.stat()
            versions[path] = (stat.st_dev, stat.st_ino, stat.st_mode, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size)
            if target.is_dir() and (not shallow or path == "."):
                for entry in target.iterdir():
                    if len(pending) + len(versions) >= 512:
                        return None
                    if entry.name in {".git", ".mana"} or directories_only and not entry.is_dir():
                        continue
                    pending.append(entry.relative_to(root).as_posix())
        ignore_versions = {}
        for path in paths:
            for parent in (root / path, *(root / path).parents):
                if not parent.is_relative_to(root):
                    break
                ignore = parent / ".gitignore"
                if ignore.is_symlink():
                    return None
                if ignore.is_file():
                    stat = ignore.stat()
                    ignore_versions[str(ignore)] = (stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns)
        revision = git_read_revision(root, repository_root=repository_root)
        if (root / ".git").exists() and not revision and not shallow:
            return None
        return {"@scope": canonical_digest([versions, ignore_versions, revision])}
    except (OSError, ValueError):
        return None


def evidence_versions(root: Path, body: dict) -> tuple[dict[str, str], dict[str, list[int]]] | None:
    """Verify the published candidate anchors without turning rank into coverage."""
    from mana_agent.repository_evidence.observations import source_snapshot, source_stamps

    if body.get("stale") or body.get("repository_evidence_warning"):
        return None
    versions = {}
    try:
        for row in body.get("candidates", ()):
            for stamp in source_stamps(row):
                path, digest = stamp["path"], stamp["sha256"]
                if path in versions and versions[path] != digest:
                    return None
                versions[path] = digest
        snapshots = {path: source_snapshot(root, path) for path in versions}
        if snapshots and all(snapshot.digest == versions[path] for path, snapshot in snapshots.items()):
            return versions, {path: list(snapshot.revision) for path, snapshot in snapshots.items()}
    except (KeyError, OSError, ValueError):
        pass
    return None


def _normalized_paths(paths):
    from mana_agent.tools.repository import normalize_discovery_path

    try:
        return list(dict.fromkeys(normalize_discovery_path(path, allow_root_listing=True) for path in paths))
    except (AttributeError, TypeError, ValueError):
        return []


def _scope(arguments):
    return _normalized_paths(arguments.get("paths") or ([arguments["path"]] if arguments.get("path") else []))


def _current_batch_read_row(row, versions):
    path = row.get("path")
    revision = row.get("source_revision")
    execution = row.get("execution") or {}
    return (row.get("ok") is True and not row.get("content_truncated")
            and not (row.get("cancelled") or row.get("timed_out") or row.get("permission_required"))
            and execution.get("status", "success") == "success"
            and path and path == row["source_evidence"].get("path")
            and revision is not None and versions.get(path) == ":".join(map(str, revision)))


def _source_selector_rows(registration, body, sharing, *, serialized, raw_body):
    from mana_agent.repository_evidence.observations import exact_source_rows, source_rows, source_stamps

    name = registration.name
    args = sharing["arguments"]
    versions = sharing.get("evidence_versions") or sharing.get("source_versions") or {}
    if name == "repo_search" or name in BATCH_SEARCH_TOOLS:
        queries = [(None, args, body)] if name == "repo_search" else [
            (index, pattern, row)
            for index, (pattern, row) in enumerate(zip(args.get("patterns", ()), body.get("results", ())))
            if row.get("index") == index and pattern.get("query") == row.get("query")
        ]
        for index, selection, row in queries:
            scope = _scope(selection)
            status = row.get("search_status")
            partial = bool(row.get("truncated") or row.get("model_context_truncated"))
            if row.get("ok") is not True or status not in {"matches", "no_matches"} or not scope:
                continue
            options = effective_text_search_options(name, selection)
            encoded = json.dumps(row, ensure_ascii=False, default=str)
            position = serialized.find(encoded) if serialized is not None else -1
            fields = {"query": selection.get("query"), "scope": scope, "source_view": "working_tree",
                      "outcome": "partial" if partial else status, "partial": partial,
                      "subquery_index": index, "search_options": options,
                      "fields": sorted(set(row) | {"query", "scope", "subquery_index"}),
                      "result_span": [position, position + len(encoded)] if position >= 0 else None}
            if status == "no_matches" and not partial and row.get("exhaustive") is True:
                namespace = versions.get("@scope")
                if all(path in versions for path in scope) or namespace:
                    for path in scope:
                        yield {**fields, "path": path, "revision": versions.get(path) or namespace,
                               **({"namespace_scope": scope} if namespace else {})}
            elif status == "matches":
                hits = {}
                for match in row.get("matches", ())[:128]:
                    paths = _normalized_paths([match.get("file")])
                    if not paths:
                        continue
                    record = json.dumps(match, ensure_ascii=False, default=str)
                    offset = encoded.find(record)
                    if position >= 0 and offset >= 0:
                        spans = hits.setdefault(paths[0], [])
                        if len(spans) < 16:
                            spans.append([position + offset, position + offset + len(record)])
                for path, spans in hits.items():
                    yield {**fields, "path": path, "match_spans": spans,
                           "revision": versions.get(path) or versions.get("@scope")}
        return

    exact = {id(row) for row in exact_source_rows(name, body)
             if name not in BATCH_READ_TOOLS or _current_batch_read_row(row, versions)}
    originals = {
        (row.get("path"), row.get("start_line"), row.get("end_line"), row.get("sha256")): row
        for row in exact_source_rows(name, raw_body or {})
    }
    candidates = [*source_rows(body)]
    if registration.observation_policy == "evidence":
        candidates.extend(body.get("candidates", ()))
    remaining_offsets = 8192
    for row in candidates:
        for stamp in source_stamps(row):
            paths = _normalized_paths([stamp.get("path")])
            if not paths or not stamp.get("sha256"):
                continue
            path = paths[0]
            witness = {"path": path, "symbol": stamp.get("symbol"), "source_view": "working_tree",
                       "revision": stamp["sha256"], "query": args.get("query"), "scope": _scope(args)}
            exact_row = id(row) in exact and stamp is row["source_evidence"]
            if name in BATCH_READ_TOOLS:
                if not exact_row:
                    continue
                witness["outcome"] = "success"
            if exact_row:
                witness.update(partial=False, fields=sorted(set(row) | _RESTORED_SOURCE_FIELDS))
            first, last = stamp.get("start_line"), stamp.get("end_line")
            # Only a stamped source span can authorize a range dependency.
            if type(first) is int and type(last) is int and 0 < first <= last:
                witness["range"] = [first, last]
                if exact_row:
                    original = originals.get((row.get("path"), first, last, stamp["sha256"]))
                    witness.update(_content_offsets(row, serialized, original=original, limit=remaining_offsets))
                    remaining_offsets -= len(witness.get("line_offsets", ()))
            yield witness


def _content_offsets(row, serialized, *, original, limit):
    """Map exact source lines onto JSON character offsets, separate from file bytes."""
    if serialized is None or limit < 2:
        return {}
    content = row["content"]
    encoded = json.dumps(content, ensure_ascii=False)
    serialized_row = json.dumps(row, ensure_ascii=False, default=str)
    row_start = serialized.find(serialized_row)
    prefix = '"content": ' + encoded
    start = serialized_row.find(prefix)
    if row_start < 0 or start < 0:
        return {}
    offset = row_start + start + len('"content": "')
    offsets = [offset]
    lines = content.splitlines(keepends=True)
    # A bounded index can still restore a smaller early slice of a very large receipt.
    for line in lines[:min(4096, limit - 1)]:
        offsets.append(offsets[-1] + len(json.dumps(line, ensure_ascii=False)) - 2)
    indexed = {"line_offsets": offsets, "source_revision": row["source_revision"],
               "total_lines": row.get("total_lines"), "row_span": [row_start, row_start + len(serialized_row)]}
    if original and original["content"] == content and original.get("source_revision") == row["source_revision"]:
        from mana_agent.repository_evidence.observations import source_byte_boundaries

        boundaries = source_byte_boundaries(original)
        if boundaries:
            first = original["start_line"]
            indexed["byte_offsets"] = [boundaries[number] for number in range(first, first + len(offsets))]
    return indexed


def result_selector(registration, result, body, sharing, *, serialized=None, raw_body=None):
    """Generate predicates from the same redacted representation the recipient can read."""
    arguments = sharing.get("arguments", {})
    visible = sharing.get("facts", body)
    kind = "mutation" if visible.get("changes") else registration.observation_policy
    paths = _normalized_paths(arguments.get("paths") or ([arguments["path"]] if arguments.get("path") else []))
    if kind == "listing" and not paths and not arguments.get("glob"):
        paths = ["."]
    rows = (list(islice(_source_selector_rows(registration, body, sharing, serialized=serialized, raw_body=raw_body), 128))
            if kind in {"source", "evidence"} else [])
    changes = visible.get("changes", ())
    inputs = visible.get("verification_inputs") or visible.get("command_inputs") or {}
    paths = sorted(set(paths) | set(inputs) | {row["path"] for row in changes if row.get("path")}
                   | {row["path"] for row in rows})
    fields = set(visible) - {"verification_inputs", "command_inputs"}
    if registration.name == "repo_search" or registration.name in BATCH_SEARCH_TOOLS:
        fields.update(("query", "scope", "matches", "search_status", "truncated", "ok"))
    if inputs:
        fields.update(("input_count", "input_digest"))
    partial = bool(body.get("truncated") or body.get("model_context_truncated")
                   or body.get("retrieval_status") == "partial" or visible.get("complete_changes") is False)
    outcome = body.get("search_status") or body.get("retrieval_status") or result.status
    namespace = "@scope" in (sharing.get("source_versions") or {})
    no_absence_proof = outcome == "no_matches" and (not rows or namespace and body.get("exhaustive") is not True)
    if registration.name in BATCH_SEARCH_TOOLS:
        no_absence_proof = namespace and any(
            row.get("search_status") == "no_matches" and row.get("exhaustive") is not True
            for row in body.get("results", ())
        )
        partial |= any(row.get("truncated") or row.get("model_context_truncated") for row in body.get("results", ()))
    partial |= no_absence_proof
    return {
        "kind": kind, "outcome": "partial" if partial else outcome,
        "fields": sorted(fields), "paths": paths, "rows": rows,
        "scope": body.get("scope") or arguments.get("paths") or paths,
        "query": arguments.get("query"), "partial": partial,
        **({"absence_unavailable": "no_exhaustive_versioned_scope"} if no_absence_proof else {}),
        "reused": bool(body.get("reused") or body.get("cache_hit")),
        "source_view": visible.get("git_view", "working_tree" if registration.repository else ""),
        "criteria": [visible[key] for key in ("criterion", "command_identity") if visible.get(key)],
        "effects": [[row["path"], row["operation"]] for row in changes if row["status"] == "applied"],
    }


def versions_are_current(root: Path, registration, sharing: dict, *, repository_root=None) -> bool:
    from mana_agent.repository_evidence.observations import source_digest

    versions = sharing.get("source_versions")
    if versions:
        if registration is None:
            fields = sharing.get("declared_input_fields") or ()
            if not fields or versions != declared_input_versions(root, fields, sharing["arguments"]):
                return False
        elif versions != observation_input_versions(root, registration, sharing["arguments"], repository_root=repository_root):
            return False
    anchors = sharing.get("evidence_versions")
    if checkout := sharing.get("evidence_checkout"):
        from mana_agent.tools.hybrid_retrieval import _marker_digest
        from mana_agent.tools.structural_analysis import checkout_marker

        if checkout != _marker_digest(checkout_marker(root, repository_root)):
            return False
    try:
        if anchors and (recorded := sharing.get("evidence_stat_versions")):
            from mana_agent.repository_evidence.observations import source_revision

            if set(recorded) != set(anchors) or any(tuple(stamp) != source_revision(root, path)
                                                   for path, stamp in recorded.items()):
                return False
        elif anchors and any(source_digest(root, path) != digest for path, digest in anchors.items()):
            return False
    except (OSError, ValueError):
        return False
    return bool(versions or anchors)


def source_receipt_reference(generation: int, operation_id: str, versions: dict[str, str]) -> str:
    from mana_agent.human_inbox.models import canonical_digest

    return f"receipt:{generation}:{canonical_digest(versions)}:{operation_id}"


def receipt_facts(registration, result, public_result: dict, *, arguments: dict, action_id: str = "") -> dict:
    """Project registered fields and host-observed facts without copying raw output."""
    if registration.broadcast_fields and result.status == "success":
        selected = {key: public_result[key] for key in registration.broadcast_fields if key in public_result}
        if len(json.dumps(selected, ensure_ascii=False).encode("utf-8")) <= 8000:
            return selected
    if registration.category == "git" and registration.effect == "read_only" and result.exit_code is not None:
        view = {
            "git.status": "index_and_working_tree",
            "git.diff": "index_diff" if arguments.get("staged") else "working_tree_diff",
            "git.log": "commit_history",
            "git.show": "selected_commit",
        }.get(registration.name, "repository_metadata")
        facts = {"git_view": view, "exit_code": result.exit_code}
        stdout = public_result.get("stdout")
        if result.status == "success" and isinstance(stdout, str):
            if view == "index_and_working_tree" and (arguments.get("porcelain") or arguments.get("short")):
                facts["status_line_count"] = len(stdout.splitlines())
            if view == "selected_commit" and arguments.get("revision"):
                facts["selected_revision"] = arguments["revision"]
            if view == "commit_history" and arguments.get("oneline", True):
                facts["commits"] = [line.split()[0] for line in stdout.splitlines()[:32]
                                    if re.match(r"^[a-fA-F0-9]{7,64} ", line)]
        if (view == "working_tree_diff" or view == "index_diff") and arguments.get("path"):
            if result.status == "success" and isinstance(stdout, str) and len(stdout.encode("utf-8")) <= 8000:
                facts["diff"] = stdout
        return facts
    if registration.repository and (registration.effect in {"command", "mutation"} or registration.category == "verify"):
        mutations = public_result.get("mutations", ())
        changes = [{key: row.get(key) for key in ("path", "old_path", "operation", "status", "before_sha256", "after_sha256")}
                   for row in mutations[:32] if row.get("status") in {"applied", "rolled_back", "partial"}]
        if changes:
            return {"changes": changes, "complete_changes": len(mutations) == len(changes),
                    "supervisor_action_id": action_id} if action_id else {}
        if result.exit_code is not None and (action_id or registration.category == "verify"):
            facts = {"exit_code": result.exit_code}
            if action_id:
                facts["supervisor_action_id"] = action_id
            diagnostics = public_result.get("diagnostics")
            if isinstance(diagnostics, list):
                facts["diagnostics"] = [
                    {key: value[:350] if isinstance(value, str) else value
                     for key, value in row.items()
                     if key in {"id", "category", "severity", "code", "line", "column", "message"}
                     and isinstance(value, (str, int))}
                    for row in diagnostics[:4] if isinstance(row, dict)
                ]
            if registration.category == "verify" and public_result.get("verification_progress_digest"):
                source = public_result.get("source_versions")
                inputs = public_result.get("input_versions")
                if isinstance(source, dict) and isinstance(inputs, dict):
                    versions = source | inputs
                    if 0 < len(versions) <= 128 and "unavailable" not in versions.values():
                        facts["verification_inputs"] = versions
                        facts["counts_as_verification"] = False
                        for key in ("criterion", "command_identity", "passed", "verification_kind"):
                            if key in public_result:
                                facts[key] = public_result[key]
            if action_id or facts.get("verification_inputs"):
                return facts
    return {}


def settlement_sharing(root, registration, result, body, arguments, source_before, *, action_id="",
                       repository_root=None, command_inputs=None, serialized=None, raw_body=None):
    if registration is None or arguments is None:
        return None
    sharing = {"arguments": arguments}
    policy = registration.observation_policy
    if policy == "evidence" and result.status == "success":
        if anchors := evidence_versions(root, body):
            sharing["evidence_versions"], sharing["evidence_stat_versions"] = anchors
        if body.get("checkout_sha256"):
            sharing["evidence_checkout"] = body["checkout_sha256"]
        if sharing.get("evidence_versions"):
            coverage = body.get("coverage") or {}
            sharing["evidence_projection"] = {
                "scope": body.get("scope", []),
                "coverage": {key: coverage[key] for key in
                             ("complete", "limitations", "eligible_files", "files_examined", "indexed_files")
                             if key in coverage},
                "candidates": [
                    {key: row[key] for key in ("source_evidence", "target_evidence", "kind", "freshness", "resolution")
                     if key in row}
                    for row in body.get("candidates", ())[:12]
                ],
                "candidate_count": len(body.get("candidates", ())),
            }
            for row in sharing["evidence_projection"]["candidates"]:
                for key in ("source_evidence", "target_evidence"):
                    if isinstance(row.get(key), dict):
                        row[key] = {field: value for field, value in row[key].items() if field != "excerpt"}
    if (source_before and not body.get("stale") and not body.get("repository_evidence_warning")
            and source_before == observation_input_versions(root, registration, arguments, repository_root=repository_root)):
        sharing["source_versions"] = source_before
        if registration.observation_input_fields:
            sharing["declared_input_fields"] = registration.observation_input_fields
    facts = receipt_facts(registration, result, body, arguments=arguments, action_id=action_id)
    if facts and policy not in {"source", "evidence"}:
        if policy == "command" and command_inputs and not facts.get("changes"):
            facts["command_inputs"] = command_inputs
        sharing.update(facts=facts, projection=bool(registration.broadcast_fields))
    if policy in {"listing", "git"} and not sharing.get("source_versions"):
        sharing.pop("facts", None)
    if {"source_versions", "evidence_versions", "facts"} & sharing.keys():
        sharing["selector"] = result_selector(registration, result, body, sharing, serialized=serialized, raw_body=raw_body)
        return sharing
    outcome = body.get("retrieval_status") or body.get("search_status")
    if outcome:
        selector = {"outcome": "invalidated" if outcome == "stale" else outcome}
        if outcome == "no_matches" and registration.name == "repo_search":
            selector.update(partial=True, absence_unavailable="no_current_bounded_namespace")
        return {"selector": selector}
    return None


def actionable_observation(observation, requirement=None):
    if not observation:
        return False
    if requirement and requirement.kind != "status" and observation.get("historical"):
        return False
    if "result" in observation or "registered_projection" in observation:
        return True
    if requirement is None:
        return bool(observation.get("page_available"))  # Legacy producer-only dependency.
    return "receipt_facts" in observation or requirement.kind == "status"


def current_receipt_facts(root: Path, supervisor, request: dict, result: dict, facts: dict) -> dict | None:
    from mana_agent.execution_supervisor.models import ActionRequestState
    from mana_agent.human_inbox.models import canonical_digest
    from mana_agent.repository_evidence.models import relative_source
    from mana_agent.repository_evidence.observations import source_digest

    action_id = facts.get("supervisor_action_id")
    if action_id:
        action = supervisor.store.get_action(action_id)
        if (action is None or action.attempt_id != request["attempt_id"]
                or action.attempt_generation != request["attempt_generation"]
                or action.tool_name != request["tool_name"]
                or action.verification_state.get("operation_attempt_id") != result["operation_attempt_id"]
                or action.request_state not in {ActionRequestState.SUCCEEDED, ActionRequestState.FAILED,
                                                ActionRequestState.RECONCILED}):
            return None
    versions = facts.get("verification_inputs") or facts.get("command_inputs") or {}
    paths = {
        row["path"]: row.get("after_sha256") or "missing"
        for row in facts.get("changes", ()) if row["status"] == "applied" and row.get("path")
    }
    for row in facts.get("changes", ()):
        if row["status"] == "applied" and row.get("old_path") and row["old_path"] != row["path"]:
            paths[row["old_path"]] = "missing"
    try:
        for path, expected in (paths | versions).items():
            target = root / relative_source(path)
            if target.resolve() != target:
                return None
            try:
                target.stat()
            except FileNotFoundError:
                actual = "missing"
            else:
                actual = source_digest(root, path)
            if actual != expected:
                return None
    except (OSError, ValueError):
        return None
    if versions:
        return {**{key: value for key, value in facts.items() if key not in {"verification_inputs", "command_inputs"}},
                "input_count": len(versions), "input_digest": canonical_digest(versions)}
    return facts


class AssignmentObservationReadiness:
    """Check committed observations before dispatching a scoped recipient."""

    def __init__(self, hub, root_task_id, root, board, supervisor, wake, *,
                 requirements=None, registry=None, mission_id=""):
        self.hub = hub
        self.root = root
        self.board = board
        self.supervisor = supervisor
        self.requirements = requirements if requirements is not None else {}
        self.registry = registry
        self.wake = wake
        identity = f"{root_task_id}:{mission_id or root_task_id}:assignment-readiness"
        self.subscription = Subscription(
            identity, identity, "main", frozenset({"tool.result", "task"}),
            frozenset({"tool.settled", "tool.waiting_approval", "tool.not_dispatched", "task.coding_admitted"}),
            BroadcastScope(hub.workspace_id, root_task_id),
            grants=frozenset({observation_grant(root_task_id), "broadcast.mission.read"}), wake_on_commit=True,
        )

    @contextmanager
    def listening(self):
        from mana_agent.services.activity_context import current_activity_context
        from mana_agent.services.execution_event_hub import get_execution_event_hub

        sub = self.subscription
        activity = current_activity_context()
        unsubscribe = None

        def lifecycle(event):
            if (event.get("root_task_id") == sub.scope.root_task_id and event.get("type") in {
                "task.updated", "task.cancelled", "task.failed", "task.completed", "worker.claimed",
                "tool.receipt_committed", "approval.resolved", "task.heartbeat", "lease.expired",
            }):
                self.wake()

        self.hub.register_identity(sub.agent_id, role=sub.role, grants=sub.grants)
        try:
            self.hub.subscribe(sub, lambda _event: self.wake())
            if activity is not None and activity.conversation_id:
                unsubscribe = get_execution_event_hub().subscribe(
                    activity.conversation_id, lifecycle, repository_id=activity.repository_id,
                )
            yield self
        finally:
            if unsubscribe is not None:
                unsubscribe()
            self.hub.unregister_identity(sub.agent_id)

    def ready_event(self, source, recipient, *, excluded=(), event_id=""):
        from mana_agent.repository_evidence.tool_queue import ToolQueueStore

        task = self.board.store.repository.get_task_or_none(recipient)
        producer_task = self.board.store.repository.get_task_or_none(source)
        if task is None or producer_task is None:
            return ""
        unavailable = (task.mode_workflow or {}).get("observation_unavailable") or {}
        excluded = set(excluded) | set(unavailable.get("event_ids") or ())
        producer = self.supervisor.store.get_task_or_none(source)
        requirement = self.requirements.get(recipient)
        if (producer is None or producer.cancellation_status and (
                not requirement or requirement.kind != "status")
                or task.root_task_id != producer_task.root_task_id
                or task.root_task_id != self.subscription.scope.root_task_id):
            return ""
        actor = self.registry.agents.get(task.owner_agent_id) if self.registry is not None else None
        if requirement and requirement.kind == "status" and requirement.operation_id and not requirement.job_id:
            undispatched = f"tool-not-dispatched:{source}:{producer.attempt_generation}:{requirement.operation_id}"
            event = self.hub.subscribed_event(self.subscription.subscriber_id, undispatched)
            if (event and undispatched not in excluded and (not event_id or event_id == undispatched) and undispatched_matches(event, requirement)
                    and event["attempt_id"] == producer.attempt_id
                    and event["owner"] == producer_task.owner_agent_id
                    and requirement.tool not in task.forbidden_tools
                    and (not task.allowed_tools or requirement.tool in task.allowed_tools)
                    and (not actor or not actor.allowed_tools or requirement.tool in actor.allowed_tools)):
                return undispatched
        from mana_agent.tool_runtime.providers import builtin_tools

        receipts = ToolQueueStore(self.hub.db)
        binding = builtin_tools().resolve(requirement.tool) if requirement else None
        for event, request, result, sharing in receipts.observation_events(
            root_task_id=task.root_task_id, producer=source, generation=producer.attempt_generation,
            tool=requirement.tool if requirement else "", tool_identity=binding.identity if binding else "",
            job_id=requirement.job_id if requirement else "", operation_id=requirement.operation_id if requirement else "",
        ):
            name = request["tool_name"]
            if (event["event_id"] in excluded or event_id and event["event_id"] != event_id
                    or not receipt_matches_event(event, request, result)
                    or request["attempt_id"] != producer.attempt_id or request["workspace_root"] != str(self.root)
                    or name in task.forbidden_tools or task.allowed_tools and name not in task.allowed_tools
                    or name in producer_task.forbidden_tools
                    or producer_task.allowed_tools and name not in producer_task.allowed_tools
                    or request["requested_by_agent_id"] not in {
                        producer_task.owner_agent_id, *producer_task.assigned_agent_ids, *producer_task.assigned_subagent_ids,
                    }
                    or actor and actor.allowed_tools and name not in actor.allowed_tools
                    or self.hub.subscribed_event(self.subscription.subscriber_id, event["event_id"]) is None):
                continue
            if self.registry is not None:
                from mana_agent.multi_agent.core.types import AgentState

                origin = self.registry.agents.get(request["requested_by_agent_id"])
                if origin is None or origin.state == AgentState.DONE or origin.allowed_tools and name not in origin.allowed_tools:
                    continue
            legacy_batch = _legacy_batch_read(name, requirement, result, sharing)
            if requirement and not legacy_batch and not requirement.matches(event, request, result, sharing):
                continue
            registration = observation_registration(name, request)
            if registration and (registration.identity != request["tool_identity"]
                                 or registration.revision != request["registration_revision"]
                                 or request["invocation_mode"] not in registration.modes):
                continue
            if requirement and requirement.kind == "status":
                return event["event_id"]
            if not requirement and result["status"] != "success":
                continue
            if facts := sharing.get("facts"):
                if sharing.get("projection"):
                    if registration and not set(facts) <= set(registration.broadcast_fields):
                        continue
                    if not sharing.get("source_versions") or versions_are_current(
                        self.root, registration, sharing, repository_root=self.hub.root,
                    ):
                        return event["event_id"]
                elif requirement:
                    if requirement.kind == "git" and not (registration and versions_are_current(
                        self.root, registration, sharing, repository_root=self.hub.root,
                    )):
                        continue
                    if requirement.kind == "command" and not facts.get("command_inputs"):
                        continue
                    projected = current_receipt_facts(self.root, self.supervisor, request, result, facts)
                    if projected is not None and set(requirement.required_fields) <= projected.keys():
                        return event["event_id"]
            elif ((registration or sharing.get("declared_input_fields")) and result["status"] == "success"
                  and versions_are_current(self.root, registration, sharing, repository_root=self.hub.root)):
                if not requirement:
                    if result.get("trace_complete") and result.get("output_references", {}).get("result"):
                        return event["event_id"]
                    continue
                from mana_agent.coding.read_share import path_authorized
                from mana_agent.services.activity_context import current_activity_context

                activity = current_activity_context()
                if activity is None or not activity.conversation_id or not activity.repository_id:
                    continue
                scope = (task.coding_assignment or {}).get("allowed_scope") or task.investigation_scope
                if not observation_scope_is_allowed(request, sharing, scope):
                    continue

                def can_read(path):
                    return (path_authorized(path, scope) and "read_file" not in task.forbidden_tools
                            and (not task.allowed_tools or "read_file" in task.allowed_tools)
                            and (not actor or not actor.allowed_tools or "read_file" in actor.allowed_tools))

                artifact_scope = {
                    "session_id": activity.conversation_id, "repository_id": activity.repository_id,
                    "workspace_id": self.hub.workspace_id,
                }
                if legacy_batch:
                    sharing = _prove_legacy_batch_rows(requirement, sharing, result, artifact_scope)
                    if not requirement.matches(event, request, result, sharing):
                        continue
                if source_delivery_possible(requirement, sharing, result, artifact_scope, can_read=can_read):
                    return event["event_id"]
        return ""


def undispatched_matches(event, requirement):
    outcome = {"rejected": "denied", "blocked": "waiting_approval"}.get(event["status"], event["status"])
    return (requirement.kind == "status" and not requirement.job_id
            and requirement.operation_id == event["correlation_id"]
            and requirement.tool == event["payload"].get("tool") and requirement.outcome == outcome)


def observation_registration(name, request):
    from mana_agent.coding.adaptive import verification_registration
    from mana_agent.coding.models import ISOLATED_CHECK_TOOL
    from mana_agent.tool_runtime.providers import builtin_tools

    if name == ISOLATED_CHECK_TOOL and request["registration_revision"] == "1-snapshot":
        return verification_registration(read_only=True)
    return builtin_tools().resolve(name)


def observation_scope_is_allowed(request, sharing, scope):
    from mana_agent.coding.read_share import path_authorized

    if not scope or "." in scope:
        return True
    arguments = sharing.get("arguments") or {}
    name = request["tool_name"]
    selected = _scope(arguments)
    if name in BATCH_SEARCH_TOOLS:
        groups = [_scope(pattern) for pattern in arguments.get("patterns", ())]
        if not groups or not all(groups):
            return False
        selected = [path for group in groups for path in group]
    if name == "retrieve_repository_evidence" and arguments.get("mode") == "exact_path":
        selected = _normalized_paths([arguments.get("query")])
    if name in {"read_symbol", "find_symbols", "navigate_symbol", "call_graph", "repo_search",
                "retrieve_repository_evidence"} and not selected:
        return False
    paths = set(selected) | set(sharing.get("evidence_versions") or ())
    paths.update(path for path in sharing.get("source_versions", {}) if not path.startswith("@"))
    selector = sharing.get("selector") or {}
    paths.update(row["path"] for row in selector.get("rows", ()) if row.get("path"))
    return all(path_authorized(path, scope) for path in paths)


def receipt_matches_event(event, request, result):
    return (
        (request["task_id"], request["attempt_id"], request["attempt_generation"], request["tool_call_id"])
        == (event["task_id"], event["attempt_id"], event["attempt_generation"], event["correlation_id"])
        and request["requested_by_agent_id"] == event["owner"]
        and request["decision_id"] == event["causation_id"]
        and result["status"] == event["status"]
    )


def result_artifact_ranges(result):
    """Return the recorded fragments and the contiguous spans they cover."""
    fragments, spans = [], []
    references = result.get("output_references", {}).get("result", ())
    for reference in references:
        start = reference["offset"]
        end = start + reference["length"]
        if (not reference.get("reference") or start < 0 or end <= start
                or fragments and start < fragments[-1][1]):
            continue
        fragments.append((start, end, reference["reference"], reference["bytes"]))
        if spans and spans[-1][1] == start:
            spans[-1][1] = end
        else:
            spans.append([start, end])
    complete = bool(result.get("trace_complete") and len(fragments) == len(references)
                    and len(spans) == 1 and spans[0][0] == 0)
    return fragments, spans, complete


def read_result_fragments(fragments, *, session_id, repository_id, workspace_id, offset, end):
    from mana_agent.context_cost.artifact_store import ArtifactAccessError, ContextArtifactStore

    artifacts = ContextArtifactStore()
    parts = []
    cursor = offset
    try:
        for start, stop, ref, _ in fragments:
            if stop <= cursor or start >= end:
                continue
            if start > cursor:
                return None
            content, kind = artifacts.verified_content(
                ref, session_id=session_id, repository_id=repository_id, workspace_id=workspace_id,
            )
            if kind != "execution/result" or len(content) != stop - start:
                return None
            parts.append(content[cursor - start:min(end, stop) - start])
            cursor = min(end, stop)
        return "".join(parts) if cursor == end else None
    except (ArtifactAccessError, FileNotFoundError, ValueError):
        return None


def read_observation_result(receipt, artifact_scope, span=None):
    fragments, spans, complete = result_artifact_ranges(receipt)
    if span is None:
        if not complete:
            return None
        span = spans[0]
    start, end = span
    if end - start > INLINE_SOURCE_BYTES or not any(left <= start < end <= right for left, right in spans):
        return None
    raw = read_result_fragments(fragments, **artifact_scope, offset=start, end=end)
    if raw is None or len(raw.encode("utf-8")) > INLINE_SOURCE_BYTES:
        return None
    try:
        body = json.loads(raw)
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


def _legacy_batch_read(name, requirement, receipt, sharing):
    return (name in BATCH_READ_TOOLS and requirement is not None and requirement.tool == name
            and requirement.uses_source_rows and requirement.outcome in {"success", "reused"}
            and receipt["status"] == "success" and bool(sharing.get("source_versions"))
            and any(row.get("partial") is False and "outcome" not in row
                    for row in sharing.get("selector", {}).get("rows", ())))


def _prove_legacy_batch_rows(requirement, sharing, receipt, scope):
    """Recover row completeness from already authorized public artifacts."""
    from mana_agent.repository_evidence.observations import exact_source_rows

    selected = sharing["selector"]
    versions = sharing["source_versions"]
    envelope_rows = None
    rows = []
    for row in selected["rows"]:
        rows.append(row)
        if (row.get("partial") is not False or "outcome" in row
                or requirement.path and row.get("path") != requirement.path
                or requirement.symbol and row.get("symbol") != requirement.symbol
                or requirement.revision and row.get("revision") != requirement.revision):
            continue
        if requirement.line_range:
            covered = row.get("range")
            first, last = requirement.line_range
            if not covered or covered[1] < first or covered[0] > last:
                continue
        if span := row.get("row_span"):
            retained = read_observation_result(receipt, scope, span)
            candidates = exact_source_rows(requirement.tool, {"files": [retained]})
        else:
            if envelope_rows is None:
                envelope = read_observation_result(receipt, scope) or {}
                envelope_rows = list(exact_source_rows(requirement.tool, envelope))
            candidates = envelope_rows
        for candidate in candidates:
            stamp = candidate["source_evidence"]
            if (_current_batch_read_row(candidate, versions)
                    and (stamp.get("path"), stamp.get("symbol"), stamp.get("sha256"),
                         [stamp.get("start_line"), stamp.get("end_line")])
                    == (row["path"], row.get("symbol"), row["revision"], row.get("range"))):
                rows[-1] = {**row, "outcome": "success"}
                break
    return {**sharing, "selector": {**selected, "rows": rows}}


def selected_search_result(row, receipt, scope, *, whole_query=False):
    if not row.get("result_span"):
        return None
    result = read_observation_result(receipt, scope, row["result_span"])
    if result is None and row.get("match_spans") and not whole_query:
        # A large batch subquery can still deliver the exact match rows
        # retained within it without restoring the rest of the query output.
        matches = [match for span in row["match_spans"]
                   if (match := read_observation_result(receipt, scope, span)) is not None
                   and match.get("file") == row["path"]]
        result = {"ok": bool(matches), "matches": matches, "search_status": "matches",
                  "truncated": True, "result_scope": "matching_rows"}
    if result is None or result.get("ok") is not True:
        return None
    if row["outcome"] == "no_matches" and (
        result.get("search_status") != "no_matches" or result.get("exhaustive") is not True
        or result.get("matches") or result.get("truncated") or result.get("model_context_truncated")
    ):
        return None
    matches = result.get("matches", ())
    if not whole_query:
        matches = [match for match in matches if match.get("file") == row["path"]]
    if row["outcome"] in {"matches", "partial"} and not matches:
        return None
    if "context" in result and not whole_query:
        result["context"] = [match for match in result["context"] if match.get("file") == row["path"]]
    return {**result, "query": row["query"], "scope": row["scope"], "matches": matches,
            "subquery_index": row["subquery_index"]}


def _source_representation(requirement, row, receipt, scope, *, recover=None, previous=None):
    """Apply the field predicate to one deliverable row or the authorized envelope."""
    fields = set(requirement.required_fields)

    def eligible(body):
        return isinstance(body, dict) and fields <= body.keys()

    if "subquery_index" in row:
        body = selected_search_result(row, receipt, scope, whole_query=bool(requirement.scope and not requirement.path))
        if eligible(body):
            return body, None
        if body is not None:
            envelope = read_observation_result(receipt, scope)
            if eligible(envelope):
                return envelope, None
        return None, {"code": "OBSERVATION_FIELDS_UNAVAILABLE", "required_fields": sorted(fields)}

    needed = requirement.line_range or (tuple(row["range"]) if row.get("line_offsets") else None)
    reason = None
    if needed is not None and eligible(previous) and (
        previous.get("path") == row["path"] and previous.get("sha256") == row["revision"]
        and previous.get("symbol") == row.get("symbol")
        and previous.get("source_view") == row["source_view"]
        and (previous.get("start_line"), previous.get("end_line")) == needed
        and isinstance(previous.get("content"), str)
        and len(previous["content"].splitlines()) == needed[1] - needed[0] + 1
    ):
        return previous, None

    if needed is not None and (row.get("line_offsets") or row.get("interval_rows")):
        body, reason = _compacted_source(row, needed, receipt, scope,
                                         recover if fields <= _RESTORED_SOURCE_FIELDS else None)
        if eligible(body):
            return body, None
        if reason is not None:
            return None, reason

    if row.get("row_span") and not row.get("interval_rows") and needed == tuple(row.get("range", ())):
        selected = read_observation_result(receipt, scope, row["row_span"])
        if eligible(selected):
            return selected, None

    envelope = read_observation_result(receipt, scope)
    if envelope is not None and "files" in envelope:
        # Older receipts may have a source stamp without a line index. Prove
        # the selected row from the retained public batch, including its range.
        from mana_agent.repository_evidence.observations import exact_source_rows

        for candidate in exact_source_rows(requirement.tool, envelope):
            stamp = candidate["source_evidence"]
            if (stamp.get("path") != row["path"] or stamp.get("symbol") != row.get("symbol")
                    or stamp.get("sha256") != row["revision"]):
                continue
            first, last = stamp.get("start_line"), stamp.get("end_line")
            if needed and (first is None or last is None or not first <= needed[0] <= needed[1] <= last):
                continue
            if eligible(candidate):
                if not needed or (first, last) == needed:
                    return candidate, None
                from mana_agent.repository_evidence.observations import source_byte_boundaries

                start, end = needed
                text = "".join(candidate["content"].splitlines(keepends=True)[start - first:end - first + 1])
                offsets = source_byte_boundaries(candidate)
                bounded = {key: candidate[key] for key in _RESTORED_SOURCE_FIELDS if key in candidate}
                if offsets:
                    bounded.update(byte_range=[offsets[start], offsets[end + 1]],
                                   bytes_read=offsets[end + 1] - offsets[start])
                bounded.update(content=text, start_line=start, end_line=end,
                               source_evidence={**stamp, "start_line": start, "end_line": end, "excerpt": text[:12000]})
                if eligible(bounded):
                    return bounded, None
            if not row.get("row_only") and eligible(envelope):
                return envelope, None
        return None, {"code": "OBSERVATION_FIELDS_UNAVAILABLE", "required_fields": sorted(fields)}
    if eligible(envelope) and (
        not needed or "content" not in fields or (
            envelope.get("path") == row["path"] and envelope.get("sha256") == row["revision"]
            and (envelope.get("start_line"), envelope.get("end_line")) == needed
        )
    ):
        return envelope, None
    return None, {"code": "OBSERVATION_FIELDS_UNAVAILABLE", "required_fields": sorted(fields)}


def source_delivery_possible(requirement, sharing, receipt, scope, *, can_read):
    """Predict usable content without dispatching source recovery."""
    if not requirement.uses_source_rows:
        body = read_observation_result(receipt, scope)
        return body is not None and (requirement.tool not in BATCH_READ_TOOLS
                                     or set(requirement.required_fields) <= body.keys())
    for row in requirement.matching_rows(receipt, sharing.get("selector", {}), arguments=sharing.get("arguments")):
        body, reason = _source_representation(requirement, row, receipt, scope)
        if body is not None or (
            reason["code"] == "OBSERVATION_RANGE_UNAVAILABLE" and can_read(row["path"])
            and set(requirement.required_fields) <= _RESTORED_SOURCE_FIELDS
        ):
            return True
    return False


def read_observation_source(row, needed, fragments, *, artifact_scope, deadline=None):
    """Recover complete retained lines and describe the exact uncovered intervals."""
    from mana_agent.coding.read_share import missing_intervals

    first, last = needed
    origin = row["range"][0]
    offsets = row.get("line_offsets", ())
    retained = {}
    available = []
    deadline = deadline if deadline is not None else monotonic() + 2
    fragment_spans = []
    for start, end, _, _ in fragments:
        if fragment_spans and fragment_spans[-1][1] == start:
            fragment_spans[-1][1] = end
        else:
            fragment_spans.append([start, end])
    for start, end in fragment_spans:
        # Locate complete line boundaries in artifact character coordinates.
        left = max(first - origin, bisect_left(offsets, start))
        right = min(last - origin + 1, bisect_right(offsets, end) - 1)
        if left >= right or monotonic() >= deadline or offsets[right] - offsets[left] > INLINE_SOURCE_BYTES * 6:
            continue
        text = read_result_fragments(fragments, **artifact_scope, offset=offsets[left], end=offsets[right])
        try:
            source = json.loads('"' + text + '"') if text is not None else None
        except ValueError:
            continue
        lines = source.splitlines(keepends=True) if isinstance(source, str) else []
        if len(lines) != right - left:
            continue
        retained.update(zip(range(origin + left, origin + right), lines))
        available.append((origin + left, origin + right - 1))
    return retained, missing_intervals((first, last), available)


def _compacted_source(row, needed, receipt, artifact_scope, recover=None):
    fragments, _, _ = result_artifact_ranges(receipt)
    from mana_agent.coding.read_share import missing_intervals

    first, last = needed
    if last - first >= 4096:
        return None, {"code": "OBSERVATION_RESTORE_BUDGET", "missing_line_ranges": [needed]}
    lines, byte_boundaries = {}, {}
    witnesses = row.get("interval_rows") or (row,)
    deadline = monotonic() + 2
    for witness in witnesses:
        if monotonic() >= deadline:
            return None, {"code": "OBSERVATION_RESTORE_BUDGET", "missing_line_ranges": [needed]}
        retained, _ = read_observation_source(witness, needed, fragments, artifact_scope=artifact_scope,
                                              deadline=deadline)
        for number, line in retained.items():
            if number in lines and lines[number] != line:
                return None, {"code": "OBSERVATION_CONFLICTING_SOURCE", "line": number}
            lines[number] = line
        for index, offset in enumerate(witness.get("byte_offsets", ())):
            number = witness["range"][0] + index
            if not first <= number <= last + 1:
                continue
            if number in byte_boundaries and byte_boundaries[number] != offset:
                return None, {"code": "OBSERVATION_CONFLICTING_SOURCE", "line": number}
            byte_boundaries[number] = offset
    missing = missing_intervals(needed, [(number, number) for number in sorted(lines)])
    if len(missing) > 8:
        return None, {"code": "OBSERVATION_RESTORE_BUDGET", "missing_line_ranges": missing}
    reason = "OBSERVATION_RANGE_UNAVAILABLE"
    if missing and recover is not None:
        room = INLINE_SOURCE_BYTES - sum(len(line.encode("utf-8")) for line in lines.values())
        recovered, reason = recover(row, missing, room, lines, byte_boundaries)
        lines.update(recovered)
    if uncovered := missing_intervals(needed, [(number, number) for number in sorted(lines)]):
        return None, {"code": reason, "missing_line_ranges": uncovered}
    source = "".join(lines[number] for number in range(first, last + 1))
    size = len(source.encode("utf-8"))
    if size > INLINE_SOURCE_BYTES:
        return None, {"code": "OBSERVATION_RESTORE_BUDGET", "missing_line_ranges": [needed]}
    seekable = all(number in byte_boundaries and number + 1 in byte_boundaries
                   and byte_boundaries[number + 1] - byte_boundaries[number] == len(lines[number].encode("utf-8"))
                   for number in range(first, last + 1))
    boundaries = ({"byte_range": [byte_boundaries[first], byte_boundaries[last + 1]], "bytes_read": size}
                  if seekable else {})
    provenance = ({"source_intervals": [witness["range"] for witness in witnesses]}
                  if len(witnesses) > 1 else {})
    return {"ok": True, "path": row["path"], "symbol": row.get("symbol"), "source_view": row["source_view"],
            "source_revision": row.get("source_revision"), "total_lines": row.get("total_lines"),
            "sha256": row["revision"], "content": source, "start_line": first, "end_line": last,
            "source_evidence": {"path": row["path"], "sha256": row["revision"],
                                "start_line": first, "end_line": last}, **boundaries, **provenance}, None


def source_gap_recovery(dispatcher, parent_request, parent_result, artifact_scope, *, deadline, current):
    """Recover proven holes via normal ToolRunner admission and correlated receipts."""
    from mana_agent.coding.programmatic import operation_fingerprint
    from mana_agent.coding.read_share import merge_intervals
    from mana_agent.coding.scheduler import dispatch_cancellation
    from mana_agent.human_inbox.models import canonical_digest
    from mana_agent.repository_evidence.observations import exact_source_rows, source_byte_boundaries
    from mana_agent.repository_evidence.tool_queue import ToolQueueStore
    from mana_agent.multi_agent.agents.tool_runner_agent import _protected_text, _public_value
    from mana_agent.tool_runtime.providers import builtin_tools

    runner = dispatcher.runner
    authority = runner.authority
    activity = authority.activity

    def recover(row, intervals, room, retained, boundaries):
        lines = {}
        cancel = dispatch_cancellation()
        if not dispatcher.is_tool_allowed("read_file") or not current():
            return lines, "OBSERVATION_RESTORE_NOT_AUTHORIZED"
        registration = authority.registrations.get("read_file")
        if (registration is None or registration is not builtin_tools().resolve("read_file")
                or not registration.repository
                or registration.effect != "read_only"):
            return lines, "OBSERVATION_RESTORE_NOT_AUTHORIZED"
        path, digest = row["path"], row["revision"]
        operation_id = parent_result["operation_id"]
        protected = _protected_text(authority)
        store = ToolQueueStore(authority.taskboard.store.db)
        for first, last in merge_intervals([(number, number) for number in retained]):
            content = "".join(retained[number] for number in range(first, last + 1))
            left, right = boundaries.get(first), boundaries.get(last + 1)
            size = len(content.encode("utf-8"))
            offsets = ({"byte_range": [left, right], "bytes_read": size}
                       if left is not None and right is not None and right - left == size else {})
            fragment = _public_value({
                "content": content, "source_revision": row["source_revision"], "total_lines": row["total_lines"],
                "source_evidence": {"path": path, "sha256": digest, "start_line": first, "end_line": last},
                **offsets,
            }, protected)
            dispatcher._remember_shared_source(fragment, tool_name="read_file", publish=False,
                                               observation={"operation_id": operation_id},
                                               producer_request=parent_request)

        for first, last in intervals:
            remaining = deadline - monotonic()
            if authority.cancel() or cancel is not None and cancel.is_set():
                return lines, "OBSERVATION_RESTORE_CANCELLED"
            left, right = boundaries.get(first), boundaries.get(last + 1)
            if remaining <= 0 or room <= 0 or left is not None and right is not None and right - left > room:
                return lines, "OBSERVATION_RESTORE_BUDGET"
            if not current():
                return lines, "OBSERVATION_RESTORE_NOT_AUTHORIZED"
            arguments = {"path": path, "start_line": first, "end_line": last}
            call_id = "restore:" + canonical_digest([parent_request["task_id"], operation_id, digest, arguments])
            bound = runner.request("read_file", arguments, call_id=call_id, decision_id=call_id,
                                   timeout_seconds=remaining, invocation_mode="direct")
            try:
                runner._validate_request(bound)
            except (OSError, ValueError):
                return lines, "OBSERVATION_RESTORE_NOT_AUTHORIZED"

            prior = store.recovery_operation(
                activity.task_id, call_id, first_generation=1, current_generation=activity.attempt_generation + 1,
            )
            if prior:
                origin = prior["request"]
                sharing = prior.get("observation") or {}
                attempt = activity.supervisor.store.get_attempt(origin["attempt_id"])
                if (prior.get("operation_fingerprint") != operation_fingerprint("read_file", arguments)
                        or origin["workspace_root"] != bound.workspace_root
                        or origin["tool_identity"] != bound.tool_identity
                        or origin["registration_revision"] != bound.registration_revision
                        or origin["requested_by_agent_id"] != authority.actor_id
                        or origin["root_task_id"] != activity.root_task_id
                        or attempt is None or attempt.task_id != activity.task_id
                        or attempt.generation != origin["attempt_generation"]):
                    return lines, "OBSERVATION_RESTORE_NOT_AUTHORIZED"
                if prior["status"] in {"ready", "claimed", "expired"} and not prior.get("started_at") and (
                    origin["attempt_generation"] < activity.attempt_generation
                ):
                    if prior["status"] != "expired":
                        with activity.publication():
                            store.expire_unstarted_operation(prior, current_generation=activity.attempt_generation,
                                                             broadcast_hub=activity.broadcast_hub)
                    prior = None
            if prior:
                if prior["status"] != "success" or not versions_are_current(
                    dispatcher.repo_root, registration, sharing, repository_root=authority.workspace.repository_path,
                ):
                    return lines, "OBSERVATION_RESTORE_RECEIPT_UNAVAILABLE"
                restored = read_observation_result(prior["result"], artifact_scope)
                if restored is None:
                    for witness in sharing.get("selector", {}).get("rows", ()):
                        if (witness.get("path") == path and witness.get("revision") == digest
                                and witness.get("range") == [first, last] and witness.get("line_offsets")):
                            restored, _ = _compacted_source(witness, (first, last), prior["result"], artifact_scope)
                            break
            else:
                from mana_agent.services.activity_context import emit_activity

                emit_activity("coding.observation_gap_recovery", title="Restoring retained source interval",
                              operation_id=call_id, status="running",
                              metadata={"parent_operation_id": operation_id, "line_range": [first, last]})
                restored = dispatcher.dispatch("read_file", arguments, call_id=call_id, _timeout=remaining)
            if not current():
                return lines, "OBSERVATION_RESTORE_NOT_AUTHORIZED"
            public = _public_value(restored or {}, protected)
            source = next(iter(exact_source_rows("read_file", public)), None)
            if (source is None or source["sha256"] != digest
                    or tuple(source["source_revision"]) != tuple(row["source_revision"])
                    or (source["start_line"], source["end_line"]) != (first, last)):
                return lines, "OBSERVATION_RESTORE_RECEIPT_UNAVAILABLE"
            content = source["content"]
            room -= len(content.encode("utf-8"))
            if room < 0:
                return lines, "OBSERVATION_RESTORE_BUDGET"
            offsets = source_byte_boundaries(source)
            if any(number in boundaries and boundaries[number] != offset for number, offset in offsets.items()):
                return lines, "OBSERVATION_CONFLICTING_SOURCE"
            if not offsets:
                # Redacted or normalized gap content has no seek proof.
                for number in range(first, last + 2):
                    boundaries.pop(number, None)
            boundaries.update(offsets)
            lines.update(zip(range(first, last + 1), content.splitlines(keepends=True)))
        return lines, "OBSERVATION_RANGE_UNAVAILABLE"

    return recover


class NativeObservationInbox:
    """Scoped consumer of already executed operations. It never selects a tool."""

    def __init__(self, dispatcher, activity, *, cursor: int = 0, waited=()) -> None:
        self.dispatcher = dispatcher
        from mana_agent.multi_agent.agents.tool_runner_agent import _protected_text

        self.runner = dispatcher.runner
        self.protected = _protected_text(self.runner.authority)
        self.activity = activity
        self.hub = activity.broadcast_hub
        root = activity.root_task_id
        actor = self.runner.authority.actor_id
        identity = f"{actor}:{activity.task_id}:{activity.attempt_generation}:observations"
        grants = frozenset({observation_grant(root), "broadcast.mission.read"})
        self.subscription = Subscription(
            identity, identity, "coding", frozenset({"tool.result"}),
            frozenset({"tool.settled", "tool.waiting_approval", "tool.not_dispatched"}),
            BroadcastScope(self.hub.workspace_id, root), grants=grants,
        )
        self.cursor = cursor
        self.last_unavailable = None
        self.waited = {sequence for sequence in waited if type(sequence) is int and sequence > cursor}
        with activity.publication():
            self.hub.register_identity(identity, role="coding", assignment_id=activity.task_id, grants=grants)
            self.hub.subscribe(self.subscription)

    def close(self) -> None:
        self.hub.unsubscribe(self.subscription.subscriber_id)
        self.hub.unregister_identity(self.subscription.agent_id)

    def take(self, event_id: str, requirement=None, *, producer="", replay=None) -> dict | None:
        event = self.hub.subscribed_event(self.subscription.subscriber_id, event_id)
        if event is None or not self.runner.observation_authority_is_current():
            return None
        if producer and event["task_id"] != producer:
            return None
        # Admission revalidates even when this receipt was previously delivered.
        if not producer and (event["sequence"] <= self.cursor or event["sequence"] in self.waited):
            return None
        observation = self._read(event, requirement=requirement, replay=replay)
        if actionable_observation(observation, requirement):
            self.waited.add(event["sequence"])
            return observation
        return None

    def replay_is_current(self, event_id: str, content: str) -> bool:
        if not self.runner.observation_authority_is_current():
            return False
        event = self.hub.subscribed_event(self.subscription.subscriber_id, event_id)
        if event is None:
            return False
        try:
            # Explicit wait results are tool payloads. Automatic attachments
            # use one header line followed by the same observation object.
            previous = json.loads(content if content.startswith("{") else content.split("\n", 1)[1])
        except (IndexError, TypeError, ValueError):
            return False
        if not isinstance(previous, dict):
            return False
        previous = previous.get("observation", previous)
        from mana_agent.coding.observation_requirements import ObservationRequirement

        try:
            selectors = previous.get("observation_requirement") if isinstance(previous, dict) else None
            requirement = ObservationRequirement.model_validate(selectors) if selectors else None
        except ValueError:
            return False
        current = self._read(event, requirement=requirement, allow_restore=False,
                             replay=previous if isinstance(previous, dict) and previous.get("restored_source") else None)
        if not isinstance(previous, dict) or current is None:
            return False
        return all(previous[key] == current.get(key) for key in (
            "event_id", "tool", "producer_task_id", "status", "operation_id",
            "result", "registered_projection", "receipt_facts", "evidence_projection",
            "source_versions", "complete_result_retained",
        ) if key in previous)

    def drain(self, *, limit: int = 4):
        if not self.runner.observation_authority_is_current():
            return
        delivered = 0
        for page in self.hub.inbox_pages(
            self.subscription.agent_id, root_task_id=self.activity.root_task_id,
            after=self.cursor, topic="tool.result",
        ):
            for event in page["events"]:
                self.cursor = event["sequence"]
                if self.cursor in self.waited:
                    self.waited.discard(self.cursor)
                    continue
                observation = self._read(event)
                if observation is not None:
                    yield observation
                    delivered += 1
                    if delivered >= limit:
                        return
            self.cursor = page["cursor"]
            self.waited = {sequence for sequence in self.waited if sequence > self.cursor}

    async def wait_for_source(self, *, cancelled: asyncio.Event, tool: str = "", path: str = "",
                              observation: dict | None = None) -> dict:
        from mana_agent.coding.observation_requirements import ObservationRequirement
        from mana_agent.execution_supervisor.models import ExecutionState
        from mana_agent.tools.repository import normalize_discovery_path, selected_file_versions

        producer_id = ""
        requirement = None
        unavailable = {"ok": False, "error_code": "OBSERVATION_SCOPE_UNAVAILABLE", "executed": 0}
        if observation is not None:
            if tool or path:
                return unavailable
            try:
                requirement = ObservationRequirement.model_validate(observation)
            except ValueError:
                return unavailable
            siblings = self.runner.authority.taskboard.list_tasks(parent_task_id=self.activity.parent_task_id)
            producer_id = next((sibling.task_id for sibling in siblings
                                if sibling.decomposition_local_id == f"adaptive-coding-{requirement.producer}"), "")
            if not producer_id or producer_id == self.activity.task_id:
                return unavailable
        else:
            try:
                path = normalize_discovery_path(path)
            except ValueError:
                return unavailable
            if (tool not in SOURCE_OBSERVATION_TOOLS or not self.dispatcher.is_tool_allowed(tool)
                    or not self._status_allowed(tool) or not selected_file_versions(self.dispatcher.repo_root, [path])):
                return unavailable
        from mana_agent.coding.scheduler import settled_thread

        loop = asyncio.get_running_loop()
        missing = None
        deadline = loop.time() + 30
        signal = asyncio.Event()
        wake_pending = Event()
        wake_subscription = replace(self.subscription, subscriber_id=self.subscription.subscriber_id + ":wake",
                                    cursor=self.cursor, topics=frozenset({"task", "tool.result"}),
                                    event_types=self.subscription.event_types | {"task.updated"})

        def wake_loop():
            wake_pending.clear()
            signal.set()

        def committed(event):
            if event.task_id != self.activity.task_id and not wake_pending.is_set() and not loop.is_closed():
                wake_pending.set()
                loop.call_soon_threadsafe(wake_loop)

        self.hub.subscribe(wake_subscription, committed)
        cancel_wait = asyncio.create_task(cancelled.wait())
        cursor = 0 if requirement else self.cursor
        try:
            while self.runner.observation_authority_is_current():
                if cancelled.is_set():
                    raise asyncio.CancelledError()
                signal.clear()
                while not cancelled.is_set() and loop.time() < deadline:
                    page = self.hub.inbox_page(
                        self.subscription.agent_id, root_task_id=self.activity.root_task_id,
                        after=cursor, limit=64, topic="tool.result",
                    )
                    for event in page["events"]:
                        if requirement:
                            if event["task_id"] != producer_id:
                                continue
                        elif (event["sequence"] in self.waited or event["event_type"] != "tool.settled"
                              or event["task_id"] == self.activity.task_id or event["status"] != "success"):
                            continue
                        observation = await settled_thread(
                            self._read, event, tool=tool, path=path, requirement=requirement,
                        )
                        missing = self.last_unavailable or missing
                        if actionable_observation(observation, requirement):
                            self.waited.add(event["sequence"])
                            return {"ok": True, "executed": 0, "observation": observation}
                    if page["cursor"] == cursor:
                        break
                    cursor = page["cursor"]
                if cancelled.is_set():
                    raise asyncio.CancelledError()
                siblings = self.runner.authority.taskboard.list_tasks(parent_task_id=self.activity.parent_task_id)
                pending = any(
                    sibling.task_id != self.activity.task_id
                    and (not producer_id or sibling.task_id == producer_id)
                    and sibling.root_task_id == self.activity.root_task_id and sibling.coding_assignment
                    and self.activity.task_id not in sibling.depends_on
                    and (record := self.activity.supervisor.store.get_task_or_none(sibling.task_id)) is not None
                    and record.state in {ExecutionState.QUEUED, ExecutionState.RETRY_SCHEDULED, ExecutionState.LEASED,
                                         ExecutionState.RUNNING, ExecutionState.CHECKPOINTING}
                    and not record.cancellation_status for sibling in siblings
                )
                remaining = deadline - loop.time()
                if remaining <= 0:
                    return {"ok": False, "error_code": "OBSERVATION_WAIT_EXPIRED", "executed": 0, "unavailable": missing}
                if not pending:
                    # A producer can settle its result and then retire between
                    # the inbox read and the activity check.
                    tail = self.hub.inbox_page(self.subscription.agent_id, root_task_id=self.activity.root_task_id,
                                               after=cursor, limit=1, topic="tool.result")
                    if tail["cursor"] > cursor:
                        continue
                    return {"ok": False, "error_code": "NO_ACTIVE_OBSERVATION_PRODUCER", "executed": 0, "unavailable": missing}
                wake = asyncio.create_task(signal.wait())
                try:
                    await asyncio.wait({wake, cancel_wait}, timeout=min(remaining, 5.0), return_when=asyncio.FIRST_COMPLETED)
                finally:
                    wake.cancel()
                    await asyncio.gather(wake, return_exceptions=True)
            return {"ok": False, "error_code": "OBSERVATION_AUTHORITY_CHANGED", "executed": 0}
        finally:
            self.hub.unsubscribe(wake_subscription.subscriber_id)
            cancel_wait.cancel()
            await asyncio.gather(cancel_wait, return_exceptions=True)

    def recover_wait(self, *, tool="", path="", observation=None):
        from mana_agent.coding.observation_requirements import ObservationRequirement
        from mana_agent.tools.repository import normalize_discovery_path

        requirement = None
        producer = ""
        if observation is not None:
            if tool or path:
                return None
            requirement = ObservationRequirement.model_validate(observation)
            siblings = self.runner.authority.taskboard.list_tasks(parent_task_id=self.activity.parent_task_id)
            producer = next((sibling.task_id for sibling in siblings
                             if sibling.decomposition_local_id == f"adaptive-coding-{requirement.producer}"), "")
            if not producer:
                return None
        else:
            path = normalize_discovery_path(path)
            if tool not in SOURCE_OBSERVATION_TOOLS or not self._status_allowed(tool):
                return None
        for page in self.hub.inbox_pages(
            self.subscription.agent_id, root_task_id=self.activity.root_task_id,
            after=0 if requirement else self.cursor, topic="tool.result",
        ):
            for event in page["events"]:
                if producer and event["task_id"] != producer or event["sequence"] in self.waited:
                    continue
                result = self._read(event, tool=tool, path=path, requirement=requirement)
                if actionable_observation(result, requirement):
                    self.waited.add(event["sequence"])
                    return {"ok": True, "executed": 0, "observation": result}
        return None

    def read_page(self, event_id: str, *, offset: int, limit: int) -> dict:
        event = self.hub.subscribed_event(self.subscription.subscriber_id, event_id)
        if event is not None and event["event_type"] == "tool.settled" and self.runner.observation_authority_is_current():
            result = self._read(event, page=(offset, limit))
            if result is not None and "result_page" in result:
                return {"ok": True, "reused": True, **result}
        return {"ok": False, "error_code": "OBSERVATION_PAGE_UNAVAILABLE",
                "error": "This assignment has no current authorized result page for that observation."}

    def _read(self, event: dict, *, tool: str = "", path: str = "", page: tuple[int, int] | None = None,
              requirement=None, allow_restore=True, replay=None) -> dict | None:
        from mana_agent.multi_agent.agents.tool_runner_agent import _public_value
        from mana_agent.repository_evidence.observations import exact_source_rows
        from mana_agent.repository_evidence.tool_queue import ToolQueueStore

        self.last_unavailable = None
        if event["task_id"] == self.activity.task_id:
            return None
        if event["event_type"] == "tool.not_dispatched":
            if requirement and not undispatched_matches(event, requirement):
                return None
            name = event["payload"].get("tool")
            if not name or not self.dispatcher.is_tool_allowed(name):
                return None
            if not self._status_allowed(name):
                return None
            producer = self.activity.supervisor.store.get_task_or_none(event["task_id"])
            producer_task = self.runner.authority.taskboard.store.repository.get_task_or_none(event["task_id"])
            if (producer is None or producer.attempt_id != event["attempt_id"]
                    or producer.attempt_generation != event["attempt_generation"]
                    or producer.cancellation_status and not (requirement and requirement.kind == "status")
                    or producer_task is None or producer_task.root_task_id != self.activity.root_task_id
                    or event["owner"] not in {producer_task.owner_agent_id, *producer_task.assigned_agent_ids,
                                              *producer_task.assigned_subagent_ids}
                    or self.hub.subscribed_event(self.subscription.subscriber_id, event["event_id"]) is None):
                return None
            return {"event_id": event["event_id"], "producer_task_id": event["task_id"], "tool": name,
                    "status": event["status"], "reason": event["payload"]["reason"], "executed": 0}
        job_key = event.get("job_id") or ""
        store = ToolQueueStore(self.hub.db)
        durable = store.retained_observation(job_key, root_task_id=self.activity.root_task_id)
        if durable is None:
            return None
        request, result, sharing = durable
        name = request["tool_name"]
        if tool and (name != tool or path not in (
            sharing.get("selector", {}).get("paths") or sharing.get("source_versions", {})
        )):
            return None
        if (not receipt_matches_event(event, request, result)
                or request["root_task_id"] != self.activity.root_task_id
                or not (self.dispatcher.is_tool_allowed(name) or "facts" in sharing)
                or request["workspace_root"] != str(self.dispatcher.repo_root)
                or not self.runner.producer_observation_is_current(
                    request, status_only=bool(requirement and requirement.kind == "status"),
                )):
            return None
        legacy_batch = _legacy_batch_read(name, requirement, result, sharing)
        if requirement and not legacy_batch and not requirement.matches(event, request, result, sharing):
            return None
        if "arguments" not in sharing or requirement and requirement.kind == "status":
            return self._status(event, request, result)
        registration = self.runner.authority.registrations.get(name)
        if "facts" in sharing:
            if page is not None:
                return None
            try:
                registration = self.runner.validate_receipt_recipient(request, sharing)
            except (OSError, ValueError):
                return None
            if self.hub.subscribed_event(self.subscription.subscriber_id, event["event_id"]) is None:
                return None
            base = {"event_id": event["event_id"], "tool": name, "producer_task_id": event["task_id"],
                    "operation_id": result["operation_id"], "status": result["status"]}
            if sharing.get("source_versions") and not versions_are_current(
                self.dispatcher.repo_root, registration, sharing, repository_root=self.runner.authority.workspace.repository_path,
            ):
                return None
            if requirement and (
                requirement.kind == "git" and not sharing.get("source_versions")
                or requirement.kind == "command" and not sharing["facts"].get("command_inputs")
            ):
                return None
            if sharing.get("projection") and set(sharing["facts"]) <= set(registration.broadcast_fields):
                return {**base, "registered_projection": _public_value(sharing["facts"], self.protected),
                        "result_available": True, "historical": False}
            if not sharing.get("projection"):
                facts = current_receipt_facts(
                    self.dispatcher.repo_root, self.activity.supervisor, request, result, sharing["facts"],
                )
                if facts is not None and (not requirement or set(requirement.required_fields) <= facts.keys()):
                    historical = (registration.observation_policy == "command"
                                  and not (sharing["facts"].get("command_inputs") or facts.get("changes")))
                    return {**base, "receipt_facts": _public_value(facts, self.protected),
                            "result_available": True, "historical": historical}
            return None
        if registration is None or not versions_are_current(
            self.dispatcher.repo_root, registration, sharing, repository_root=self.runner.authority.workspace.repository_path,
        ):
            return None
        try:
            self.runner.validate_observation_recipient(request, sharing["arguments"])
            self.runner.validate_source_projection_scope(request, sharing)
        except (OSError, ValueError):
            return None
        if legacy_batch:
            sharing = _prove_legacy_batch_rows(requirement, sharing, result, {
                "session_id": self.activity.conversation_id, "repository_id": self.activity.repository_id,
                "workspace_id": self.runner.workspace_id,
            })
            if not requirement.matches(event, request, result, sharing):
                return None
        if result["status"] != "success":
            return self._status(event, request, result, validated=True)
        fragments, spans, complete = result_artifact_ranges(result)
        retained = spans[-1][1] if spans else 0
        total_bytes = sum(fragment[3] for fragment in fragments)
        missing = [[start, end] for start, end in zip([0, *(span[1] for span in spans)], [span[0] for span in spans])
                   if start < end]
        if not complete:
            missing.append([retained, None])
        base = {"event_id": event["event_id"], "tool": name, "producer_task_id": event["task_id"],
                "operation_id": result["operation_id"],
                "source_versions": sharing.get("evidence_versions") or sharing.get("source_versions", {})}
        if parent := request.get("parent_operation_id"):
            base["parent_operation_id"] = parent
        if projection := sharing.get("evidence_projection"):
            base["evidence_projection"] = _public_value(projection, self.protected)
        if page is None and requirement and requirement.uses_source_rows:
            if exact := self._required_source(event, request, result, sharing, registration, requirement,
                                              allow_restore=allow_restore, replay=replay):
                return {**base, **_public_value(exact, self.protected),
                        "observation_requirement": requirement.model_dump(mode="json")}
            return None
        if not spans:
            return self._status(event, request, result, validated=True, reason="missing_result_reference")
        if page is None and (not complete or total_bytes > INLINE_SOURCE_BYTES):
            return {**base, "status": result["status"], "result_available": False, "page_available": True,
                    "complete_result_retained": complete, "retained_characters": sum(end - start for start, end in spans),
                    "available_character_ranges": spans, "missing_character_ranges": missing,
                    "availability_reason": ("retained_result_outside_inline_limit" if complete
                                            else "incomplete_retained_result"),
                    "retrieval": {"tool": "context_read_artifact", "observation_event_id": event["event_id"],
                                  "offset": spans[0][0]}}
        offset, limit = page if page is not None else (0, retained)
        span = next((span for span in spans if span[0] <= offset < span[1]), None)
        if span is None or limit <= 0:
            return None
        end = min(span[1], offset + limit)
        raw = read_result_fragments(
            fragments, session_id=self.activity.conversation_id, repository_id=self.activity.repository_id,
            workspace_id=self.runner.workspace_id, offset=offset, end=end,
        )
        if raw is None:
            return None
        if (not self.runner.observation_authority_is_current()
                or self.hub.subscribed_event(self.subscription.subscriber_id, event["event_id"]) is None):
            return None
        if (not self.runner.producer_observation_is_current(request)
                or not versions_are_current(
                self.dispatcher.repo_root, registration, sharing, repository_root=self.runner.authority.workspace.repository_path,
            )):
            return None
        try:
            self.runner.validate_observation_recipient(request, sharing["arguments"])
            self.runner.validate_source_projection_scope(request, sharing)
        except (OSError, ValueError):
            return None
        if page is not None:
            return {**base, "result_page": _public_value(raw, self.protected), "offset": offset,
                    "next_offset": end if end < span[1] else next((start for start, _ in spans if start >= end), None),
                    "total_characters": retained if complete else None, "available_character_ranges": spans,
                    "missing_character_ranges": missing,
                    "complete_result_retained": complete, "result_format": "partial_json"}
        try:
            result_body = json.loads(raw)
        except ValueError:
            return None
        if not isinstance(result_body, dict):
            return None
        result_body = _public_value(result_body, self.protected)
        for row in exact_source_rows(name, result_body):
            self.dispatcher._remember_shared_source(
                row, tool_name=name, publish=False,
                observation={"artifact_ref": fragments[0][2] if len(fragments) == 1 else "",
                             "operation_id": result["operation_id"]}, producer_request=request,
            )
        if requirement and not set(requirement.required_fields) <= result_body.keys():
            return None
        if requirement and name in BATCH_READ_TOOLS:
            base["status"] = result["status"]
        return {**base, "result": result_body,
                **({"observation_requirement": requirement.model_dump(mode="json")} if requirement else {})}

    def _required_source(self, event, request, result, sharing, registration, requirement, *, allow_restore, replay):
        rows = requirement.matching_rows(result, sharing["selector"], arguments=sharing.get("arguments"))
        artifact_scope = {"session_id": self.activity.conversation_id, "repository_id": self.activity.repository_id,
                          "workspace_id": self.runner.workspace_id}
        deadline = monotonic() + 5

        def current():
            return self._source_delivery_current(event, request, sharing, registration)

        recover = source_gap_recovery(self.dispatcher, request, result, artifact_scope,
                                      deadline=deadline, current=current) if allow_restore else None

        for row in rows:
            if monotonic() >= deadline:
                break
            previous = replay.get("result") if replay else None
            body, reason = _source_representation(requirement, row, result, artifact_scope,
                                                   recover=recover, previous=previous)
            if reason is not None:
                self.last_unavailable = {**reason, "path": row["path"], "source_view": row["source_view"],
                                         "sha256": row["revision"]}
                continue
            if "content" not in body or not isinstance(body.get("source_evidence"), dict):
                if current():
                    return {"result": body, "status": result["status"]}
                return None
            from mana_agent.multi_agent.agents.tool_runner_agent import _public_value

            needed = (body.get("start_line"), body.get("end_line"))
            body = _public_value(body, self.protected)
            if (not set(requirement.required_fields) <= body.keys()
                    or requirement.line_range and (
                        needed != requirement.line_range or not isinstance(body.get("content"), str)
                        or len(body["content"].splitlines()) != needed[1] - needed[0] + 1
                    )):
                self.last_unavailable = {"code": "OBSERVATION_FIELDS_UNAVAILABLE", "path": row["path"],
                                         "required_fields": list(requirement.required_fields)}
                continue
            if not current():
                return None
            if body.get("source_revision") is None:
                from mana_agent.repository_evidence.observations import source_revision

                try:
                    body["source_revision"] = list(source_revision(self.dispatcher.repo_root, body["path"]))
                except (OSError, ValueError):
                    return None
            self.dispatcher._remember_shared_source(
                body, tool_name="read_file", publish=False, observation={"operation_id": result["operation_id"]},
                producer_request=request,
            )
            if replay is None:
                from mana_agent.services.activity_context import emit_activity

                emit_activity("coding.observation_restored", title="Sibling source restored",
                              operation_id=result["operation_id"], status="success",
                              metadata={"observation_event_id": event["event_id"], "line_range": list(needed),
                                        "producer_task_id": event["task_id"]})
            return {"result": body, "restored_source": True, "status": result["status"]}
        return None

    def _source_delivery_current(self, event, request, sharing, registration):
        try:
            self.runner.validate_observation_recipient(request, sharing["arguments"])
            self.runner.validate_source_projection_scope(request, sharing)
        except (OSError, ValueError):
            return False
        return (self.hub.subscribed_event(self.subscription.subscriber_id, event["event_id"]) is not None
                and self.runner.producer_observation_is_current(request)
                and versions_are_current(self.dispatcher.repo_root, registration, sharing,
                                         repository_root=self.runner.authority.workspace.repository_path))

    def _status(self, event, request, result, *, validated=False, reason="historical_status_only"):
        """Expose a historical status only. A mission grant never exposes another actor's raw output."""
        authority = self.runner.authority
        name = request["tool_name"]
        registration = authority.registrations.get(name)
        if (registration is None or registration.identity != request["tool_identity"]
                or registration.revision != request["registration_revision"]
                or request["invocation_mode"] not in registration.modes):
            return None
        if not validated and not self._status_allowed(name):
            return None
        if self.hub.subscribed_event(self.subscription.subscriber_id, event["event_id"]) is None:
            return None
        return {
            "event_id": event["event_id"], "tool": name, "producer_task_id": event["task_id"],
            "operation_id": result["operation_id"], "status": result["status"],
            "result_available": False, "historical": True, "availability_reason": reason,
        }

    def _status_allowed(self, name):
        authority = self.runner.authority
        task = authority.taskboard.get_task(authority.task_id)
        actor = authority.registry.agents.get(authority.actor_id)
        if (actor is None or name in task.forbidden_tools or task.allowed_tools and name not in task.allowed_tools
                or actor.allowed_tools and name not in actor.allowed_tools):
            return False
        if authority.authorize is not None:
            try:
                authority.authorize(name)
            except (PermissionError, ValueError, RuntimeError):
                return False
        return True
