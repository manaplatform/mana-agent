"""Receipt-backed progress and bounded recovery within a native coding assignment."""

from dataclasses import dataclass, field
import re
from typing import Any

from mana_agent.coding.adaptive import EVIDENCE_NEED, REPOSITORY_EVIDENCE_TOOLS, SHELL_TOOL_NAMES
from mana_agent.coding.models import ISOLATED_CHECK_TOOL
from mana_agent.coding.scheduler import extract_target_paths
from mana_agent.human_inbox.models import canonical_digest
from mana_agent.repository_evidence.observations import source_rows
from mana_agent.tools.repository_search import search_selection_key


_HISTORY_LIMIT = 256
_ALIASES = {"batch_read_files": "repo_batch_read", "batch_search_files": "repo_batch_search"}
_SOURCE_LOCATION = re.compile(r"(?<![\w./-])([\w./-]+\.[A-Za-z][\w-]*)(?=:\d|\(\d|[\s\"'\x60,!?)]|\.(?:\s|$)|$)")
_DIAGNOSTIC_NOISE = re.compile(r"\b(?:0x[\da-fA-F]+|\d+(?:\.\d+)?\s*(?:ms|seconds?|s))\b")
_DIAGNOSTIC_LINE = re.compile(r"(\.[a-zA-Z0-9]+:)[0-9]+(?::[0-9]+)?")
_DEPENDENCY_ERROR = re.compile(r"\b(?:ModuleNotFoundError|command not found|No module named)\b", re.IGNORECASE)
_COMPILER_ERROR = re.compile(r"\b(?:SyntaxError|fatal error|compilation (?:failed|terminated)|error\[E\d+\])", re.IGNORECASE)
_TEST_ERROR = re.compile(r"\b(?:AssertionError|FAILED\b|failing tests?)", re.IGNORECASE)


_COMMON_TERMS = frozenset({
    "about", "after", "before", "change", "check", "code", "create", "error", "file", "find",
    "implement", "method", "module", "problem", "project", "report", "return", "source", "test",
    "that", "their", "them", "there", "these", "this", "update", "when", "where", "with", "work",
})


def _engineering_terms(text: str) -> set[str]:
    words = re.findall(r"[A-Za-z][a-z]+|[A-Z]+(?=[A-Z][a-z]|[^A-Za-z]|$)|[a-z]+", text)
    terms = {word.casefold().rstrip("s") for word in words if len(word) >= 4}
    return terms - _COMMON_TERMS


def action_identity(name: str, arguments: dict[str, Any]) -> str:
    normalized = {key: value for key, value in arguments.items() if key not in {EVIDENCE_NEED, "repository_reason"}}
    search = search_selection_key(name, normalized)
    if search is not None:
        # Result limits and surrounding context change presentation, not the search strategy.
        def query_digest(key):
            return canonical_digest([*key[:4], key[5][:3] if key[5] else None])

        if search[0] == "text_batch":
            children = sorted({query_digest(item) for item in search[1]})
            return children[0] if len(children) == 1 else canonical_digest(children)
        return query_digest(search)
    if name in SHELL_TOOL_NAMES:
        name = "shell_command"
        nested = normalized.get("action")
        if isinstance(nested, dict):
            normalized = {**nested, **{key: value for key, value in normalized.items() if key != "action"}}
        command = next((normalized[key] for key in ("argv", "commands", "command", "cmd", "script")
                        if normalized.get(key)), None)
        if isinstance(command, list) and len(command) == 1 and "commands" in normalized:
            command = command[0]
        normalized = {"command": command, "cwd": normalized.get("cwd") or "."}
    elif name == ISOLATED_CHECK_TOOL:
        from mana_agent.coding.verification_evidence import check_identity

        if normalized.get("argv"):
            normalized = check_identity(normalized)
    return canonical_digest([_ALIASES.get(name, name), normalized])


def recovery_feedback(name: str, result: dict[str, Any]) -> tuple[str, str] | None:
    """Classify observed failures without using provider or subprocess prose as instructions."""
    code = str(result.get("error_code") or "").lower()
    status = result.get("search_status")
    if result.get("permission_required"):
        return "approval_required", "The exact action is waiting for approval."
    if code in {"tool_not_authorized", "permissionerror", "permission_denied", "search_permission_denied", "invalid_approval",
                "sandbox_violation", "execution_authority_rejected"} or status == "permission_denied":
        return "permission_denied", "Use the existing approval path where offered or choose an authorized operation."
    if result.get("stale"):
        return "stale_evidence", "Refresh the affected source if it still matters to the task."
    if result.get("cancelled") or (result.get("execution") or {}).get("status") == "interrupted" or code == "recovery_reconciliation_required":
        return "interrupted", "Use the durable operation receipt to reconcile the outcome before any retry."
    if code == "lsp_timeout":
        return "timeout", "The server request stopped. Select scoped structural navigation or text search when useful."
    if result.get("timed_out") or status == "timed_out" or (result.get("execution") or {}).get("status") == "timed_out":
        return "timeout", "Focus the operation or inspect its prerequisites before retrying."
    if status in {"invalid_pattern", "invalid_selection"} or code == "search_scope_rejected":
        return "invalid_search", "Correct the query, glob, or scoped paths specified in the result."
    if status in {"no_matches", "repeated_search"}:
        return str(status), "Use a different relevant query or scope, or inspect a known file or caller."
    if code in {"file_not_found", "filenotfounderror", "not_found", "target_missing"}:
        return "file_not_found", "Locate the current path with a targeted search or listing."
    if code in {"patch_context_not_found", "patch_context_ambiguous", "patch_context_mismatch"}:
        return "patch_context_mismatch", "Read the affected range at its current source version before rebuilding the patch."
    if code in {"stale_patch_source", "patch_write_failed"}:
        return "stale_patch_source", "Refresh the affected source range and select a new exact patch."
    if code == "patch_write_incomplete":
        return "interrupted", "Review the recorded partial mutation before selecting another edit."
    if code in {"search_executable_missing", "missing_dependency", "dependency_missing", "lsp_unavailable"}:
        return "missing_dependency", "Check the prerequisite or choose a compatible authorized operation."
    if code == "unchanged_failed_check":
        return "unchanged_failed_check", "Use the retained diagnostic or explain what changed outside the observed source."
    if code in {"unknown_tool", "unsupported_operation", "notimplementederror"}:
        return "unsupported_operation", "Select a compatible registered tool."
    if code in {"invalid_arguments", "validationerror", "invalid_patch_format", "invalid_verification_command"}:
        return "invalid_arguments", "Correct the specified argument using the offered schema."
    if code == "budget_exceeded":
        return "budget_exhausted", "Reassess remaining work and use the accounting renewal tool if offered."
    if name == ISOLATED_CHECK_TOOL and result.get("passed") is False:
        observations = result.get("diagnostics") or ()
        if any(row.get("category") in {"setup", "prerequisite"} for row in observations):
            return "prerequisite_failed", "Inspect the retained setup or dependency diagnostic before selecting the next check."
        output = str(result.get("output") or "")[:4000]
        if _DEPENDENCY_ERROR.search(output):
            return "missing_dependency", "Inspect the missing prerequisite and run the check in the authorized environment."
        if result.get("setup_receipts") and result["setup_receipts"][-1].get("exit_code") not in {0, None}:
            return "prerequisite_failed", "Inspect the first failing setup diagnostic before rerunning the check."
        if _COMPILER_ERROR.search(output):
            return "compilation_failed", "Inspect the first compiler error and its source before rebuilding."
        if _TEST_ERROR.search(output):
            return "test_failed", "Inspect the failing assertion and the behavior it exercises before rerunning the test."
        return "verification_failed", "Use the first relevant compiler or test diagnostic to guide the next repair."
    if result.get("ok") is False:
        return "operation_failed", "Use the reported diagnostic to correct the request or choose a different authorized action."
    return None


@dataclass
class AdaptiveProgress:
    """Keep only bounded digests, relevant paths and counters in the native checkpoint."""

    cycles: int = 0
    recovery_cycles: int = 0
    recovering: bool = False
    corrections: list[str] = field(default_factory=list)
    witnesses: list[str] = field(default_factory=list)
    versions: dict[str, list[str]] = field(default_factory=dict)
    diagnostic_paths: list[str] = field(default_factory=list)
    diagnostic_topics: list[str] = field(default_factory=list)
    relevant_paths: list[str] = field(default_factory=list)
    last_action: str = ""
    renewal_waiting: bool = False
    renewal_credit: bool = False
    renewal_disabled: bool = False

    @classmethod
    def restore(cls, data: dict) -> "AdaptiveProgress":
        if data.get("version") != 1:
            return cls()
        return cls(**{key: data[key] for key in cls.__dataclass_fields__ if key in data})

    def checkpoint(self) -> dict:
        return {"version": 1, **vars(self)}

    def correction_key(self, code: str, selections: list[tuple[str, dict]]) -> str:
        paths = {path for name, args in selections for path in extract_target_paths(name, args)}
        versions = {path: self.versions.get(path, [])[-1:] for path in paths}
        return canonical_digest([code, sorted(action_identity(name, args) for name, args in selections), versions])

    def _remember(self, digest: str) -> bool:
        if digest in self.witnesses:
            return False
        self.witnesses[:] = [*self.witnesses[-(_HISTORY_LIMIT - 1):], digest]
        return True

    def observe(self, name: str, args: dict, result: dict, *, goal: str, targets: set[str]) -> bool:
        self.last_action = name
        advanced = False
        goal_paths = set(_SOURCE_LOCATION.findall(goal))
        current_targets = targets | set(self.diagnostic_paths) | set(self.relevant_paths) | goal_paths
        has_confirmed_targets = bool(targets or goal_paths.intersection(self.versions))

        def in_scope(path: str) -> bool:
            return any(path == target or path.startswith(target.rstrip("/") + "/") for target in current_targets)

        for row in result.get("mutations") or ():
            path, before, after = row.get("path"), row.get("before_sha256"), row.get("after_sha256")
            if not path or row.get("status") == "unknown" or before == after:
                continue
            versions = self.versions.setdefault(path, [before or "missing"])
            after = after or "missing"
            fresh = self._remember(canonical_digest(["change", path, after]))
            relevant = not has_confirmed_targets or in_scope(path)
            advanced |= fresh and after not in versions and relevant
            versions[:] = [*versions[-15:], after]
            if relevant:
                self.relevant_paths[:] = list(dict.fromkeys([*self.relevant_paths, path]))[-_HISTORY_LIMIT:]
        if len(self.versions) > _HISTORY_LIMIT:
            self.versions = dict(list(self.versions.items())[-_HISTORY_LIMIT:])

        if name == ISOLATED_CHECK_TOOL and result.get("verification_progress_digest"):
            # Ignore timing, receipt IDs and source-version churn in diagnostic credit.
            output = str(result.get("output") or "")[:4000]
            outcome = (result.get("passed"), result.get("exit_code"),
                       [row.get("exit_code") for row in result.get("setup_receipts") or ()])
            diagnostic = _DIAGNOSTIC_LINE.sub(r"\g<1>#", _DIAGNOSTIC_NOISE.sub("#", output)) if result.get("passed") is False else ""
            observed = result.get("diagnostics") or ()
            identities = sorted({row["id"] for row in observed if "id" in row})
            if observed and result.get("passed") is False:
                diagnostic = "\n".join(row.get("message", "") for row in observed[:2])
            digest = canonical_digest([name, outcome, identities]) if identities and result.get("passed") is False else (
                canonical_digest([name, action_identity(name, args), outcome, diagnostic]))
            if result.get("verification_available") is False:
                return advanced
            self.diagnostic_paths[:] = list(dict.fromkeys([
                *self.diagnostic_paths, *_SOURCE_LOCATION.findall(output),
                *(row["path"] for row in observed if row.get("path")),
            ]))[-_HISTORY_LIMIT:]
            if diagnostic:
                self.diagnostic_topics[:] = list(dict.fromkeys(
                    [*self.diagnostic_topics, diagnostic[:500]]))[-8:]
            return self._remember(digest) or advanced

        if name in REPOSITORY_EVIDENCE_TOOLS and (result.get("ok") or result.get("files")) and not result.get("reused"):
            query = args.get("query") or args.get("symbol")
            goal_text = goal + "\n" + "\n".join(self.diagnostic_topics)
            anchored_query = isinstance(query, str) and bool(query.strip()) and query.strip().casefold() in goal_text.casefold()
            terms = _engineering_terms(goal_text)
            for match in (result.get("matches") or ())[:40]:
                path = match.get("file") if isinstance(match, dict) else None
                matching_text = match.get("text", "") if isinstance(match, dict) else ""
                behavior = isinstance(matching_text, str) and len(terms.intersection(_engineering_terms(matching_text))) >= 2
                if path and (in_scope(path) or anchored_query or behavior):
                    # The subsequent source read can establish a relevant file revision.
                    self.relevant_paths[:] = list(dict.fromkeys([*self.relevant_paths, path]))[-_HISTORY_LIMIT:]
            if name in {"repository_map", "context_read_artifact"}:
                return advanced
            for index, row in enumerate(source_rows(result)):
                if index >= 40:
                    break
                source = row.get("source_evidence") or {}
                path = source.get("path")
                revision = source.get("sha256")
                if not path or not revision or row.get("stale") or row.get("ok") is False:
                    continue
                symbol = source.get("symbol", "")
                observed = " ".join(str(row.get(key, ""))[:400] for key in
                                    ("name", "qualified_name", "caller", "callee", "signature"))
                observed = f"{observed} {symbol}"
                short_name = (row.get("name") or symbol.rsplit(".", 1)[-1]).strip()
                named = bool(short_name and re.search(rf"(?<![\w]){re.escape(short_name)}(?![\w])", goal_text, re.I))
                behavior = len(terms.intersection(_engineering_terms(observed))) >= 2
                structural = name in {"find_symbols", "call_graph", "navigate_symbol"}
                relevant = (path in current_targets or not structural and in_scope(path)
                            or bool(observed.strip()) and (named or behavior or
                                anchored_query and query.strip().casefold() in observed.casefold()))
                if relevant:
                    versions = self.versions.setdefault(path, [])
                    advanced |= revision not in versions and self._remember(canonical_digest(["source", path, revision]))
                    self.relevant_paths[:] = list(dict.fromkeys([*self.relevant_paths, path]))[-_HISTORY_LIMIT:]
                    if not versions or versions[-1] != revision:
                        versions[:] = [*versions[-15:], revision]
            if len(self.versions) > _HISTORY_LIMIT:
                self.versions = dict(list(self.versions.items())[-_HISTORY_LIMIT:])
        return advanced

    def advance(self, meaningful: bool, max_cycles: int) -> str | None:
        if meaningful:
            self.cycles = self.recovery_cycles = 0
            self.recovering = False
            return None
        self.cycles += 1
        if self.recovering:
            self.recovery_cycles += 1
            return "exhausted" if self.recovery_cycles >= max_cycles else None
        if self.cycles >= max_cycles:
            self.recovering = True
            return "replan"
        return None
