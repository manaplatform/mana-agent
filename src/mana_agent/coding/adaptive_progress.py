"""Receipt-backed progress and recovery within a native coding assignment."""

from collections.abc import Iterable
from dataclasses import asdict, dataclass, field, replace
from enum import Enum
import json
import re
from typing import Any

from mana_agent.coding.adaptive import (
    LEGACY_INSPECTION_METADATA, REPOSITORY_EVIDENCE_TOOLS, SHELL_TOOL_NAMES,
)
from mana_agent.coding.evidence_tools import INTEGRATE, INVESTIGATE
from mana_agent.coding.models import ISOLATED_CHECK_TOOL
from mana_agent.coding.scheduler import extract_target_paths
from mana_agent.coding.verification_evidence import check_identity, qualifies_for_completion, verification_kind
from mana_agent.human_inbox.models import canonical_digest
from mana_agent.repository_evidence.models import relative_source, supported_observation
from mana_agent.repository_evidence.observations import exact_source_rows, source_revision, source_rows
from mana_agent.tools.repository_search import search_selection_key


_HISTORY_LIMIT = 256
_RECENT_LIMIT = 32
_ROWS_LIMIT = 40  # The existing bounded evidence projection.
CHECKPOINT_BYTES = 256 * 1024
SCORING_POLICY = "p0-e1-v1"
PROGRESS_THRESHOLD = 0.5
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
    text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", text)
    words = re.findall(r"[^\W\d_]+", text.casefold())
    terms = {word.removesuffix("s") for word in words if len(word) >= 3}
    return terms - _COMMON_TERMS


def action_identity(name: str, arguments: dict[str, Any]) -> str:
    normalized = {key: value for key, value in arguments.items()
                  if key != "repository_reason" and key not in LEGACY_INSPECTION_METADATA}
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
        if normalized.get("argv"):
            normalized = check_identity(normalized)
    elif name == "read_file":
        normalized = [normalized.get("path"), normalized.get("start_line") or 1,
                      normalized.get("end_line")]
    elif name == "retrieve_repository_evidence":
        normalized.pop("limit", None)
        for key in ("paths", "globs", "exclude_dirs", "channels", "anchors"):
            if isinstance(normalized.get(key), list):
                normalized[key] = sorted(normalized[key])
    return canonical_digest([_ALIASES.get(name, name), normalized])


def recovery_feedback(name: str, result: dict[str, Any]) -> tuple[str, str] | None:
    """Classify observed failures without using provider or subprocess prose as instructions."""
    code = str(result.get("error_code") or "").lower()
    status = result.get("search_status")
    if result.get("permission_required"):
        return "approval_required", "The exact action is waiting for approval."
    if result.get("running"):
        return "running", "Wait for the authorized operation to settle."
    if result.get("provider_unavailable"):
        return "provider_unavailable", "Use the existing provider retry or resume path if available."
    if name == "context_read_artifact" and code == "artifact_scope_mismatch":
        return "artifact_scope_mismatch", (
            "Use the current observation. If its text is needed, call context_read_artifact with path "
            "and optional line_start and line_end only. Omit the rejected artifact and evidence IDs."
        )
    if name == "context_read_artifact" and code == "retained_context_not_found":
        return "retained_context_not_found", "Use the retained summary or read the precise missing source range."
    if code == "scoped_evidence_required":
        return code, "Use literal repository-relative paths or a targeted filename glob for the search."
    if code in {"tool_not_authorized", "permissionerror", "permission_denied", "search_permission_denied", "invalid_approval",
                "sandbox_violation", "execution_authority_rejected", "approval_denied", "approval_expired"
                } or status == "permission_denied":
        return "permission_denied", "Use the existing approval path where offered or choose an authorized operation."
    if result.get("stale"):
        return "stale_evidence", "Refresh the affected source if it still matters to the task."
    if code == "stale_verification_approval":
        return "stale_evidence", "Review the current inputs and request fresh approval for the check."
    if (result.get("cancelled") or result.get("reconciliation_required")
            or (result.get("execution") or {}).get("status") == "interrupted"
            or code in {"cancelled", "recovery_reconciliation_required"}):
        return "interrupted", "Use the durable operation receipt to reconcile the outcome before any retry."
    if code == "lsp_timeout":
        return "timeout", "The server request stopped. Select scoped structural navigation or text search when useful."
    if (result.get("timed_out") or status == "timed_out" or code == "tool_group_timeout"
            or (result.get("execution") or {}).get("status") == "timed_out"):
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


class ProgressKind(str, Enum):
    MEANINGFUL_PROGRESS = "MEANINGFUL_PROGRESS"
    INVESTIGATION_PROGRESS = "INVESTIGATION_PROGRESS"
    DIAGNOSTIC_PROGRESS = "DIAGNOSTIC_PROGRESS"
    VERIFICATION_PROGRESS = "VERIFICATION_PROGRESS"
    RECOVERY_PROGRESS = "RECOVERY_PROGRESS"
    NO_NEW_INFORMATION = "NO_NEW_INFORMATION"
    REPETITIVE_ACTION = "REPETITIVE_ACTION"
    REGRESSION = "REGRESSION"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    EXTERNAL_BLOCKER = "EXTERNAL_BLOCKER"


class ProgressDimension(str, Enum):
    EVIDENCE_NOVELTY = "evidence_novelty"
    DIAGNOSTIC_IMPROVEMENT = "diagnostic_improvement"
    IMPLEMENTATION_PROGRESS = "implementation_progress"
    VERIFICATION_PROGRESS = "verification_progress"
    UNCERTAINTY_REDUCTION = "uncertainty_reduction"
    RECOVERY_PROGRESS = "recovery_progress"
    REPETITION_PENALTY = "repetition_penalty"
    REGRESSION_PENALTY = "regression_penalty"


@dataclass(frozen=True)
class ProgressAssessment:
    classification: ProgressKind
    reason: str
    score: float = 0.0
    relevance: float = 0.0
    confidence: float = 0.0
    contributions: tuple[tuple[ProgressDimension, float], ...] = ()
    evidence_refs: tuple[tuple[str, int], ...] = ()
    established: tuple[str, ...] = ()
    uncertainty: tuple[str, ...] = ()
    repetition: tuple[str, ...] = ()
    regression: tuple[str, ...] = ()
    recovery: str = ""
    receipt_credit: bool = False
    ineffective: bool = False
    action: str = ""
    evidence: str = ""

    @property
    def meaningful(self) -> bool:
        return self.classification in _PROGRESS_KINDS and self.score >= PROGRESS_THRESHOLD

    def storage(self) -> dict:
        return {**asdict(self), "classification": self.classification.value,
                "contributions": [[dimension.value, value] for dimension, value in self.contributions]}


_EXTERNAL = frozenset({"approval_required", "permission_denied", "interrupted", "timeout", "running",
                       "missing_dependency", "prerequisite_failed", "provider_unavailable", "budget_exhausted"})
_RECOVERABLE = frozenset({"invalid_search", "invalid_arguments", "stale_evidence", "stale_patch_source",
                          "patch_context_mismatch", "file_not_found", "missing_dependency", "prerequisite_failed",
                          "timeout", "provider_unavailable"})
_STRUCTURAL_RESULTS = ("symbols", "edges", "relationships", "references", "locations", "source_locations")
_PROGRESS_KINDS = frozenset({
    ProgressKind.MEANINGFUL_PROGRESS, ProgressKind.INVESTIGATION_PROGRESS, ProgressKind.DIAGNOSTIC_PROGRESS,
    ProgressKind.VERIFICATION_PROGRESS, ProgressKind.RECOVERY_PROGRESS,
})


def _positive(kind, reason, dimension, *, strength=1.0, confidence=1.0, relevance=1.0,
              uncertainty=(), receipt_credit=False, evidence=""):
    return ProgressAssessment(
        kind, reason, round(strength * relevance * confidence, 3), relevance, confidence,
        ((dimension, strength),), established=(reason,), uncertainty=uncertainty,
        receipt_credit=receipt_credit, evidence=evidence,
    )


def _ineffective(kind: ProgressKind, reason: str, *, evidence="", repetition=()):
    penalty = ((ProgressDimension.REPETITION_PENALTY, -1.0),) if repetition else ()
    return ProgressAssessment(kind, reason, confidence=1.0, contributions=penalty,
                              repetition=repetition, ineffective=True, evidence=evidence)


def _path(value) -> str:
    if not isinstance(value, str) or len(value) > 260:
        return ""
    try:
        return relative_source(value)
    except ValueError:
        return ""


def _rows(value) -> list[dict]:
    return [row for row in value[:_ROWS_LIMIT] if isinstance(row, dict)] if isinstance(value, list) else []


def _shell_source_request(args: dict, result: dict) -> tuple[str, int, int] | None:
    command = args.get("argv") or args.get("command") or args.get("cmd") or args.get("script")
    if isinstance(command, list):
        tokens = [str(item) for item in command]
    elif isinstance(command, str):
        tokens = command.split()
    else:
        nested = args.get("action") if isinstance(args.get("action"), dict) else {}
        raw = nested.get("commands") or args.get("commands")
        tokens = str(raw[0]).split() if isinstance(raw, list) and raw else []
    if not tokens:
        return None
    executable = tokens[0].rsplit("/", 1)[-1]
    if executable == "git" and len(tokens) >= 2 and tokens[1] in {"diff", "show", "log"}:
        return None
    if executable not in {"cat", "head", "tail", "nl"}:
        return None
    paths = [token for token in tokens[1:] if not token.startswith("-") and "." in token]
    if len(paths) != 1:
        return None
    path = _path(paths[0])
    if not path:
        return None
    start, end = 1, 0
    output = result.get("stdout") or result.get("output") or ""
    if isinstance(output, str) and output:
        end = max(1, len(output.splitlines()))
    return path, start, end


@dataclass
class AdaptiveProgress:
    """Assess settled native receipts. Dispatch, authority and task outcomes belong to their existing owners."""

    cycles: int = 0
    recovery_cycles: int = 0
    recovering: bool = False
    corrections: list[str] = field(default_factory=list)
    witnesses: list[str] = field(default_factory=list)
    displayed_evidence: list[str] = field(default_factory=list)
    versions: dict[str, list[str]] = field(default_factory=dict)
    diagnostic_paths: list[str] = field(default_factory=list)
    relevant_paths: list[str] = field(default_factory=list)
    last_action: str = ""
    binding: str = ""
    epoch: int = 0
    goal_version: str = ""
    ranges: dict[str, list[list[int]]] = field(default_factory=dict)
    edit_sources: dict[str, list[int]] = field(default_factory=dict)
    edit_ranges: dict[str, list[list[int]]] = field(default_factory=dict)
    decision_counts: dict[str, int] = field(default_factory=dict)
    decisions_without_outcome: int = 0
    inspection_streak: int = 0
    duplicate_observations: int = 0
    cross_tool_equivalent_requests: int = 0
    reused_source_lines: int = 0
    recent_source_tools: list[str] = field(default_factory=list)
    failed_attempts: int = 0
    first_actionable_source_at: str = ""
    last_outcome_at: str = ""
    previous_directives: list[str] = field(default_factory=list)
    checks: dict[str, dict] = field(default_factory=dict)
    recent: list[dict] = field(default_factory=list)
    recovery_context: dict = field(default_factory=dict)
    recovery_episode: str = ""
    recovery_attempt: int = 0
    exhausted: bool = False

    @classmethod
    def restore(cls, data: dict, *, binding: str = "") -> "AdaptiveProgress":
        if not isinstance(data, dict) or data.get("version") not in {1, 2}:
            return cls(binding=binding)
        if data["version"] == 2 and (data.get("policy") != SCORING_POLICY
                                      or data.get("binding", "") != binding):
            return cls(binding=binding)
        if data["version"] == 1:
            # The enclosing continuation already binds v1 to its task. Old
            # counters and path anchors lack evidence to force a v2 stop.
            names = ("corrections", "witnesses", "versions")
        else:
            names = tuple(cls.__dataclass_fields__.keys() - {"binding"})
        defaults = cls(binding=binding)
        try:
            progress = cls(binding=binding, **{key: data[key] for key in names if key in data
                                               and type(data[key]) is type(getattr(defaults, key))})
            progress._bound()
            if any(not {"epoch", "signature", "positive", "assessment"} <= row.keys() for row in progress.recent):
                return defaults
        except (AttributeError, TypeError, ValueError):
            return defaults
        return progress

    def checkpoint(self) -> dict:
        self._bound()
        state = {"version": 2, "policy": SCORING_POLICY, **asdict(self)}
        for key in ("ranges", "checks", "versions"):
            history = state[key]
            if len(json.dumps(state, ensure_ascii=False).encode()) <= CHECKPOINT_BYTES:
                break
            for oldest in list(history)[:max(1, len(history) - _RECENT_LIMIT)]:
                del history[oldest]
        return state

    def _bound(self):
        self.corrections = list(self.corrections)[-_HISTORY_LIMIT:]
        self.witnesses = list(self.witnesses)[-_HISTORY_LIMIT:]
        self.displayed_evidence = list(self.displayed_evidence)[-_HISTORY_LIMIT:]
        self.versions = {path: list(versions)[-4:] for path, versions in
                         list(self.versions.items())[-_HISTORY_LIMIT:] if _path(path)}
        self.relevant_paths = self.relevant_paths[-_RECENT_LIMIT:]
        self.diagnostic_paths = self.diagnostic_paths[-_RECENT_LIMIT:]
        self.ranges = {key: spans[-_RECENT_LIMIT:] for key, spans in list(self.ranges.items())[-_HISTORY_LIMIT:]}
        self.edit_sources = dict(list(self.edit_sources.items())[-_RECENT_LIMIT:])
        self.edit_ranges = {path: ranges[-_RECENT_LIMIT:] for path, ranges in self.edit_ranges.items()
                            if path in self.edit_sources}
        self.checks = dict(list(self.checks.items())[-_RECENT_LIMIT:])
        self.recent = self.recent[-_RECENT_LIMIT:]
        self.previous_directives = list(self.previous_directives)[-8:]
        self.recent_source_tools = list(self.recent_source_tools)[-8:]

    def invalidate(self, paths=(), *, goal_changed=False):
        """Clear stall deductions after the host reconciles source or objective drift."""
        self.epoch += 1
        affected = set(paths)
        if goal_changed or not affected or affected.intersection(
                {*self.relevant_paths, *self.diagnostic_paths, *self.edit_sources}):
            self._clear_stall()
            self.recovery_episode = ""
            self.decisions_without_outcome = self.inspection_streak = 0
        self.relevant_paths = [path for path in self.relevant_paths if path not in affected and not goal_changed]
        self.diagnostic_paths = [path for path in self.diagnostic_paths if path not in affected and not goal_changed]
        if goal_changed:
            self.checks.clear()
            self.recovery_context.clear()
            self.edit_sources.clear()
            self.edit_ranges.clear()
        self.displayed_evidence.clear()
        for path in affected:
            self.versions.pop(path, None)
            self.edit_sources.pop(path, None)
            self.edit_ranges.pop(path, None)

    def actionable_source(self, root, *, scope=()) -> bool:
        """Exact observed source remains usable only at the recorded checkout revision."""
        for path, expected in tuple(self.edit_sources.items()):
            in_scope = not scope or "." in scope or any(path == item or path.startswith(item + "/") for item in scope)
            try:
                if in_scope and tuple(expected) == source_revision(root, path):
                    continue
            except (OSError, ValueError, TypeError):
                pass
            del self.edit_sources[path]
            self.edit_ranges.pop(path, None)
        return bool(self.edit_sources)

    def observe_source_context(self, name, result, *, targets) -> bool:
        """Keep versioned exact coverage and report newly located implementation targets."""
        mutations = _rows(result.get("mutations"))
        if any(row.get("status") == "unknown" for row in mutations):
            self.edit_sources.clear()
            self.edit_ranges.clear()
        for row in mutations:
            for path in (row.get("path"), row.get("old_path")):
                self.edit_sources.pop(path, None)
                self.edit_ranges.pop(path, None)
        anchors = {*targets, *self.relevant_paths, *self.diagnostic_paths} - {"", "."}
        target_located = False
        for row in exact_source_rows(name, result):
            stamp = row["source_evidence"]
            path = _path(stamp.get("path"))
            if not path or not any(path == target or path.startswith(target + "/") for target in anchors):
                continue
            revision = list(row["source_revision"])
            if path not in self.edit_sources:
                target_located = target_located or not row.get("reused")
            if self.edit_sources.pop(path, None) != revision:
                self.edit_ranges[path] = []
            self.edit_sources[path] = revision
            spans = self.edit_ranges.setdefault(path, [])
            start, end = stamp.get("start_line") or 0, stamp.get("end_line") or 0
            merged = []
            for first, last in sorted([*spans, [start, end]]):
                if merged and first <= merged[-1][1] + 1:
                    merged[-1][1] = max(merged[-1][1], last)
                else:
                    merged.append([first, last])
            self.edit_ranges[path] = merged[-_RECENT_LIMIT:]
        return target_located

    def advance_engineering(self, observations, max_cycles, *, inspecting, target_located, outcome):
        """Record one settled Coder decision without equating novelty with an engineering outcome."""
        settled = [item for item in observations if item.classification != ProgressKind.EXTERNAL_BLOCKER]
        if not settled and not outcome:
            return None
        dimensions = {dimension for item in settled if item.meaningful for dimension, _ in item.contributions}
        signals = {"settled"}
        if inspecting:
            signals.add("inspection")
        if dimensions.intersection({ProgressDimension.EVIDENCE_NOVELTY, ProgressDimension.UNCERTAINTY_REDUCTION}):
            signals.add("information")
        if target_located:
            signals.add("target_readiness")
        signals.update(outcome)
        for signal in signals:
            self.decision_counts[signal] = self.decision_counts.get(signal, 0) + 1
        if outcome:
            self.decisions_without_outcome = self.inspection_streak = 0
            self.last_outcome_at = str(self.decision_counts.get("settled", 0))
            return self.advance(True, max_cycles, continue_after_recovery=True)
        self.decisions_without_outcome += 1
        self.inspection_streak = self.inspection_streak + 1 if inspecting else 0
        if inspecting and not target_located and "information" not in signals:
            self.duplicate_observations += 1
            tools = [tool for tool in self.recent_source_tools[-4:] if tool]
            if len(set(tools)) > 1 or any(
                    getattr(item, "reason", "") in {"equivalent_repository_evidence", "reused_result",
                                                    "cross_tool_equivalent_source"} for item in settled):
                self.cross_tool_equivalent_requests += 1
        if any(not item.meaningful and item.classification != ProgressKind.EXTERNAL_BLOCKER for item in settled):
            if any(getattr(item, "reason", "") in {"observed_check_diagnostic", "mutation_failed"}
                   or "fail" in str(getattr(item, "reason", "")) for item in settled):
                self.failed_attempts += 1
        if target_located and not self.first_actionable_source_at:
            self.first_actionable_source_at = str(self.decision_counts.get("settled", 0))
        if self.recovering:
            # Keep review cadence bounded regardless of the age of the episode.
            interval = max(1, max_cycles)
            if self.cycles + interval <= self.decisions_without_outcome:
                self.cycles = self.decisions_without_outcome
                self.recovery_cycles += 1
                self.recovery_attempt += 1
                return "replan"
            return None
        self.cycles += 1
        fast_stall = self.cycles >= max_cycles and all(item.ineffective for item in settled)
        retained_target = (
            bool(self.edit_sources)
            and self.inspection_streak >= max(2, max_cycles)
            and all(not item.meaningful for item in settled)
        )
        if fast_stall or retained_target or self.decisions_without_outcome >= 2 * max_cycles:
            self.recovering = True
            self.cycles = self.decisions_without_outcome
            self.recovery_attempt += 1
            return "replan"
        return None

    def _clear_stall(self) -> None:
        self.cycles = self.recovery_cycles = 0
        self.recovering = self.exhausted = False

    def correction_key(self, code: str, selections: list[tuple[str, dict]]) -> str:
        paths = {path for name, args in selections for path in extract_target_paths(name, args)}
        versions = {path: self.versions.get(path, [])[-1:] for path in paths}
        return canonical_digest([code, sorted(action_identity(name, args) for name, args in selections),
                                 versions, self.epoch])

    def _novel(self, identity: str) -> bool:
        if identity in self.witnesses:
            return False
        self.witnesses.append(identity)
        if len(self.witnesses) > _HISTORY_LIMIT:
            del self.witnesses[:-_HISTORY_LIMIT]
        return True

    def already_displayed(self, identity: str) -> bool:
        if identity in self.displayed_evidence:
            return True
        self.displayed_evidence.append(identity)
        del self.displayed_evidence[:-_HISTORY_LIMIT]
        return False

    def _version(self, path, version):
        versions = self.versions.pop(path, [])
        if not versions or versions[-1] != version:
            versions = [*versions[-3:], version]
        self.versions[path] = versions
        if len(self.versions) > _HISTORY_LIMIT:
            self.versions.pop(next(iter(self.versions)))

    def _source_already_covered(self, path, start, end, result) -> bool:
        spans = self.edit_ranges.get(path) or []
        if not spans:
            return False
        if end <= 0:
            return bool(spans)
        return any(left <= start and right >= end for left, right in spans) or bool(result.get("reused"))

    def _range_novel(self, key, start, end):
        spans = self.ranges.pop(key, [])
        if any(left <= start <= end <= right for left, right in spans):
            self.ranges[key] = spans
            return False
        merged = []
        for left, right in sorted([*spans, [start, end]]):
            if merged and left <= merged[-1][1] + 1:
                merged[-1][1] = max(merged[-1][1], right)
            else:
                merged.append([left, right])
        self.ranges[key] = merged[-_RECENT_LIMIT:]
        if len(self.ranges) > _HISTORY_LIMIT:
            self.ranges.pop(next(iter(self.ranges)))
        return True

    def _mutations(self, result, in_scope, has_targets):
        rows = _rows(result.get("mutations"))
        fresh = []
        reverted = []
        for row in rows:
            path, before, after = _path(row.get("path")), row.get("before_sha256"), row.get("after_sha256")
            if not path or row.get("status") == "unknown" or after == "unknown" or before == after:
                continue
            seen = self.versions.get(path, []) or [before or "missing"]
            after = after or "missing"
            current = canonical_digest(["change", path, after])
            # The first known before-version also suppresses rollbacks.
            self._novel(canonical_digest(["change", path, before or "missing"]))
            novel = self._novel(current)
            self._version(path, after)
            self.epoch += 1
            if not has_targets or in_scope(path):
                self._retain_path(self.relevant_paths, path)
                if after in seen or not novel:
                    reverted.append(current)
                elif result.get("ok") is True:
                    fresh.append(current)
        if fresh:
            observation = _positive(ProgressKind.MEANINGFUL_PROGRESS, "relevant_source_changed",
                                    ProgressDimension.IMPLEMENTATION_PROGRESS, strength=0.5,
                                    uncertainty=("needs_current_verification",), receipt_credit=True,
                                    evidence=canonical_digest(fresh))
            return replace(observation, regression=("returned_to_previous_source",)) if reverted else observation
        if reverted:
            return _ineffective(ProgressKind.REPETITIVE_ACTION, "returned_to_previous_source",
                                evidence=canonical_digest(reverted), repetition=("source_revert_or_oscillation",))
        if rows:
            return ProgressAssessment(ProgressKind.INSUFFICIENT_EVIDENCE, "mutation_without_goal_progress",
                                      uncertainty=("mutation_unconfirmed_or_out_of_scope",))
        return None

    @staticmethod
    def _retain_path(paths, path):
        if path in paths:
            paths.remove(path)
        paths.append(path)
        del paths[:-_RECENT_LIMIT]

    def _verification(self, args, result, reason):
        key = (result.get("command_identity") or canonical_digest(check_identity(args))) if args.get("argv") else ""
        if not key or not result.get("verification_progress_digest") or result.get("exit_code") is None:
            return ProgressAssessment(ProgressKind.INSUFFICIENT_EVIDENCE, "check_outcome_unavailable",
                                      uncertainty=("check_incomplete",))
        if result.get("verification_available") is False or result["exit_code"] in {126, 127}:
            return ProgressAssessment(ProgressKind.EXTERNAL_BLOCKER, "check_unavailable",
                                      uncertainty=("check_coverage_unavailable",))

        rows = _rows(result.get("diagnostics"))
        preview = str(result.get("output") or "")[:4000]
        for path in [*(_path(row.get("path")) for row in rows), *(_path(path) for path in _SOURCE_LOCATION.findall(preview))]:
            if path:
                self._retain_path(self.diagnostic_paths, path)
        ids = sorted({row["id"] for row in rows if isinstance(row.get("id"), str)})
        locations = canonical_digest(sorted((path, line, row.get("column") or 0)
                                            for row in rows if (path := _path(row.get("path")))
                                            and type(line := row.get("line")) is int))
        categories = sorted({row["category"] for row in rows if isinstance(row.get("category"), str)})
        fallback = _DIAGNOSTIC_LINE.sub(r"\g<1>#", _DIAGNOSTIC_NOISE.sub("#", preview))
        ids = ids or [canonical_digest(" ".join(fallback.split()))]
        coverage = result.get("failure_coverage") or {}
        previous = self.checks.pop(key, {})
        passed = bool(result.get("passed"))
        source = canonical_digest([result.get("source_versions"), result.get("input_versions")])
        environment = result.get("environment_identity")
        check_inputs = canonical_digest(result.get("input_versions", {}))
        comparable = bool(environment and environment == previous.get("environment")
                          and check_inputs == previous.get("inputs"))
        complete = (comparable and coverage.get("inventory") and
                    coverage["inventory"] == previous.get("inventory")
                    and not result.get("capture_truncated"))
        expected = result.get("expected", args.get("expected", "pass"))
        failed = coverage.get("failed", [])[:128] if not result.get("capture_truncated") else []
        state = {"passed": passed, "source": source, "environment": environment, "inputs": check_inputs,
                 "ids": ids, "inventory": coverage.get("inventory"), "failed": failed,
                 "expected": expected, "locations": locations, "categories": categories}
        self.checks[key] = state
        if len(self.checks) > _RECENT_LIMIT:
            self.checks.pop(next(iter(self.checks)))
        facts = canonical_digest([key, passed, ids if not passed else None, failed])
        known = self._novel(canonical_digest(["check", facts, environment, check_inputs]))
        if comparable and expected == "pass" and not passed and (
            previous.get("passed") is True and (complete or verification_kind(args["argv"]) == "static")
            or complete and set(failed) - set(previous["failed"])
        ):
            return ProgressAssessment(ProgressKind.REGRESSION, "new_check_failures", relevance=1, confidence=1,
                                      contributions=((ProgressDimension.REGRESSION_PENALTY, -1.0),),
                                      regression=("new_check_failures",),
                                      uncertainty=("check_inconsistent_on_observed_sources",)
                                      if previous.get("source") == source else (), evidence=facts)
        if complete and not passed and set(failed) < set(previous["failed"]) and previous.get("source") != source:
            return _positive(ProgressKind.DIAGNOSTIC_PROGRESS, "fewer_comparable_failures",
                             ProgressDimension.DIAGNOSTIC_IMPROVEMENT, receipt_credit=True, evidence=facts)
        if not known:
            observed = _ineffective(ProgressKind.REPETITIVE_ACTION, "known_check_outcome", evidence=facts,
                                    repetition=("equivalent_diagnostic",))
            if previous.get("locations") and previous["locations"] != locations:
                return replace(observed, established=("diagnostic_location_changed",),
                               uncertainty=("failure_identity_unchanged",))
            return observed
        observed_pass = {**result, "argv": args["argv"], "purpose": "acceptance"}
        if passed and expected == "pass" and qualifies_for_completion(observed_pass):
            uncertainty = ()
            if previous and not comparable:
                uncertainty = ("prior_check_incomparable",)
            elif previous and not previous.get("passed") and previous.get("source") == source:
                uncertainty = ("check_inconsistent_on_observed_sources",)
            return _positive(ProgressKind.VERIFICATION_PROGRESS, "observed_check_pass",
                             ProgressDimension.VERIFICATION_PROGRESS,
                             receipt_credit="check_inconsistent_on_observed_sources" not in uncertainty,
                             uncertainty=uncertainty, evidence=facts)
        if not previous or not result.get("command_identity"):
            # A newly established failure (or an expected failure) guides
            # diagnosis. Only trusted measured improvements qualify for renewal.
            return _positive(ProgressKind.DIAGNOSTIC_PROGRESS, "observed_check_diagnostic",
                             ProgressDimension.UNCERTAINTY_REDUCTION, confidence=0.5,
                             uncertainty=("failure_cause_unconfirmed",), evidence=facts)
        known_change = "diagnostic_category_changed" if previous.get("categories") != categories else "check_outcome_changed"
        return ProgressAssessment(ProgressKind.INSUFFICIENT_EVIDENCE, reason or "check_changed_without_comparison",
                                  relevance=1, confidence=0.5, established=(known_change,),
                                  uncertainty=("failure_delta_unconfirmed",), evidence=facts)

    def _evidence(self, name, args, result, goal, targets):
        goal_paths = {_path(path) for path in _SOURCE_LOCATION.findall(goal)} - {""}
        anchors = (targets | goal_paths | set(self.relevant_paths) | set(self.diagnostic_paths)) - {".", ""}
        terms = _engineering_terms(goal)
        goal_folded = goal.casefold()
        query = args.get("query") or args.get("symbol") or ""
        anchored = isinstance(query, str) and bool(query.strip()) and query.strip().casefold() in goal_folded

        def in_scope(path):
            return bool(path) and any(path == target or path.startswith(target + "/") for target in anchors)

        def names_text(value):
            return bool(value) and (value.casefold() in goal_folded or
                                    len(_engineering_terms(value) & terms) >= 2)

        relevant = False
        new = []
        old = []
        for row in _rows(result.get("matches")):
            if not supported_observation(row):
                continue
            path = _path(row.get("file"))
            content = row.get("text")
            if not path or not (in_scope(path) or anchored or isinstance(content, str) and names_text(content)):
                continue
            self._retain_path(self.relevant_paths, path)
            if type(row.get("line")) is not int or not isinstance(content, str) or not content:
                continue
            relevant = True
            match = canonical_digest(["match", path, row["line"], " ".join(content.split())])
            (new if self._novel(match) else old).append(match)

        hybrid = name == "retrieve_repository_evidence"
        for index, row in enumerate(source_rows(result)):
            if index >= _ROWS_LIMIT:
                break
            source = row.get("source_evidence") or {}
            path, version = _path(source.get("path")), source.get("sha256")
            if (not path or not isinstance(version, str) or not version or len(version) > 64
                    or not supported_observation(row) or row.get("reused")
                    or hybrid and row.get("freshness") != "current"):
                continue
            structural = name in {"find_symbols", "call_graph", "navigate_symbol", "repository_map"} or (
                hybrid and row.get("kind") in {"declaration", "reference", "relationship"})
            symbol = str(source.get("symbol") or row.get("qualified_name") or row.get("name") or "")[:240]
            relationship = row.get("relationship") if hybrid else None
            if hybrid and structural:
                row = ({**row, "caller": relationship["source"], "callee": relationship["name"],
                        "kind": relationship["type"], "resolution": "syntactic"} if relationship
                       else {**row, "kind": row.get("declaration_kind", "")})
            relation = tuple(str(row.get(key, ""))[:240] for key in
                             ("caller", "callee", "kind", "relation", "target", "resolution"))
            linked = any(names_text(value) or (anchored and query.casefold() in value.casefold())
                         for value in (symbol, *relation) if value)
            content = row.get("content") or (row.get("preview") if hybrid else None)
            if not structural and isinstance(content, str) and content:
                linked |= len(terms & _engineering_terms(content[:4000])) >= 2
            if hybrid and not structural:
                linked |= anchored and (args.get("mode") == "exact_path" or bool(content and names_text(content)))
            if not (in_scope(path) or linked or name == "read_file" and anchored):
                continue
            relevant = True
            self._retain_path(self.relevant_paths, path)
            self._version(path, version)
            start, end = source.get("start_line"), source.get("end_line")
            if type(start) is int and type(end) is int and 0 < start <= end:
                coverage = canonical_digest([path, version])
                uncovered = (not structural or not any(relation) and not symbol) and self._range_novel(coverage, start, end)
                if isinstance(content, str) and content and not (row.get("truncated") or row.get("model_context_truncated")
                        or result.get("model_context_truncated")) and len(content.splitlines()) == end - start + 1:
                    range_fact = canonical_digest(["source_range", path, start, end, content])
                else:
                    range_fact = canonical_digest(["source_range", path, version, start, end])
                if structural and (any(relation) or symbol):
                    identity = canonical_digest(["relation", path, start, end, symbol, relation,
                                                 "syntactic" if hybrid else result.get("resolution")])
                    fresh = self._novel(identity)
                    if relationship and (target := row.get("target_evidence")):
                        identity = canonical_digest([identity, version, target["path"], target["sha256"],
                                                     relationship["target_symbol"]])
                        fresh = self._novel(identity) or fresh
                elif hybrid and row.get("line_identity"):
                    identity = row["line_identity"]
                    fresh = self._novel(identity) and uncovered
                else:
                    identity = range_fact
                    fresh = uncovered and self._novel(identity)
            else:
                identity = canonical_digest(["source", path, version, symbol, relation])
                fresh = self._novel(identity)
            (new if fresh else old).append(identity)

        selection = search_selection_key(name, args)
        negative = name == "repo_search" and result.get("search_status") == "no_matches"
        if hybrid and result.get("negative_scope_sha256") and result.get("retrieval_status") == "no_matches":
            selection = search_selection_key("repo_search", {**args, "paths": result.get("scope"),
                "regex": args.get("mode") == "regex"})
            negative = True
        if (negative and result.get("ok")
                and not result.get("truncated") and selection and selection[1]
                and (anchored or any(in_scope(path) for path in selection[1]))):
            relevant = True
            selected_args = {**args, "paths": result.get("scope"), "regex": args.get("mode") == "regex"} if hybrid else args
            absence = action_identity("repo_search" if not hybrid or args.get("mode", "text") in {"text", "regex"}
                                      else name, selected_args)
            identity = canonical_digest(["scoped_absence", absence, self.epoch])
            (new if self._novel(identity) else old).append(identity)
            if new:
                outcome = _positive(ProgressKind.INVESTIGATION_PROGRESS, "scoped_search_eliminated_match",
                                    ProgressDimension.UNCERTAINTY_REDUCTION, evidence=identity,
                                    uncertainty=("absence_limited_to_searched_scope",))
                strategy = canonical_digest(["absence_scope", selection[1:4], self.epoch])
                if not self._novel(strategy):
                    return replace(outcome, repetition=("repeated_absence_in_same_scope",))
                return outcome
        if new:
            return _positive(ProgressKind.INVESTIGATION_PROGRESS, "new_relevant_evidence",
                             ProgressDimension.EVIDENCE_NOVELTY, evidence=canonical_digest(sorted(new)))
        if relevant and old:
            return _ineffective(ProgressKind.REPETITIVE_ACTION, "equivalent_repository_evidence",
                                evidence=canonical_digest(sorted(old)), repetition=("equivalent_evidence",))
        if (targets or goal_paths) and (result.get("source_evidence") or result.get("matches")):
            return _ineffective(ProgressKind.NO_NEW_INFORMATION, "no_goal_relevant_evidence")
        return ProgressAssessment(ProgressKind.INSUFFICIENT_EVIDENCE, "evidence_relevance_unresolved",
                                  uncertainty=("evidence_relevance_unresolved",))

    def _operation(self, name, args, result, *, goal, targets, reason):
        if reason in {
            "artifact_scope_mismatch", "retained_context_not_found", "scoped_evidence_required",
        }:
            return _ineffective(ProgressKind.NO_NEW_INFORMATION, reason)
        if reason in _EXTERNAL:
            return ProgressAssessment(ProgressKind.EXTERNAL_BLOCKER, reason, confidence=1.0,
                                      uncertainty=("continuation_depends_on_execution_authority_or_environment",))
        current_retained = name == "context_read_artifact" and result.get("freshness") == "current"
        covered_rows = list(exact_source_rows(name if name != "investigate_repository" else name, result))
        if covered_rows and all(row.get("reused") or row.get("reused_source_lines") for row in covered_rows):
            self.reused_source_lines += sum(int(row.get("reused_source_lines") or 0) for row in covered_rows)
            previous = self.recent_source_tools[-2] if len(self.recent_source_tools) >= 2 else ""
            if previous and previous != name:
                return _ineffective(ProgressKind.REPETITIVE_ACTION, "cross_tool_equivalent_source",
                                    repetition=("cross_tool_equivalent_source",))
        if (result.get("reused") and not current_retained) or reason in {"repeated_search", "unchanged_failed_check"}:
            return _ineffective(ProgressKind.REPETITIVE_ACTION, reason or "reused_result",
                                repetition=("prior_outcome_reused",))
        if name in SHELL_TOOL_NAMES:
            inspected = _shell_source_request(args, result)
            if inspected and self._source_already_covered(inspected[0], inspected[1], inspected[2], result):
                return _ineffective(ProgressKind.REPETITIVE_ACTION, "cross_tool_equivalent_source",
                                    repetition=("cross_tool_equivalent_source",))
        if name == ISOLATED_CHECK_TOOL and result.get("verification_progress_digest"):
            return self._verification(args, result, reason)
        if result.get("inspection_matches") and name in SHELL_TOOL_NAMES:
            assessment = self._evidence("repo_search", {}, {"matches": result["inspection_matches"]}, goal, targets)
            if assessment.ineffective or assessment.reason in {"equivalent_repository_evidence", "reused_result"}:
                return _ineffective(ProgressKind.REPETITIVE_ACTION, "cross_tool_equivalent_source",
                                    evidence=assessment.evidence, repetition=("cross_tool_equivalent_source",))
            previous = self.recent_source_tools[-2] if len(self.recent_source_tools) >= 2 else ""
            if previous in {"repo_search", "repo_batch_search", "batch_search_files"} and not assessment.meaningful:
                return _ineffective(ProgressKind.REPETITIVE_ACTION, "cross_tool_equivalent_source",
                                    evidence=assessment.evidence, repetition=("cross_tool_equivalent_source",))
            return assessment
        goal_paths = {_path(path) for path in _SOURCE_LOCATION.findall(goal)} - {""}
        anchors = targets | goal_paths | set(self.relevant_paths) | set(self.diagnostic_paths)
        if result.get("mutations"):
            return self._mutations(result, lambda path: any(
                path == target or path.startswith(target + "/") for target in anchors if target != "."),
                bool((targets - {"."}) or goal_paths))
        if name in {"repo_batch_search", "batch_search_files", INVESTIGATE}:
            if name == INVESTIGATE:
                requests = _rows(args.get("requests"))
                parts = [(row.get("tool", ""), requests[index] if 0 <= index < len(requests) else {},
                          {**row["result"], "reused": row.get("reused", False) or row["result"].get("reused", False)})
                         for row in _rows(result.get("observations"))
                         if type(index := row.get("index")) is int and isinstance(row.get("result"), dict)]
            else:
                patterns = args.get("patterns")
                results = result.get("results")
                patterns = patterns if isinstance(patterns, list) else []
                results = results[:_ROWS_LIMIT] if isinstance(results, list) else []
                parts = []
                for position, row in enumerate(results):
                    if not isinstance(row, dict):
                        continue
                    index = row.get("index", position)
                    if type(index) is int and 0 <= index < len(patterns) and isinstance(patterns[index], dict):
                        parts.append(("repo_search", patterns[index], row))
            if parts:
                assessments = [self._operation(tool, arguments, output, goal=goal, targets=targets,
                                               reason=(recovery_feedback(tool, output) or ("", ""))[0])
                               for tool, arguments, output in parts]
                return max(assessments, key=lambda item: (item.score, not item.ineffective))
        if name in {"repository_evidence_query", INTEGRATE}:
            rows = [{"source_evidence": source, "name": source.get("symbol")} for record in _rows(result.get("records"))
                    if record.get("freshness") == "current" and record.get("validation") == "supported"
                    and supported_observation(record)
                    for source in _rows(record.get("sources"))][:_ROWS_LIMIT]
            if rows:
                return self._evidence(name, args, {"source_locations": rows}, goal, targets)
        if name in REPOSITORY_EVIDENCE_TOOLS and not result.get("stale") and (result.get("ok") or result.get("files")):
            if not supported_observation(result) and not result.get("files"):
                return ProgressAssessment(ProgressKind.INSUFFICIENT_EVIDENCE, "settled_outcome_unqualified")
            return self._evidence(name, args, result, goal, targets)
        return ProgressAssessment(ProgressKind.INSUFFICIENT_EVIDENCE, reason or "settled_outcome_unqualified",
                                  uncertainty=("goal_impact_unconfirmed",))

    def assess(self, name: str, args: dict, result: dict, *, goal: str, targets: set[str],
               engineering: bool = False) -> ProgressAssessment:
        self.last_action = name
        if name in REPOSITORY_EVIDENCE_TOOLS or name in SHELL_TOOL_NAMES:
            self.recent_source_tools = [*self.recent_source_tools[-7:], name]
        goal_version = canonical_digest(goal)
        if self.goal_version and self.goal_version != goal_version:
            self.invalidate(goal_changed=True)
        self.goal_version = goal_version
        targets = {_path(target) for target in targets} - {""}
        reason, _ = recovery_feedback(name, result) or ("", "")
        observation = self._operation(name, args, result, goal=goal, targets=targets, reason=reason)
        action = action_identity(name, args)
        paths = sorted(path for candidate in extract_target_paths(name, args) if (path := _path(candidate)))
        state = canonical_digest([self.epoch, [(path, self.versions.get(path, [])[-1:]) for path in paths]])
        outcome = observation.evidence or reason
        if not outcome and observation.classification == ProgressKind.INSUFFICIENT_EVIDENCE:
            output = result.get("stdout") or result.get("output")
            if isinstance(output, str) and output:
                outcome = canonical_digest(" ".join(_DIAGNOSTIC_NOISE.sub("#", output[:4000]).split()))
        signature = canonical_digest([action, state, outcome])
        previous = [row for row in self.recent if row["epoch"] == self.epoch]
        positive = observation.classification in _PROGRESS_KINDS
        if (not positive and observation.classification not in {ProgressKind.EXTERNAL_BLOCKER, ProgressKind.REGRESSION}
                and any(row["signature"] == signature for row in previous)):
            observation = _ineffective(ProgressKind.REPETITIVE_ACTION, "equivalent_action_and_state",
                                       evidence=observation.evidence, repetition=("same_action_on_same_state",))
        history = [row["signature"] for row in previous] + [signature]
        cycle = observation.ineffective and any(
            history[-size:] == history[-2 * size:-size]
            and all(not row["positive"] for row in previous[-(size - 1):])
            for size in range(2, len(history) // 2 + 1)
        )
        if cycle:
            observation = replace(observation, repetition=(*observation.repetition, "multi_action_cycle"),
                                  recovery="change_investigation_strategy")

        family = "verification" if name == ISOLATED_CHECK_TOOL else "repository"
        if positive and ((self.recovering and not engineering) or self.recovery_context.get("family") == family):
            observation = replace(observation, classification=ProgressKind.RECOVERY_PROGRESS,
                                  contributions=(*observation.contributions, (ProgressDimension.RECOVERY_PROGRESS, 1.0)),
                                  established=(*observation.established, "useful_work_after_blocker"))
            self.recovery_context.clear()
        elif reason in _RECOVERABLE:
            self.recovery_context = {"reason": reason, "family": family}
        refs = []
        for ref in _rows(result.get("repository_evidence_refs")):
            identity, revision = ref.get("evidence_id"), ref.get("revision")
            if isinstance(identity, str) and identity.startswith("repo_ev_") and len(identity) <= 80 and type(revision) is int:
                refs.append((identity, revision))
        observation = replace(observation, action=action, recovery=observation.recovery or reason,
                              evidence_refs=tuple(refs[:8]))
        self.recent.append({"epoch": self.epoch, "signature": signature, "positive": positive, "tool": name,
                            "assessment": observation.storage()})
        del self.recent[:-_RECENT_LIMIT]
        return observation

    def observe(self, name: str, args: dict, result: dict, *, goal: str, targets: set[str]) -> bool:
        """Compatibility for callers that only need the positive observation predicate."""
        return self.assess(name, args, result, goal=goal, targets=targets).meaningful

    def advance(self, observations: Iterable[ProgressAssessment] | bool, max_cycles: int,
                *, threshold: float = PROGRESS_THRESHOLD, continue_after_recovery: bool = False) -> str | None:
        if isinstance(observations, bool):
            meaningful, ineffective = observations, not observations
        else:
            completed = tuple(observations)
            meaningful = any(item.classification in _PROGRESS_KINDS and item.score >= threshold for item in completed)
            ineffective = bool(completed) and all(item.ineffective for item in completed)
        if meaningful:
            self._clear_stall()
            return None
        if not ineffective:
            self.cycles = self.recovery_cycles = 0
            return None
        self.cycles += 1
        if self.recovering:
            if self.exhausted:
                return None
            self.recovery_cycles += 1
            if self.recovery_cycles >= max_cycles:
                if continue_after_recovery:
                    self.recovery_cycles = 0
                    self.recovery_attempt += 1
                    return "replan"
                self.exhausted = True
                return "exhausted"
            return None
        if self.cycles >= max_cycles:
            self.recovering = True
            self.recovery_attempt += 1
            return "replan"
        return None
