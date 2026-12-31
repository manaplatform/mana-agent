"""Demand-driven candidate retrieval for the admitted repository tool."""

from __future__ import annotations

from collections import defaultdict, deque
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from mana_agent.human_inbox.models import canonical_digest
from mana_agent.repository_evidence.observations import source_stamps
from mana_agent.tools.repository import _glob_root, _matches_file_glob, _selected_discovery_scope, normalize_discovery_path
from mana_agent.tools.repository_search import (
    _command, _excluded, _executable, _relative, _targets, directory_filters, file_filters, search_repository,
)
from mana_agent.tools.retrieval_ranking import DEFAULT_POLICY, fuse, rank_bm25, tokens
from mana_agent.tools.structural_analysis import (
    MAX_SOURCE_BYTES, StructuralAnalysis, checkout_marker, checkout_source_bytes,
)
from mana_agent.utils.redaction import redact_secrets

RETRIEVE = "retrieve_repository_evidence"
MAX_FILES = 128
MAX_INPUT_BYTES = 8 * 1024 * 1024
MAX_RESULT_BYTES = 16 * 1024
_MAX_ENTRIES = 8192
_MAX_PATH_BYTES = 1024
_MAX_SECONDS = 5
_GENERATED_DIRS = {"generated", ".generated", "vendor", "bower_components", "coverage", "target", ".cache"}
_GENERATED_NAME = re.compile(r"(?:[._-](?:generated|min|bundle)\.[^.]+$|\.pb\.go$|\.lock$)", re.I)
_GENERATED_HEADER = re.compile(br"(?im)^\s*(?://|#|/\*|\*|<!--)\s*(?:@generated\b|"
                               br"code generated .*do not edit|automatically generated\b|auto-generated\b)")


class RetrievalSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    query: str = Field(min_length=1, max_length=512)
    mode: Literal["text", "exact_path", "exact_symbol", "regex"] = "text"
    paths: list[str] = Field(default_factory=list, max_length=32)
    glob: str = Field(default="**/*", max_length=256)
    globs: list[str] | None = Field(default=None, max_length=32)
    exclude_dirs: list[str] | None = Field(default=None, max_length=32)
    repository_reason: str = Field(default="", max_length=256)
    channels: list[Literal["lexical", "bm25", "structure", "graph", "embedding"]] = Field(
        default_factory=list, max_length=5, description="Optional channels. Graph needs an explicit seed."
    )
    seed_path: str = Field(default="", max_length=512)
    seed_symbol: str = Field(default="", max_length=256)
    direction: Literal["forward", "reverse", "both"] = "both"
    depth: int | None = Field(default=None, ge=1, le=2)
    anchors: list[str] = Field(default_factory=list, max_length=16, description="Relevant paths within the selected scope.")
    case_sensitive: bool = True
    limit: int = Field(default=10, ge=1, le=32)

    @model_validator(mode="after")
    def validate_selection(self):
        if not self.query.strip() or any(char in self.query for char in "\0\r\n"):
            raise ValueError("Select a nonempty single-line query")
        sizes = [len(path.encode()) for path in (*self.paths, *self.anchors)]
        if any(size > _MAX_PATH_BYTES for size in sizes) or sum(sizes) > 4096:
            raise ValueError("Selected paths are too long")
        if len(set(self.channels)) != len(self.channels):
            raise ValueError("Select each channel once")
        if "graph" in self.channels and not (self.seed_path or self.seed_symbol):
            raise ValueError("Graph retrieval requires a path or symbol seed")
        if self.mode in {"regex", "exact_path"} and any(channel != "lexical" for channel in self.channels):
            raise ValueError("Select the lexical channel for regex or exact paths")
        if self.mode == "exact_symbol" and (not re.fullmatch(r"\w+(?:(?:\.|::)\w+)*", self.query)
                                           or any(c in {"bm25", "embedding"} for c in self.channels)):
            raise ValueError("Exact symbol retrieval requires an identifier and exact or structural channels")
        return self


def _eligible(path, exclusions, *, directory=False):
    parts = path.split("/")
    dirs = parts if directory else parts[:-1]
    return (not _excluded(path, exclusions, directory=directory)
            and not any(part.casefold() in _GENERATED_DIRS for part in dirs)
            and (directory or not _GENERATED_NAME.search(parts[-1])))


def _honor_ignores(root, paths, deadline, repository_root):
    git_checkout = (root / ".git").exists()
    if not git_checkout:
        # Outside Git, an ignore rule without a supported interpreter is a
        # coverage limitation. Never broaden discovery past it.
        allowed = [path for path in paths if not any(
            (root / parent / name).exists()
            for parent in Path(path).parents for name in (".gitignore", ".ignore", ".rgignore")
        )]
        return allowed, len(allowed) != len(paths)
    git = _executable("git")
    if not git or not checkout_marker(root, repository_root):
        return [], True
    try:
        ignored = _command([git, "-c", "core.fsmonitor=false", "check-ignore", "--no-index", "-z", "--stdin"],
                           root, deadline, input="".join("./" + path + "\0" for path in paths))
    except (OSError, TimeoutError, subprocess.TimeoutExpired):
        return [], True
    if ignored is None or ignored.returncode not in {0, 1} or getattr(ignored, "capture_truncated", False):
        return [], True
    excluded = {path.removeprefix("./") for path in ignored.stdout.split("\0")}
    allowed = [path for path in paths if path not in excluded and not any(
        (root / parent / name).exists() for parent in Path(path).parents for name in (".ignore", ".rgignore")
    )]
    return allowed, len(allowed) != len(paths) - sum(path in excluded for path in paths)


def _paths(root, scope, filters, exclusions, anchors, check, deadline, repository_root):
    prefixes = [_glob_root(pattern) for pattern in filters]
    if prefixes and all(prefixes):
        scope = tuple(prefixes) if scope is None else tuple(
            prefix if prefix.startswith(path + "/") else path
            for path in scope for prefix in prefixes
            if path == prefix or prefix.startswith(path + "/") or path.startswith(prefix + "/")
        )
    pending = deque(_targets(root, scope, exclusions))
    selected, seen, batch, reasons = [], set(), [], set()
    examined = 0

    def flush():
        allowed, unknown = _honor_ignores(root, batch, deadline, repository_root)
        if unknown:
            reasons.add("ignore_rules_unavailable")
        selected.extend(allowed)
        batch.clear()

    while pending and len(selected) <= MAX_FILES:
        check()
        name = pending.popleft()
        if name in seen or (name != "." and not _eligible(name, exclusions, directory=(root / name).is_dir())):
            continue
        seen.add(name)
        item = root / name
        if item.is_symlink() or item.resolve() != item:
            continue
        if item.is_file() and _relative(root, name, exclusions) and any(
            _matches_file_glob(name, pattern) for pattern in filters
        ):
            if len(name.encode("utf-8", errors="replace")) > _MAX_PATH_BYTES:
                reasons.add("path_limit")
                continue
            if any(char in name for char in "*?[:\\") or any(
                ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF for char in name
            ):
                reasons.add("unsupported_path")
                continue
            if item.name not in {".gitignore", ".ignore", ".rgignore"} and not any(
                parent != Path(".") and (root / parent / ".git").exists() for parent in Path(name).parents
            ):
                batch.append(name)
                if len(batch) >= MAX_FILES:
                    flush()
        elif item.is_dir():
            # Reject independently configured nested checkouts.
            if name != "." and (item / ".git").exists():
                continue
            children = []
            try:
                with os.scandir(item) as iterator:
                    for entry in iterator:
                        if examined % 32 == 0:
                            check()
                        examined += 1
                        if examined > _MAX_ENTRIES:
                            reasons.add("enumeration_limit")
                            children.clear()
                            break
                        if not entry.is_symlink():
                            child = Path(entry.path).relative_to(root).as_posix()
                            if _eligible(child, exclusions, directory=entry.is_dir(follow_symlinks=False)):
                                children.append(child)
            except OSError:
                reasons.add("unreadable_directory")
            pending.extendleft(reversed(sorted(children, key=lambda child: (
                not any(anchor == child or anchor.startswith(child + "/") for anchor in anchors), child))))
        if examined > _MAX_ENTRIES:
            break
    if batch:
        flush()
    if pending or len(selected) > MAX_FILES:
        reasons.add("file_limit")
    return selected[:MAX_FILES], reasons


def _source_row(doc, start, end, *, kind, text="", symbol="", **extra):
    stamp = {"path": doc.path, "source_kind": "file", "sha256": doc.digest}
    if start is not None:
        stamp.update(start_line=start, end_line=end)
    if symbol:
        stamp["symbol"] = symbol
    return {"kind": kind, "source_evidence": stamp, "preview": redact_secrets(text[:240]),
            "freshness": "snapshot", **extra}


def _structural(doc, row, kind, *, exact=False):
    symbol = row.get("qualified_name") or row.get("name") or row["source_evidence"].get("symbol") or ""
    return _source_row(doc, row["start_line"], row["end_line"], kind=kind, symbol=symbol,
                       text=row.get("signature", ""), exact=exact,
                       anchor_line=row.get("definition_line", row["line"]), column=row.get("column", 1),
                       resolution=row.get("resolution", "syntactic"), parser=doc.backend,
                       **({"declaration_kind": row["kind"]} if kind == "declaration" else {}))


def _identity(row):
    source = row["source_evidence"]
    relationship = row.get("relationship")
    if relationship:
        tail = ("relationship", relationship["type"], relationship["source"], relationship["name"],
                relationship["target"], relationship["target_symbol"])
    elif row["kind"] == "path":
        tail = ("path",)
    elif row["kind"] in {"declaration", "reference"}:
        tail = (row["kind"], source.get("symbol", ""))
    else:
        tail = ("occurrence",)
    return (source["path"], source["sha256"], row.get("anchor_line", source.get("start_line", 0)),
            row.get("column", 0), *tail)


def _hit(row, score, reason):
    return _identity(row), row, score, reason


def _join_occurrences(channels, query):
    """Let one source row carry mutually supporting text and structural evidence."""
    def site(row):
        source = row["source_evidence"]
        return source["path"], source["sha256"], row.get("anchor_line", source.get("start_line"))

    assertions = defaultdict(dict)
    for hits in channels.values():
        for key, row, _, _ in hits:
            if row["kind"] in {"declaration", "reference", "relationship"}:
                assertions[site(row)][key] = row

    def refined(row):
        choices = list(assertions[site(row)].values())
        if row["kind"] == "reference":
            name = row["source_evidence"].get("symbol")
            choices = [candidate for candidate in choices if candidate.get("relationship", {}).get("name") == name
                       and candidate.get("column") == row.get("column")]
        else:
            direct = [candidate for candidate in choices if candidate.get("relationship", {}).get("name") == query]
            choices = direct or choices
        if len(choices) == 1:
            return {**choices[0], **({"preview": row["preview"]} if row["kind"] == "occurrence" else {})}
        return row

    return {channel: [_hit(refined(row), score, reason) if row["kind"] in {"occurrence", "reference"}
                      else (key, row, score, reason) for key, row, score, reason in hits]
            for channel, hits in channels.items()}


def _contains(query, line, *, exact_symbol=False, case_sensitive=True):
    if not case_sensitive:
        query, line = query.casefold(), line.casefold()
    if exact_symbol:
        return bool(re.search(r"(?<!\w)" + re.escape(query) + r"(?!\w)", line))
    return query in line


def _line_candidate(doc, line, content, query, declarations, *, exact=False, join=True):
    declarations = [row for row in declarations.get((doc.path, line), ()) if join and query
                    and query in {row["name"], row["qualified_name"]}]
    if len(declarations) == 1:
        return _structural(doc, declarations[0], "declaration", exact=True)
    match = " ".join(redact_secrets(content[:500]).split())
    return _source_row(doc, line, line, kind="occurrence", text=content, exact=exact,
                       line_identity=canonical_digest(["match", doc.path, line, match]))


def _pick(root, channels, selection, policy, documents, lines, units, check, deadline, reasons):
    selected = {}
    metrics = {}
    query = selection.query
    match_options = dict(exact_symbol=selection.mode == "exact_symbol", case_sensitive=selection.case_sensitive)
    declarations = defaultdict(list)
    for path, doc in documents.items():
        for row in doc.symbols:
            declarations[(path, row.get("definition_line", row["line"]))].append(row)
    for channel in channels:
        started = time.monotonic()
        rows = []
        try:
            if channel == "lexical" and selection.mode == "exact_path":
                if doc := documents.get(query):
                    rows = [_hit(_source_row(doc, 1 if lines[query] else None, 1 if lines[query] else None,
                                             kind="path", exact=True), None, "exact_path")]
            elif channel == "lexical" and selection.mode == "regex":
                if documents:
                    found = search_repository(root, filters=("**/*",), exclusions=(),
                                              limit=policy.channel_limit, scope=tuple(documents), query=query,
                                              regex=True, case_sensitive=selection.case_sensitive, deadline=deadline)
                    if not found["ok"]:
                        reasons.add(found["search_status"])
                        metrics[channel] = {"status": found["search_status"], "candidates": 0}
                        continue
                    if found["truncated"]:
                        reasons.add("channel_limit")
                    for match in found["matches"]:
                        path, number = match["file"], match["line"]
                        if number <= len(lines[path]) and redact_secrets(lines[path][number - 1][:500]) == match["text"]:
                            rows.append(_hit(_line_candidate(documents[path], number, lines[path][number - 1],
                                                            query, declarations, join=False), None, "regex_match"))
                        else:
                            reasons.add("source_changed")
            elif channel == "lexical":
                for path, doc in documents.items():
                    for number, line in enumerate(lines[path], 1):
                        if number % 32 == 1:
                            check()
                        if _contains(query, line, **match_options):
                            row = _line_candidate(doc, number, line, query, declarations,
                                                  exact=selection.mode == "exact_symbol")
                            if len(rows) < policy.channel_limit:
                                rows.append(_hit(row, None, "literal_match"))
                            else:
                                reasons.add("channel_limit")
                                break
                    if "channel_limit" in reasons:
                        break
            elif channel == "bm25":
                terms = set(tokens(query, subtokens=policy.subtokens))
                for path, unit, score in rank_bm25(units, query, policy, check):
                    check()
                    doc = documents[path]
                    number = max(range(unit.start, unit.end + 1), key=lambda index: (
                        _contains(query, lines[path][index - 1], **match_options),
                        len(terms.intersection(tokens(lines[path][index - 1][:4096], subtokens=policy.subtokens))),
                        -index,
                    ))
                    row = _line_candidate(doc, number, lines[path][number - 1], query, declarations)
                    rows.append(_hit(row, score, "bm25_terms"))
            elif channel == "structure":
                rows = _symbol_candidates(documents, query, selection, policy, check)
            elif channel == "graph":
                from mana_agent.tools.retrieval_graph import dependency_neighbors

                edges, limited = dependency_neighbors(documents, selection.seed_path, selection.seed_symbol,
                                                      selection.direction, selection.depth or policy.depth, check)
                if limited:
                    reasons.add("graph_coverage_limit")
                for distance, edge in edges[:policy.channel_limit]:
                    doc = documents[edge["file"]]
                    resolution = edge["resolution"]
                    row = _source_row(doc, edge["start_line"], edge["end_line"], kind="relationship",
                        symbol=edge["source_evidence"].get("symbol", ""),
                        column=edge["column"], resolution=resolution, explicit_seed=distance == 0 and bool(edge["target"]),
                        relationship={"type": "reexport" if edge.get("reexport") else edge["kind"],
                                      "source": edge["caller"], "name": edge["callee"], "target": edge["target"],
                                      "target_symbol": edge["target_symbol"]},
                        **({"target_evidence": edge["target_evidence"]} if edge.get("target_evidence") else {}))
                    rows.append(_hit(row, 1 / (1 + distance), resolution))
                if len(edges) > policy.channel_limit:
                    reasons.add("channel_limit")
            else:
                reasons.add("embedding_unavailable")
                metrics[channel] = {"status": "unavailable", "candidates": 0}
                continue
        except RetrievalLimit:
            reasons.add("time_limit")
        selected[channel] = rows
        metrics[channel] = {"status": "partial" if "time_limit" in reasons else "completed", "candidates": len(rows),
                            "duration_ms": round((time.monotonic() - started) * 1000, 3)}
    return selected, metrics


def _symbol_candidates(documents, query, selection, policy, check):
    from heapq import nsmallest

    query_terms = set(tokens(query, subtokens=policy.subtokens))

    def observations():
        for doc in documents.values():
            declarations = {(row["name"], row.get("definition_line", row["line"]), row["definition_column"])
                            for row in doc.symbols if "definition_column" in row}
            for rows, kind in ((doc.symbols, "declaration"), (doc.references, "reference")):
                for index, row in enumerate(rows):
                    if index % 64 == 0:
                        check()
                    if kind == "reference" and (row["name"], row["line"], row["column"]) in declarations:
                        continue
                    names = (row["name"], row.get("qualified_name", row["name"]))
                    exact = query in names if selection.case_sensitive else query.casefold() in {
                        name.casefold() for name in names}
                    score = 4 if exact and kind == "declaration" else 2 if exact else 0
                    if not exact and selection.mode != "exact_symbol":
                        overlap = len(query_terms.intersection(tokens(names[-1], subtokens=policy.subtokens)))
                        if overlap or query.casefold() in names[-1].casefold():
                            score = min(1.9, 1 + overlap / max(1, len(query_terms)))
                    if score:
                        yield _hit(_structural(doc, row, kind, exact=exact and kind == "declaration"), score,
                                   "exact_name" if exact else "partial_name")

    return nsmallest(policy.channel_limit, observations(), key=lambda hit: (-hit[2], hit[0]))


class RetrievalLimit(Exception):
    """The tool's soft work budget ended before all selected inputs were searched."""


def retrieve(cache: StructuralAnalysis, selection: RetrievalSelection, *, authority_scope=(), policy=DEFAULT_POLICY,
             check_active=lambda: None, repository_id="", workspace_id="", defer_validation=False):
    root = cache.root
    started = time.monotonic()
    deadline = started + _MAX_SECONDS
    reasons = set()

    def check():
        check_active()
        if time.monotonic() >= deadline:
            raise RetrievalLimit()

    arguments = selection.model_dump(exclude_none=True)
    if selection.mode == "exact_path":
        path = normalize_discovery_path(selection.query)
        if selection.paths and not any(path == selected or path.startswith(selected + "/")
                                       for selected in map(normalize_discovery_path, selection.paths)):
            raise PermissionError("Requested path exceeds the selected scope")
        arguments["paths"] = [path]
        selection = selection.model_copy(update={"query": path})
    scope = _selected_discovery_scope(arguments, repository_search_allowed=not authority_scope or "." in authority_scope)
    if authority_scope and "." not in authority_scope and (
        not scope or any(not any(path == allowed or path.startswith(allowed + "/") for allowed in authority_scope)
                         for path in scope)
    ):
        raise PermissionError("Select explicit paths within the authorized assignment scope")
    if selection.seed_path:
        seed = normalize_discovery_path(selection.seed_path)
        if scope and not any(seed == base or seed.startswith(base + "/") for base in scope):
            raise PermissionError("Graph seed exceeds the selected scope")
        selection = selection.model_copy(update={"seed_path": seed})
    anchors = tuple(dict.fromkeys(normalize_discovery_path(path) for path in (*selection.anchors, *(
        (selection.seed_path,) if selection.seed_path else ()))))
    filters = file_filters(selection.glob, selection.globs)
    exclusions = directory_filters(selection.exclude_dirs)
    channels = selection.channels or (["lexical"] if selection.mode in {"exact_path", "regex"}
                                     else ["lexical", "structure"] if selection.mode == "exact_symbol"
                                     else ["lexical", "bm25", "structure"])
    marker = checkout_marker(root, cache.repository_root)
    documents, lines, units, observed_versions = {}, {}, [], {}
    files_examined = input_bytes = cache_hits = files_parsed = index_weight = 0
    parse_ms = 0.0
    paths = []
    try:
        if selection.mode != "exact_path" or (root / selection.query).is_file():
            paths, reasons = _paths(root, scope, filters, exclusions, anchors, check, deadline, cache.repository_root)
        for path in paths:
            check()
            remaining = MAX_INPUT_BYTES - input_bytes
            if remaining <= 0:
                reasons.add("input_limit")
                break
            try:
                files_examined += 1
                from mana_agent.repository_evidence.observations import cached_source_snapshot, source_snapshot

                limit = min(remaining, MAX_SOURCE_BYTES)
                snapshot = cached_source_snapshot(root, path)
                if snapshot is not None:
                    if len(snapshot.data) > limit:
                        raise ValueError("Source exceeds the remaining retrieval budget")
                    data = snapshot.data
                elif limit == MAX_SOURCE_BYTES:
                    data = source_snapshot(root, path).data
                else:
                    data = checkout_source_bytes(root, path, limit)
            except (OSError, ValueError):
                reasons.add("unreadable_binary_or_large")
                continue
            input_bytes += len(data)
            if _GENERATED_HEADER.search(data[:4096]):
                observed_versions[path] = sha256(data).hexdigest()
                continue
            before = time.monotonic()
            doc, status, lexical = cache.index(path, data, check, parse=any(c in {"graph", "structure"} for c in channels)
                or "bm25" in channels and policy.unit == "structural",
                policy=policy if "bm25" in channels else None, marker=marker)
            parse_ms += (time.monotonic() - before) * 1000
            cache_hits += status == "hit"
            files_parsed += status in {"parsed", "incremental"}
            index_weight += doc.retained_weight
            if index_weight > 32_000_000:
                reasons.add("index_memory_limit")
                break
            if doc.lexical_limited and "bm25" in channels:
                reasons.add("lexical_unit_limit")
            if doc.limitation and ({"structure", "graph"} & set(channels)):
                if doc.limitation != "unsupported_language" or not path.endswith((".md", ".toml", ".txt", ".json", ".yaml", ".yml")):
                    reasons.add(doc.limitation)
            documents[path] = doc
            observed_versions[path] = doc.digest
            lines[path] = data.decode("utf-8", errors="replace").splitlines()
            units.extend((path, unit) for unit in lexical)
    except RetrievalLimit:
        reasons.add("time_limit")

    selected, channel_metrics = _pick(root, channels, selection, policy, documents, lines, units, check, deadline, reasons)
    fused_start = time.monotonic()
    fused = fuse(_join_occurrences(selected, selection.query), policy, anchors)
    score_ms = (time.monotonic() - fused_start) * 1000
    if len(fused) > selection.limit:
        reasons.add("result_limit")
    candidates = []
    stamps = set()
    size = 0
    for row in fused[:selection.limit]:
        row.pop("explicit_seed", None)
        row["confidence"] = {"static_path": "static", "syntactic": "syntactic", "ambiguous": "ambiguous",
                             "unresolved": "unresolved"}.get(row.get("resolution"), "source")
        row_size = len(json.dumps(row, ensure_ascii=False).encode("utf-8"))
        candidate_stamps = {tuple(sorted(stamp.items())) for stamp in source_stamps(row)}
        if len(stamps | candidate_stamps) > 32:
            reasons.add("evidence_limit")
            break
        if size + row_size > MAX_RESULT_BYTES - 6144:
            reasons.add("output_limit")
            break
        candidates.append(row)
        stamps.update(candidate_stamps)
        size += row_size
    error = next((channel_metrics["lexical"]["status"] for code in ("invalid_pattern", "permission_denied", "execution_failed")
                  if selection.mode == "regex" and channel_metrics.get("lexical", {}).get("status") == code), None)
    result = {"ok": not error, "retrieval_status": "failed" if error else "partial" if reasons else
              "matches" if candidates else "no_matches", "candidates": candidates, "scope": list(scope or ()),
              "coverage": {"complete": not reasons, "limitations": sorted(reasons), "eligible_files": len(paths),
                           "indexed_files": len(documents), "files_examined": files_examined},
              "repository_id": repository_id, "workspace_id": workspace_id,
              "checkout_sha256": _marker_digest(marker),
              "channels": channel_metrics, "truncated": bool(reasons),
              "retrieval_metrics": {"input_bytes": input_bytes, "cache_hits": cache_hits, "files_parsed": files_parsed,
                                    "invalidated_entries": cache.invalidated_entries(),
                                    "index_ms": round(parse_ms, 3), "fusion_ms": round(score_ms, 3),
                                    "deduplicated": sum(len(rows) for rows in selected.values()) - len(fused),
                                    "duration_ms": round((time.monotonic() - started) * 1000, 3)},
              "summary": f"Retrieved {len(candidates)} repository evidence candidates" + (" with limited coverage" if reasons else "")}
    if error:
        result.update(error="The selected regex operation failed.", error_code=error.upper())
    result["_validation"] = (marker, cache.repository_root, filters, exclusions, deadline,
                             observed_versions if not candidates and not reasons else None, selection.mode)
    if not defer_validation:
        validate_retrieval(root, result, check_active)
    return result


def validate_retrieval(root, result, check):
    """Verify fresh anchors before sealing a receipt or returning a direct result."""
    validation = result.pop("_validation", None)
    if validation is None:
        return
    marker, repository_root, filters, exclusions, deadline, absence, mode = validation
    rows = result["candidates"]
    paths = {stamp["path"] for row in rows for stamp in source_stamps(row)} | set(absence or ())
    validation_deadline = max(deadline, time.monotonic() + 0.25)
    eligible, unavailable = _honor_ignores(root, sorted(paths), validation_deadline, repository_root) if paths else ([], False)
    current = {}
    if checkout_marker(root, repository_root) == marker:
        for path in eligible:
            check()
            if time.monotonic() >= validation_deadline:
                break
            try:
                from mana_agent.repository_evidence.observations import cached_source_snapshot

                snapshot = cached_source_snapshot(root, path)
                current[path] = snapshot.digest if snapshot is not None else sha256(
                    checkout_source_bytes(root, path),
                ).hexdigest()
            except (OSError, ValueError):
                continue
    stable_checkout = checkout_marker(root, repository_root) == marker
    fresh = [row for row in rows if stable_checkout and not unavailable and
             all(current.get(stamp["path"]) == stamp["sha256"] for stamp in source_stamps(row))]
    for row in fresh:
        row["freshness"] = "current"
    stale = len(rows) - len(fresh)
    if absence is not None:
        def check_absence():
            check()
            if time.monotonic() >= validation_deadline:
                raise RetrievalLimit()

        try:
            scope = tuple(result["scope"]) or None
            observed_paths, limits = ([], ()) if mode == "exact_path" and not (root / scope[0]).is_file() else _paths(
                root, scope, filters, exclusions, (), check_absence, validation_deadline, repository_root)
            absence_current = not limits and not unavailable and stable_checkout and current == absence \
                and set(observed_paths) == set(absence)
        except (OSError, ValueError, RetrievalLimit):
            absence_current = False
        if absence_current:
            result["negative_scope_sha256"] = sha256(json.dumps(absence, sort_keys=True).encode()).hexdigest()
        else:
            stale += 1
    if stale:
        mark_stale(result, fresh, stale)


def _marker_digest(marker):
    return sha256(repr(marker).encode("utf-8")).hexdigest()


def revalidate_replay(root, repository_root, result, arguments, check):
    """Keep a duplicate invocation's receipt while withdrawing stale claims."""
    if "checkout_sha256" not in result:
        return
    marker = checkout_marker(root, repository_root)
    if _marker_digest(marker) != result["checkout_sha256"] or result.get("negative_scope_sha256"):
        mark_stale(result, [], max(1, len(result["candidates"])))
        return
    result["_validation"] = (marker, repository_root, (), (), time.monotonic() + 1, None, arguments.get("mode"))
    validate_retrieval(root, result, check)


def mark_stale(result, fresh, stale):
    result.update(candidates=fresh, retrieval_status="partial" if fresh else "stale", stale=not fresh, truncated=True,
                  summary=f"Retrieved {len(fresh)} current candidates. Source changed during retrieval.")
    result.pop("negative_scope_sha256", None)
    coverage = result["coverage"]
    coverage["complete"] = False
    coverage["limitations"] = sorted(set(coverage["limitations"]) | {"source_changed"})
    result["retrieval_metrics"]["stale_rejected"] = stale
