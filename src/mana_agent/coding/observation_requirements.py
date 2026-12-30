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
    symbol: str = Field(default="", max_length=500)
    line_range: tuple[int, int] | None = None
    source_view: str = Field(default="", max_length=80)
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
                    or any((self.path, self.query, self.scope, self.symbol, self.source_view, self.required_fields))):
                raise ValueError("Status dependencies require status_only and an exact operation or job identity")
        elif self.revision_policy == "status_only":
            raise ValueError("Result content requires current revision policy")
        if (self.effect and self.kind != "mutation" or self.criterion and self.kind != "verification"
                or self.symbol and self.kind not in {"source", "evidence"}):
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
        outcome = selected.get("outcome") or result["status"]
        if self.outcome == "success":
            if result["status"] != "success" or outcome in {"partial", "stale", "invalidated", "failed"}:
                return False
        elif self.outcome == "reused":
            if result["status"] != "success" or not selected.get("reused") or selected.get("partial"):
                return False
        elif self.outcome != outcome and self.outcome != result["status"]:
            return False
        if self.kind == "status":
            return True
        if selected.get("kind") != self.kind or (selected.get("partial") and self.outcome != "partial"):
            return False
        if (self.path and self.path not in selected.get("paths", ())
                or self.query and self.query != selected.get("query")
                or self.scope and list(self.scope) != selected.get("scope")
                or self.symbol and self.symbol not in selected.get("symbols", ())
                or self.source_view and self.source_view != selected.get("source_view")
                or self.criterion and self.criterion not in selected.get("criteria", ())
                or not set(self.required_fields) <= set(selected.get("fields", ()))):
            return False
        if self.effect and [self.path, self.effect] not in selected.get("effects", ()):
            return False
        if self.line_range:
            first, last = self.line_range
            if not any(path == self.path and start <= first <= last <= end
                       for path, start, end in selected.get("ranges", ())):
                return False
        return True
