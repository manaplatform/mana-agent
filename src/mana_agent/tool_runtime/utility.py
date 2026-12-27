"""Advisory contextual tool utility. Scoring never grants execution authority."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import math
import os
from typing import Any, Iterable, Literal, Mapping

from mana_agent.tool_runtime.registry import ToolRegistration, tool_key

POLICY = "p0-e3-v1"
MODES = ("disabled", "shadow", "advisory")
UtilityMode = Literal["disabled", "shadow", "advisory"]
_HISTORY_LIMIT = 256
_RECENT_LIMIT = 32
_CANDIDATE_LIMIT = 64
_EWMA_ALPHA = 0.35
_MIN_SAMPLES = 2
_NEUTRAL = 0.5
_SCORE_TIMEOUT_MS = 5.0

# Reference weights. Signals that fail ablation stay at 0.
DEFAULT_WEIGHTS = {
    "information_gain": 0.22,
    "task_progress": 0.18,
    "goal_relevance": 0.16,
    "reliability": 0.10,
    "diagnostic_value": 0.10,
    "execution_cost": 0.08,
    "context_cost": 0.06,
    "redundancy": 0.12,
    "operational_risk": 0.04,
}

_SEARCH_TOOLS = frozenset({
    "repo_search", "repo_batch_search", "batch_search_files", "list_files",
    "retrieve_repository_evidence", "find_symbols", "call_graph", "navigate_symbol",
    "repository_map", "read_symbol",
})
_READ_TOOLS = frozenset({"read_file", "repo_batch_read", "batch_read_files", "read_symbol"})
_WRITE_TOOLS = frozenset({"apply_patch", "apply_patch_batch", "batch_apply_patches", "write_file", "edit_file"})
_VERIFY_TOOLS = frozenset({"verify_coding_change", "run_command", "run_script_once", "shell"})
_LEXICAL_SEARCH = frozenset({"repo_search", "repo_batch_search", "batch_search_files"})
_HYBRID_SEARCH = frozenset({"retrieve_repository_evidence"})
_SYMBOL_TOOLS = frozenset({"find_symbols", "call_graph", "navigate_symbol", "read_symbol", "repository_map"})

# Outcomes that are not evidence of tool unreliability.
_NON_RELIABILITY = frozenset({
    "permission_denied", "approval_required", "interrupted", "no_matches", "repeated_search",
    "test_failed", "verification_failed", "compilation_failed", "unchanged_failed_check",
    "stale_evidence", "invalid_search", "invalid_arguments",
})
_UNRELIABLE = frozenset({
    "timeout", "missing_dependency", "provider_unavailable", "operation_failed", "unsupported_operation",
})


def resolve_utility_mode(value: str | None = None) -> UtilityMode:
    raw = (value if value is not None else os.environ.get("MANA_TOOL_UTILITY_MODE", "")).strip().lower()
    if raw in MODES:
        return raw  # type: ignore[return-value]
    if raw:
        return "disabled"
    try:
        from mana_agent.config.user_config import get_setting

        configured = get_setting("coding_engine", {}) or {}
        internal = configured.get("internal") if isinstance(configured, dict) else {}
        mode = str((internal or {}).get("tool_utility_mode") or "shadow").strip().lower()
        return mode if mode in MODES else "shadow"  # type: ignore[return-value]
    except Exception:
        return "shadow"


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _clip(value: float | None, default: float = _NEUTRAL) -> float:
    number = _finite(value)
    if number is None:
        return default
    return 0.0 if number < 0 else 1.0 if number > 1 else number


def _ewma(previous: float | None, sample: float, alpha: float = _EWMA_ALPHA) -> float:
    return sample if previous is None else (alpha * sample) + ((1 - alpha) * previous)


@dataclass(frozen=True)
class Signal:
    name: str
    value: float | None
    support: int = 0
    uncertainty: str = ""

    def resolved(self) -> float:
        return _NEUTRAL if self.value is None else _clip(self.value)


@dataclass
class ToolObservation:
    tool: str
    outcome: str
    duration_ms: float | None = None
    output_bytes: int | None = None
    useful: bool | None = None
    progress: str = ""
    redundancy: str = ""
    query: str = ""
    path: str = ""
    cached: bool = False


@dataclass
class ObservationStore:
    """Bounded assignment-local outcome summary. Isolated by task/workspace binding."""

    binding: str = ""
    epoch: int = 0
    recent: list[dict[str, Any]] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)
    latency_ms: dict[str, float] = field(default_factory=dict)
    context_bytes: dict[str, float] = field(default_factory=dict)
    samples: dict[str, int] = field(default_factory=dict)
    reliability: dict[str, float] = field(default_factory=dict)
    reliability_samples: dict[str, int] = field(default_factory=dict)
    repetitions: dict[str, int] = field(default_factory=dict)
    last_queries: dict[str, str] = field(default_factory=dict)
    last_paths: dict[str, str] = field(default_factory=dict)
    last_outcome: str = ""
    last_tool: str = ""
    last_redundancy: str = ""
    mutated: bool = False
    policy: str = POLICY

    def checkpoint(self) -> dict[str, Any]:
        self._bound()
        return {"version": 1, "policy": self.policy, **asdict(self)}

    @classmethod
    def restore(cls, data: dict[str, Any] | None, *, binding: str = "") -> "ObservationStore":
        store = cls(binding=binding)
        if not isinstance(data, dict) or data.get("version") != 1 or data.get("policy") != POLICY:
            return store
        if data.get("binding", "") != binding:
            return store
        try:
            restored = cls(binding=binding, **{
                key: data[key] for key in cls.__dataclass_fields__ if key in data and key != "binding"
            })
            restored._bound()
            return restored
        except (TypeError, ValueError):
            return store

    def reset(self, *, mutated: bool = False) -> None:
        self.epoch += 1
        self.mutated = mutated
        self.last_redundancy = ""
        if mutated:
            self.repetitions.clear()
            self.last_queries.clear()
            self.last_paths.clear()

    def observe(self, observation: ToolObservation) -> None:
        name = tool_key(observation.tool)
        row = {
            "tool": name, "outcome": observation.outcome, "useful": observation.useful,
            "progress": observation.progress, "redundancy": observation.redundancy,
            "cached": observation.cached, "epoch": self.epoch,
        }
        self.recent.append(row)
        self.history.append(row)
        self.last_tool = name
        self.last_outcome = observation.outcome
        self.last_redundancy = observation.redundancy
        if observation.query:
            self.last_queries[name] = observation.query[:200]
        if observation.path:
            self.last_paths[name] = observation.path[:260]
        identity = f"{name}:{observation.query}:{observation.path}"
        self.repetitions[identity] = self.repetitions.get(identity, 0) + 1
        if observation.duration_ms is not None and (latency := _finite(observation.duration_ms)) is not None:
            self.latency_ms[name] = _ewma(self.latency_ms.get(name), max(0.0, latency))
            self.samples[name] = self.samples.get(name, 0) + 1
        if observation.output_bytes is not None and observation.output_bytes >= 0:
            self.context_bytes[name] = _ewma(self.context_bytes.get(name), float(observation.output_bytes))
        if observation.outcome not in _NON_RELIABILITY:
            success = 0.0 if observation.outcome in _UNRELIABLE else 1.0
            self.reliability[name] = _ewma(self.reliability.get(name), success)
            self.reliability_samples[name] = self.reliability_samples.get(name, 0) + 1
        if observation.progress in {"MEANINGFUL_PROGRESS", "VERIFICATION_PROGRESS"}:
            self.mutated = observation.progress == "MEANINGFUL_PROGRESS" or self.mutated
        self._bound()

    def annotate_last(self, *, progress: str = "", useful: bool | None = None, redundancy: str = "") -> None:
        if not self.recent:
            return
        row = dict(self.recent[-1])
        if progress:
            row["progress"] = progress
        if useful is not None:
            row["useful"] = useful
        if redundancy:
            row["redundancy"] = redundancy
            self.last_redundancy = redundancy
        self.recent[-1] = row
        if self.history:
            self.history[-1] = row

    def _bound(self) -> None:
        self.recent = self.recent[-_RECENT_LIMIT:]
        self.history = self.history[-_HISTORY_LIMIT:]
        for mapping in (self.latency_ms, self.context_bytes, self.samples, self.reliability,
                        self.reliability_samples, self.repetitions, self.last_queries, self.last_paths):
            if len(mapping) > _HISTORY_LIMIT:
                for key in list(mapping)[:-_HISTORY_LIMIT]:
                    del mapping[key]


@dataclass(frozen=True)
class DecisionContext:
    goal: str = ""
    eligible: tuple[str, ...] = ()
    registrations: Mapping[str, ToolRegistration] = field(default_factory=dict)
    relevant_paths: tuple[str, ...] = ()
    diagnostic_paths: tuple[str, ...] = ()
    changed_files: tuple[str, ...] = ()
    known_symbols: tuple[str, ...] = ()
    last_check_passed: bool | None = None
    language_server_available: bool = False
    workspace_mutated: bool = False
    recovering: bool = False
    arguments: Mapping[str, Any] = field(default_factory=dict)
    selected_tool: str = ""
    observations: ObservationStore | None = None
    progress_reason: str = ""
    last_progress: str = ""
    verification_incomplete: bool = False
    verification_risk: str = ""
    actionable_source: bool | None = None


@dataclass(frozen=True)
class ToolScore:
    tool: str
    utility: float
    eligible: bool
    action_level: bool
    signals: dict[str, float | None]
    missing: tuple[str, ...]
    uncertainty: tuple[str, ...]
    redundancy: str = ""


@dataclass(frozen=True)
class UtilityDecision:
    policy: str
    mode: UtilityMode
    scores: tuple[ToolScore, ...]
    recommended: str = ""
    alternatives: tuple[str, ...] = ()
    hint: str = ""
    missing_signals: tuple[str, ...] = ()
    overhead_ms: float = 0.0
    failed: bool = False

    def ranking(self) -> tuple[str, ...]:
        return tuple(item.tool for item in self.scores if item.eligible)


def _goal_terms(goal: str) -> set[str]:
    words = {part.casefold() for part in goal.replace("/", " ").replace("_", " ").split() if len(part) >= 3}
    return words


def _known_path(context: DecisionContext) -> str:
    args = context.arguments or {}
    path = str(args.get("path") or "")
    if path:
        return path
    if context.relevant_paths:
        return context.relevant_paths[-1]
    if context.diagnostic_paths:
        return context.diagnostic_paths[-1]
    if context.changed_files:
        return context.changed_files[-1]
    return ""


def _query_of(arguments: Mapping[str, Any] | None) -> str:
    if not arguments:
        return ""
    return str(arguments.get("query") or arguments.get("symbol") or arguments.get("path") or "")[:200]


def _registration(context: DecisionContext, name: str) -> ToolRegistration | None:
    key = tool_key(name)
    item = context.registrations.get(key) or context.registrations.get(name)
    return item


def _goal_wants_relations(goal: str) -> bool:
    text = goal.casefold()
    return any(token in text for token in ("caller", "callers", "reference", "references", "ambiguous"))


def _information_gain(name: str, context: DecisionContext) -> Signal:
    known = _known_path(context)
    last = context.observations.last_outcome if context.observations else ""
    last_tool = context.observations.last_tool if context.observations else ""
    mutated = context.workspace_mutated or bool(context.changed_files)
    if name in _READ_TOOLS and known:
        return Signal("information_gain", 0.95 if mutated or context.last_check_passed is False else 0.9, support=1)
    if name in _READ_TOOLS and not known:
        return Signal("information_gain", 0.25, support=0, uncertainty="path_unknown")
    if name in _LEXICAL_SEARCH:
        if last_tool in _LEXICAL_SEARCH and last in {"no_matches", "repeated_search", "missing_dependency"}:
            return Signal("information_gain", 0.2, support=1)
        if known:
            return Signal("information_gain", 0.3, support=1)
        if last in {"no_matches", "repeated_search"}:
            return Signal("information_gain", 0.45, support=1)
        return Signal("information_gain", 0.82, support=1)
    if name in _HYBRID_SEARCH:
        if last_tool in _LEXICAL_SEARCH and last in {"success", "matches"} and known:
            return Signal("information_gain", 0.25, support=1)
        if last in {"no_matches", "repeated_search", "missing_dependency"}:
            return Signal("information_gain", 0.88, support=1)
        if known:
            return Signal("information_gain", 0.35, support=1)
        return Signal("information_gain", 0.72, support=0, uncertainty="location_unknown")
    if name in _SYMBOL_TOOLS:
        if not context.language_server_available and name == "navigate_symbol":
            return Signal("information_gain", 0.25, support=1, uncertainty="language_server_unavailable")
        if context.known_symbols or _goal_wants_relations(context.goal):
            return Signal("information_gain", 0.92, support=1)
        if known:
            return Signal("information_gain", 0.55, support=1)
        return Signal("information_gain", 0.7, support=0)
    if name in _WRITE_TOOLS:
        if context.actionable_source is not None:
            return Signal("information_gain", 0.85 if context.actionable_source else 0.3,
                          support=int(context.actionable_source))
        sufficient = bool(context.relevant_paths) and context.last_check_passed is not False
        if context.last_check_passed is False and context.relevant_paths:
            return Signal("information_gain", 0.75, support=1)
        return Signal("information_gain", 0.7 if sufficient else 0.3, support=1 if sufficient else 0)
    if name in _VERIFY_TOOLS or name == "verify_coding_change":
        if mutated:
            return Signal("information_gain", 0.95, support=1)
        if context.last_check_passed is False:
            return Signal("information_gain", 0.45, support=1)
        return Signal("information_gain", 0.4, support=0)
    return Signal("information_gain", None, uncertainty="unknown_tool")


def _task_progress(name: str, context: DecisionContext) -> Signal:
    mutated = context.workspace_mutated or bool(context.changed_files)
    if name in _VERIFY_TOOLS or name == "verify_coding_change":
        if mutated and context.last_check_passed is not True:
            return Signal("task_progress", 0.95, support=1)
        if context.last_check_passed is False and not mutated:
            return Signal("task_progress", 0.25, support=1)
        if context.last_check_passed is False:
            return Signal("task_progress", 0.4, support=1)
        return Signal("task_progress", 0.45, support=0)
    if name in _WRITE_TOOLS:
        if context.actionable_source is True:
            return Signal("task_progress", 0.92, support=1)
        if context.actionable_source is False:
            return Signal("task_progress", 0.35, support=0, uncertainty="implementation_evidence_incomplete")
        if context.last_check_passed is False and context.relevant_paths:
            return Signal("task_progress", 0.8, support=1)
        if context.relevant_paths and context.last_check_passed is not False:
            return Signal("task_progress", 0.8, support=1)
        return Signal("task_progress", 0.35, support=0, uncertainty="implementation_evidence_incomplete")
    if context.last_progress in {"REPETITIVE_ACTION", "NO_NEW_INFORMATION"} and name == (
            context.observations.last_tool if context.observations else ""):
        return Signal("task_progress", 0.2, support=1)
    if name in _SEARCH_TOOLS or name in _READ_TOOLS:
        if context.actionable_source:
            return Signal("task_progress", 0.25, support=1)
        return Signal("task_progress", 0.6, support=1)
    return Signal("task_progress", None, uncertainty="unknown_tool")


def _goal_relevance(name: str, context: DecisionContext, registration: ToolRegistration | None) -> Signal:
    terms = _goal_terms(context.goal)
    category = (registration.category if registration else "") or ""
    capability = (registration.capability if registration else "") or ""
    haystack = f"{name} {category} {capability} {registration.description if registration else ''}".casefold()
    overlap = sum(1 for term in terms if term in haystack)
    if name in _VERIFY_TOOLS and any(term in terms for term in ("test", "verify", "fail", "check")):
        return Signal("goal_relevance", 0.9, support=1)
    if name in _WRITE_TOOLS and any(term in terms for term in ("fix", "implement", "patch", "change", "update")):
        return Signal("goal_relevance", 0.85, support=1)
    if name in _SEARCH_TOOLS and any(term in terms for term in ("find", "search", "locate", "where")):
        return Signal("goal_relevance", 0.85, support=1)
    if overlap:
        return Signal("goal_relevance", min(1.0, 0.5 + 0.1 * overlap), support=overlap)
    if registration is None:
        return Signal("goal_relevance", None, uncertainty="unregistered_tool")
    return Signal("goal_relevance", 0.5, support=0, uncertainty="goal_overlap_unconfirmed")


def _reliability(name: str, context: DecisionContext) -> Signal:
    store = context.observations
    if store is None:
        return Signal("reliability", None, uncertainty="no_observations")
    samples = store.reliability_samples.get(name, 0)
    if samples < _MIN_SAMPLES:
        return Signal("reliability", None, support=samples, uncertainty="insufficient_samples")
    return Signal("reliability", store.reliability.get(name, _NEUTRAL), support=samples)


def _diagnostic_value(name: str, context: DecisionContext) -> Signal:
    if context.last_check_passed is False or context.diagnostic_paths:
        if name in _READ_TOOLS:
            return Signal("diagnostic_value", 0.95, support=1)
        if name in _WRITE_TOOLS:
            return Signal("diagnostic_value", 0.7, support=1)
        if (name in _VERIFY_TOOLS or name == "verify_coding_change") and not (
                context.workspace_mutated or context.changed_files):
            return Signal("diagnostic_value", 0.35, support=1)
        if name in _SEARCH_TOOLS:
            return Signal("diagnostic_value", 0.55, support=1)
    if context.recovering:
        return Signal("diagnostic_value", 0.6, support=1)
    if context.verification_incomplete and (name in _VERIFY_TOOLS or name == "verify_coding_change"):
        return Signal("diagnostic_value", 0.72, support=1)
    return Signal("diagnostic_value", 0.4, support=0)


def _execution_cost(name: str, context: DecisionContext, registration: ToolRegistration | None) -> Signal:
    store = context.observations
    if store and store.samples.get(name, 0) >= 1 and name in store.latency_ms:
        # Normalize against a 250 ms reference; clip so one slow call cannot dominate.
        return Signal("execution_cost", _clip(store.latency_ms[name] / 250.0), support=store.samples[name])
    cost_class = registration.cost_class if registration else "unknown"
    priors = {"cheap": 0.2, "moderate": 0.5, "expensive": 0.8}
    if cost_class in priors:
        return Signal("execution_cost", priors[cost_class], support=0, uncertainty="configured_prior")
    return Signal("execution_cost", None, uncertainty="cost_unknown")


def _context_cost(name: str, context: DecisionContext, registration: ToolRegistration | None) -> Signal:
    store = context.observations
    if store and name in store.context_bytes:
        return Signal("context_cost", _clip(store.context_bytes[name] / 8000.0), support=store.samples.get(name, 1))
    if registration and registration.output_kind == "candidates":
        return Signal("context_cost", 0.55, support=0, uncertainty="configured_output_kind")
    if registration and registration.output_kind in {"matches", "listing"}:
        return Signal("context_cost", 0.3, support=0, uncertainty="configured_output_kind")
    return Signal("context_cost", None, uncertainty="context_cost_unknown")


def _redundancy(name: str, context: DecisionContext) -> tuple[Signal, str]:
    store = context.observations
    query = _query_of(context.arguments)
    path = str((context.arguments or {}).get("path") or "")
    mutated = context.workspace_mutated or bool(context.changed_files)
    if store is None:
        return Signal("redundancy", 0.0, support=0), ""
    if mutated and name in _VERIFY_TOOLS:
        return Signal("redundancy", 0.0, support=1), "verification_after_mutation"
    if name in _READ_TOOLS and (path or _known_path(context)):
        return Signal("redundancy", 0.05, support=1), "unread_range"
    identity = f"{name}:{query}:{path}"
    repeats = store.repetitions.get(identity, 0)
    if repeats and not mutated:
        return Signal("redundancy", min(1.0, 0.4 + 0.2 * repeats), support=repeats), "identical_request"
    last_tool = store.last_tool
    last_query = store.last_queries.get(last_tool, "")
    if not mutated and last_tool in _LEXICAL_SEARCH and name in _LEXICAL_SEARCH and store.last_outcome in {
            "no_matches", "repeated_search", "missing_dependency", "success"}:
        return Signal("redundancy", 0.75, support=1), "repeated_search"
    if (not mutated and last_tool in (_LEXICAL_SEARCH | _HYBRID_SEARCH) and name in (_LEXICAL_SEARCH | _HYBRID_SEARCH)
            and name != last_tool and store.last_outcome in {"success", "matches"} and _known_path(context)):
        return Signal("redundancy", 0.8, support=1), "cross_tool_equivalent_search"
    if (not mutated and query and last_query and query.casefold() == last_query.casefold()
            and {name, last_tool} <= (_LEXICAL_SEARCH | _HYBRID_SEARCH) and name != last_tool):
        return Signal("redundancy", 0.7, support=1), "cross_tool_equivalent_search"
    if store.last_redundancy:
        return Signal("redundancy", 0.3, support=1), store.last_redundancy
    return Signal("redundancy", 0.0, support=0), ""


def _operational_risk(registration: ToolRegistration | None) -> Signal:
    if registration is None:
        return Signal("operational_risk", None, uncertainty="unregistered_tool")
    risk = {"read_only": 0.1, "mutation": 0.45, "command": 0.55, "external": 0.7, "unknown": 0.5}
    return Signal("operational_risk", risk.get(registration.effect, 0.5), support=1)


def _combine(signals: dict[str, Signal], weights: Mapping[str, float]) -> tuple[float, tuple[str, ...]]:
    missing = tuple(name for name, signal in signals.items() if signal.value is None)
    positive = (
        weights.get("information_gain", 0) * signals["information_gain"].resolved()
        + weights.get("task_progress", 0) * signals["task_progress"].resolved()
        + weights.get("goal_relevance", 0) * signals["goal_relevance"].resolved()
        + weights.get("reliability", 0) * signals["reliability"].resolved()
        + weights.get("diagnostic_value", 0) * signals["diagnostic_value"].resolved()
    )
    negative = (
        weights.get("execution_cost", 0) * signals["execution_cost"].resolved()
        + weights.get("context_cost", 0) * signals["context_cost"].resolved()
        + weights.get("redundancy", 0) * signals["redundancy"].resolved()
        + weights.get("operational_risk", 0) * signals["operational_risk"].resolved()
    )
    total_weight = sum(abs(value) for value in weights.values()) or 1.0
    utility = _clip((positive - negative) / total_weight + 0.5)
    return utility, missing


def score_tool(name: str, context: DecisionContext, *, weights: Mapping[str, float] | None = None,
               enabled: Iterable[str] | None = None) -> ToolScore:
    key = tool_key(name)
    eligible = (not context.eligible) or key in {tool_key(item) for item in context.eligible} or name in context.eligible
    registration = _registration(context, key)
    active = dict(DEFAULT_WEIGHTS if weights is None else weights)
    if enabled is not None:
        allowed = set(enabled)
        active = {signal: (value if signal in allowed else 0.0) for signal, value in active.items()}
    redundancy_signal, redundancy = _redundancy(key, context)
    signals = {
        "information_gain": _information_gain(key, context),
        "task_progress": _task_progress(key, context),
        "goal_relevance": _goal_relevance(key, context, registration),
        "reliability": _reliability(key, context),
        "diagnostic_value": _diagnostic_value(key, context),
        "execution_cost": _execution_cost(key, context, registration),
        "context_cost": _context_cost(key, context, registration),
        "redundancy": redundancy_signal,
        "operational_risk": _operational_risk(registration),
    }
    # Necessary verification is not penalized merely for cost.
    if key in _VERIFY_TOOLS or key == "verify_coding_change":
        if context.workspace_mutated or context.last_check_passed is False or context.changed_files:
            active["execution_cost"] = 0.0
            active["context_cost"] = 0.0
    utility, missing = _combine(signals, active)
    if not eligible:
        utility = 0.0
    uncertainty = tuple(signal.uncertainty for signal in signals.values() if signal.uncertainty)
    return ToolScore(
        tool=key, utility=round(utility, 6), eligible=eligible,
        action_level=bool(context.arguments),
        signals={name: signal.value for name, signal in signals.items()},
        missing=missing, uncertainty=uncertainty, redundancy=redundancy,
    )


def _recommend(scores: tuple[ToolScore, ...], context: DecisionContext) -> tuple[str, tuple[str, ...], str]:
    eligible = [item for item in scores if item.eligible]
    if not eligible:
        return "", (), ""
    ranked = sorted(eligible, key=lambda item: (-item.utility, item.tool))
    top = ranked[0]
    alternatives = tuple(item.tool for item in ranked[1:3])
    store = context.observations
    reasons = []
    if store and store.last_redundancy in {"identical_request", "cross_tool_equivalent_search"}:
        reasons.append("The previous observation looks equivalent to an earlier result.")
    if store and store.last_outcome in {"no_matches", "repeated_search"}:
        reasons.append("The last search returned no useful matches; a refined query, scoped read, or ranked retrieval may help.")
    if store and store.last_outcome in {"missing_dependency", "timeout"} and not context.language_server_available:
        reasons.append("A structural backend was unavailable; lexical search or a scoped read remains available.")
    if context.last_check_passed is False:
        reasons.append("The latest check failed; inspect the diagnostic or repair the affected source.")
    if (context.workspace_mutated or context.changed_files) and context.last_check_passed is not True:
        reasons.append("Source changed; a focused check or fresh read of the mutated path may be useful.")
    if _known_path(context) and top.tool in _READ_TOOLS:
        reasons.append("A relevant path is already known.")
    if not reasons:
        return top.tool, alternatives, ""
    hint = " ".join(reasons[:2])
    if alternatives:
        hint += f" Eligible alternatives include {', '.join(alternatives)}."
    hint += " You may select any authorized tool."
    return top.tool, alternatives, hint[:400]


def score_tools(context: DecisionContext, *, mode: UtilityMode | None = None,
                weights: Mapping[str, float] | None = None, enabled: Iterable[str] | None = None,
                baseline: str = "full") -> UtilityDecision:
    import time

    started = time.perf_counter()
    resolved_mode: UtilityMode = mode or "shadow"
    if resolved_mode == "disabled":
        return UtilityDecision(POLICY, "disabled", (), overhead_ms=0.0)
    try:
        names = [tool_key(name) for name in (context.eligible or tuple(context.registrations))]
        names = list(dict.fromkeys(names))[:_CANDIDATE_LIMIT]
        if baseline == "unscored":
            scores = tuple(ToolScore(name, 0.0, True, False, {}, (), ()) for name in names)
        elif baseline == "eligibility":
            scores = tuple(ToolScore(name, 1.0 if name in names else 0.0, True, False, {}, (), ()) for name in names)
        else:
            active = weights
            if baseline == "relevance":
                active = {**DEFAULT_WEIGHTS, "information_gain": 0.0, "task_progress": 0.0, "reliability": 0.0,
                          "diagnostic_value": 0.0, "execution_cost": 0.0, "context_cost": 0.0, "redundancy": 0.0}
            elif baseline == "relevance_progress":
                active = {**DEFAULT_WEIGHTS, "reliability": 0.0, "execution_cost": 0.0, "context_cost": 0.0}
            scores = tuple(score_tool(name, context, weights=active, enabled=enabled) for name in names)
            scores = tuple(sorted(scores, key=lambda item: (-item.utility, item.tool)))
        recommended, alternatives, hint = ("", (), "")
        if baseline != "unscored":
            recommended, alternatives, hint = _recommend(scores, context)
        if resolved_mode != "advisory":
            hint = ""
        missing = tuple(sorted({signal for item in scores for signal in item.missing}))
        overhead = (time.perf_counter() - started) * 1000
        return UtilityDecision(POLICY, resolved_mode, scores, recommended, alternatives, hint, missing, overhead)
    except Exception:
        overhead = (time.perf_counter() - started) * 1000
        return UtilityDecision(POLICY, resolved_mode, (), failed=True, overhead_ms=overhead)


def observation_from_receipt(name: str, arguments: Mapping[str, Any] | None, result: Mapping[str, Any],
                             *, progress: str = "", redundancy: str = "", useful: bool | None = None) -> ToolObservation:
    from mana_agent.coding.adaptive_progress import recovery_feedback

    feedback = recovery_feedback(name, dict(result))
    outcome = feedback[0] if feedback else ("success" if result.get("ok", True) else "operation_failed")
    if result.get("search_status") == "no_matches":
        outcome = "no_matches"
    duration = _finite(result.get("duration_ms") or (result.get("execution") or {}).get("duration_ms"))
    encoded = result.get("content") or result.get("output") or result.get("stdout") or ""
    output_bytes = len(encoded.encode()) if isinstance(encoded, str) else None
    if output_bytes is None and isinstance(result.get("matches"), list):
        output_bytes = len(str(result.get("matches")).encode())
    if output_bytes is None and isinstance(result.get("candidates"), list):
        output_bytes = len(str(result.get("candidates")).encode())
    return ToolObservation(
        tool=name, outcome=outcome, duration_ms=duration, output_bytes=output_bytes, useful=useful,
        progress=progress, redundancy=redundancy, query=_query_of(arguments),
        path=str((arguments or {}).get("path") or ""), cached=bool(result.get("cache_hit") or result.get("reused")),
    )
