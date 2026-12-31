"""Selectors for committed, scoped results used by Coding assignments."""

from typing import Literal

from pydantic import Field, model_validator

from mana_agent.execution_supervisor.models import StrictModel
from mana_agent.tool_runtime.registry import tool_key
from mana_agent.tools.repository import normalize_discovery_path


class ObservationRequirement(StrictModel):
    producer: str = Field(min_length=1, max_length=64)
    kind: Literal["source", "listing", "projection", "evidence", "mutation", "command", "git", "verification", "status"]
    tool: str = Field(min_length=1, max_length=150)
    path: str = Field(default="", max_length=500)
    query: str = Field(default="", max_length=2000)
    scope: tuple[str, ...] = Field(default=(), max_length=16)
    subquery_index: int | None = Field(default=None, ge=0, le=49)
    symbol: str = Field(default="", max_length=500)
    line_range: tuple[int, int] | None = None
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
                or self.subquery_index is not None and (self.kind != "source" or not self.query)
                or self.revision and self.kind not in {"source", "evidence"}):
            raise ValueError("The selector is incompatible with the observation kind")
        if not (self.job_id or self.operation_id):
            selectors = {
                "source": bool(self.path and (self.tool != "repo_search" or self.query)),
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
                or (self.kind not in {"source", "evidence"}
                    and not set(self.required_fields) <= set(selected.get("fields", ())))):
            return False
        if self.effect and [self.path, self.effect] not in selected.get("effects", ()):
            return False
        if self.kind in {"source", "evidence"}:
            return bool(self.matching_rows(result, selected))
        return (self._matches_outcome(result, selected)
                and (not self.path or self.path in selected.get("paths", ()))
                and (not self.query or self.query == selected.get("query"))
                and (not self.scope or list(self.scope) == selected.get("scope"))
                and (not self.source_view or self.source_view == selected.get("source_view")))

    def matching_rows(self, result, selected):
        """Select compatible witnesses within a single authorized receipt."""
        from mana_agent.coding.read_share import coverage_complete

        if self.kind not in {"source", "evidence"}:
            return []
        fields = set(self.required_fields)
        envelope_fields = set(selected.get("fields", ()))
        rows = []
        groups = {}
        for row in selected.get("rows", ()):
            if (row.get("fields") is not None
                    and not (fields <= set(row["fields"]) or fields <= envelope_fields)):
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
