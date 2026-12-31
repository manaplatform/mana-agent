"""Selectors for committed, scoped results used by Coding assignments."""

from typing import Annotated, Literal

from pydantic import Field, StrictBool, StrictInt, model_validator

from mana_agent.execution_supervisor.models import StrictModel
from mana_agent.tool_runtime.registry import tool_key
from mana_agent.tools.repository import normalize_discovery_path
from mana_agent.tools.repository_search import BATCH_SEARCH_TOOLS, TEXT_SEARCH_TOOLS, effective_text_search_options


BATCH_READ_TOOLS = frozenset({"repo_batch_read", "batch_read_files"})


class SearchObservationOptions(StrictModel):
    glob: str = "**/*"
    globs: list[str] = Field(default_factory=list, max_length=64)
    exclude_dirs: list[str] = Field(default_factory=list)
    regex: StrictBool = False
    case_sensitive: StrictBool = True
    context: StrictInt = Field(default=0, ge=0, le=10)
    limit: StrictInt | None = None


class ObservationRequirement(StrictModel):
    producer: str = Field(min_length=1, max_length=64)
    kind: Literal["source", "listing", "projection", "evidence", "mutation", "command", "git", "verification", "status"]
    tool: str = Field(min_length=1, max_length=150)
    path: str = Field(default="", max_length=500)
    query: str = Field(default="", max_length=2000)
    scope: tuple[str, ...] = Field(default=(), max_length=16)
    subquery_index: int | None = Field(default=None, ge=0, le=49)
    search_options: SearchObservationOptions | None = Field(
        default=None,
        description=("Effective options for one text search or batch subquery. Omitted options use tool defaults "
                     "unless an exact operation or job is selected."),
    )
    symbol: str = Field(default="", max_length=500)
    line_range: Annotated[
        tuple[int, ...], Field(min_length=2, max_length=2, description="First and last source lines, inclusive."),
    ] | None = None
    source_view: str = Field(default="", max_length=80)
    revision: str = Field(default="", max_length=160)
    operation_id: str = Field(default="", max_length=300)
    job_id: str = Field(default="", max_length=400)
    effect: Literal["", "add", "update", "delete", "move", "create", "modify", "edit"] = ""
    criterion: str = Field(default="", max_length=300)
    outcome: Literal[
        "success", "matches", "no_matches", "failed", "partial", "cancelled", "skipped",
        "denied", "waiting_approval", "invalidated", "reused", "timed_out", "interrupted",
    ] = "success"
    required_fields: tuple[str, ...] = Field(default=(), max_length=16)
    revision_policy: Literal["current", "status_only"] = "current"

    @model_validator(mode="after")
    def validate_selectors(self):
        from mana_agent.tool_runtime.providers import builtin_tools

        tool = tool_key(self.tool)
        if not tool:
            raise ValueError("A registered tool name is required")
        definition = builtin_tools().resolve(tool)
        object.__setattr__(self, "tool", tool_key(definition.name) if definition else tool)
        if self.effect:
            canonical_effect = {"add": "create", "update": "edit", "modify": "edit"}.get(self.effect, self.effect)
            object.__setattr__(self, "effect", canonical_effect)
        if self.path:
            object.__setattr__(self, "path", normalize_discovery_path(self.path, allow_root_listing=self.kind == "listing"))
        object.__setattr__(self, "scope", tuple(normalize_discovery_path(path, allow_root_listing=True) for path in self.scope))
        if self.line_range and (self.kind not in {"source", "evidence"} or not self.path
                                or not 1 <= self.line_range[0] <= self.line_range[1]):
            raise ValueError("A source range requires a literal path and increasing positive line numbers")
        if self.kind == "status":
            if (self.revision_policy != "status_only"
                    or any((self.path, self.query, self.scope, self.symbol, self.source_view, self.required_fields, self.revision,
                               self.subquery_index is not None))):
                raise ValueError("Status dependencies require status_only and an exact operation or job identity")
        elif self.revision_policy == "status_only":
            raise ValueError("Result content requires current revision policy")
        if (self.effect and self.kind != "mutation" or self.criterion and self.kind != "verification"
                or self.symbol and self.kind not in {"source", "evidence"}
                or self.subquery_index is not None and (
                    self.kind != "source" or self.tool not in BATCH_SEARCH_TOOLS or not self.query
                )
                or self.revision and self.kind not in {"source", "evidence"}):
            raise ValueError("The selector is incompatible with the observation kind")
        if self.search_options is not None:
            if self.kind != "source" or self.tool not in TEXT_SEARCH_TOOLS:
                raise ValueError("Search options require a text search source dependency")
            effective_text_search_options(self.tool, self.search_options.model_dump())
        if not (self.job_id or self.operation_id):
            selectors = {
                "source": (bool(self.query and (self.path or self.scope))
                           if self.tool in TEXT_SEARCH_TOOLS else bool(self.path)),
                "listing": bool(self.path or self.scope),
                "projection": bool(self.required_fields and (self.path or self.scope or self.query)),
                "evidence": bool(self.query and (self.path or self.scope)),
                "mutation": bool(self.path and self.effect),
                "command": False,
                "git": bool(self.source_view and self.required_fields),
                "verification": bool(self.criterion),
                "status": False,
            }
            if not selectors[self.kind]:
                raise ValueError("The observation kind needs an exact operation ID or its specific selectors")
        return self

    @property
    def uses_source_rows(self) -> bool:
        if self.kind not in {"source", "evidence"}:
            return False
        return self.tool not in BATCH_READ_TOOLS or bool(
            self.path or self.symbol or self.line_range or self.revision
        )

    def matches(self, event, request, result, sharing) -> bool:
        names = {tool_key(request["tool_name"])}
        if identity := request.get("tool_identity"):
            names.add(tool_key(identity.rsplit(":", 1)[-1]))
        if (self.tool not in names
                or self.operation_id and self.operation_id != result["operation_id"]
                or self.job_id and self.job_id != event["job_id"]):
            return False
        selected = sharing.get("selector", {})
        if self.kind == "status":
            return self._matches_outcome(result, selected)
        if (selected.get("kind") != self.kind
                or self.criterion and self.criterion not in selected.get("criteria", ())
                or (not self.uses_source_rows
                    and not set(self.required_fields) <= set(selected.get("fields", ())))):
            return False
        if self.effect and [self.path, self.effect] not in selected.get("effects", ()):
            return False
        if self.uses_source_rows:
            return bool(self.matching_rows(result, selected, arguments=sharing.get("arguments")))
        return (self._matches_outcome(result, selected)
                and (not self.path or self.path in selected.get("paths", ()))
                and (not self.query or self.query == selected.get("query"))
                and (not self.scope or list(self.scope) == selected.get("scope"))
                and (not self.source_view or self.source_view == selected.get("source_view")))

    def matching_rows(self, result, selected, *, arguments=None):
        """Select compatible witnesses within a single authorized receipt."""
        from mana_agent.coding.read_share import coverage_complete

        if self.kind not in {"source", "evidence"}:
            return []
        fields = set(self.required_fields)
        envelope_fields = set(selected.get("fields", ()))
        search = self.tool in TEXT_SEARCH_TOOLS
        batch_read = self.tool in BATCH_READ_TOOLS
        row_only = batch_read and selected.get("partial") and self.outcome in {"success", "reused"}
        expected_options = None
        if search and (self.search_options is not None or not (self.operation_id or self.job_id)):
            expected_options = effective_text_search_options(
                self.tool, self.search_options.model_dump() if self.search_options is not None else {},
            )
        subquery_options = {}
        rows = []
        groups = {}
        for row in selected.get("rows", ()):
            row_fields = row.get("fields")
            if row_only and not fields <= set(row_fields or ()):
                continue
            if row_fields is not None and not (fields <= set(row_fields) or fields <= envelope_fields):
                continue
            if (not self._matches_outcome(result, selected | row)
                    or self.path and self.path != row.get("path")
                    or self.query and self.query != row.get("query")
                    or self.scope and list(self.scope) != row.get("scope")
                    or self.subquery_index is not None and self.subquery_index != row.get("subquery_index")
                    or self.symbol and self.symbol != row.get("symbol")
                    or self.source_view and self.source_view != row.get("source_view")
                    or self.revision and self.revision != row.get("revision")):
                continue
            if (batch_read and self.outcome in {"success", "reused"}
                    and row.get("outcome") != "success"):
                continue
            if search:
                index = row.get("subquery_index")
                key = (index, row.get("query"), tuple(row.get("scope") or ()))
                if "search_options" in row:
                    options = row["search_options"]
                else:
                    if key not in subquery_options:
                        subquery_options[key] = self._legacy_search_row_options(row, arguments)
                    options = subquery_options[key]
                if options is None or expected_options is not None and options != expected_options:
                    continue
            if row_only:
                row = {**row, "row_only": True}
            if not self.line_range:
                rows.append(row)
                continue
            if not row.get("range"):
                continue
            start, end = row["range"]
            if end < self.line_range[0] or start > self.line_range[1]:
                continue
            if row.get("line_offsets") and row.get("source_revision"):
                key = (row["path"], row["revision"], tuple(row["source_revision"]), row["source_view"],
                       row.get("symbol"), row.get("query"), tuple(row.get("scope") or ()),
                       row.get("total_lines"), row.get("outcome"), row.get("subquery_index"))
                groups.setdefault(key, []).append(row)
            elif start <= self.line_range[0] <= self.line_range[1] <= end:
                rows.append(row)
        for group in groups.values():
            if coverage_complete(self.line_range, [tuple(row["range"]) for row in group]):
                rows.append(group[0] if len(group) == 1 else {
                    **group[0], "range": list(self.line_range), "interval_rows": group,
                })
        return rows

    def _legacy_search_row_options(self, row, arguments):
        index = row.get("subquery_index")
        if self.tool in BATCH_SEARCH_TOOLS:
            if type(index) is not int or not 0 <= index < 50:
                return None
        elif index is not None:
            return None
        if arguments is None:
            return None
        # Old selectors can be bound to the admitted arguments stored with
        # the receipt. The batch position is part of that binding.
        from mana_agent.tools.repository import _selected_discovery_scope

        try:
            selection = arguments["patterns"][index] if index is not None else arguments
            scope = _selected_discovery_scope(selection)
            if row.get("query") != selection.get("query") or row.get("scope") != list(scope or ()):
                return None
            return effective_text_search_options(self.tool, selection)
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            return None

    def _matches_outcome(self, result, selected):
        outcome = selected.get("outcome") or result["status"]
        if self.outcome == "success":
            return (result["status"] == "success" and not selected.get("partial")
                    and outcome in {"success", "matches", "no_matches", "complete"})
        if self.outcome == "reused":
            return result["status"] == "success" and bool(selected.get("reused")) and not selected.get("partial")
        if self.outcome in {"matches", "no_matches"}:
            return result["status"] == "success" and outcome == self.outcome and not selected.get("partial")
        return outcome == self.outcome or self.kind == "status" and result["status"] == self.outcome
