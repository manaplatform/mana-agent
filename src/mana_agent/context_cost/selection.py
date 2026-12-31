"""Bounded context selection for supervised realtime native coding."""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from hashlib import sha256
from time import perf_counter
from typing import Any

from mana_agent.context_cost.compression import engineering_projection
from mana_agent.context_cost.estimator import estimate_value_tokens
from mana_agent.llm.messages import Message
from mana_agent.repository_evidence.observations import source_rows, source_stamps

HISTORICAL_CONTEXT = "mana:historical-conversation"
RETRIEVED_MEMORY = "mana:retrieved-memory"
_OPTIONAL_MESSAGE_IDS = {HISTORICAL_CONTEXT, RETRIEVED_MEMORY}
_WORDS = re.compile(r"[\w./-]+")
_WEIGHTS = {
    "relevance": 4.0, "provenance": 2.0, "freshness": 3.0,
    "dependency": 2.0, "diagnostic": 2.0, "novelty": 2.0,
    "blocker": 2.0, "verification": 2.0, "token_cost": 1.0,
}


def utility_weights(overrides: Mapping[str, float]) -> dict[str, float]:
    if overrides.keys() - _WEIGHTS.keys() or any(
        not math.isfinite(value) or not 0 <= value <= 100 for value in overrides.values()
    ):
        raise ValueError("Context utility weights require known signals and finite values from 0 to 100")
    return _WEIGHTS | dict(overrides)


@dataclass(frozen=True, slots=True)
class ContextSelection:
    messages: list[Message]
    before: int
    after: int
    capacity: int
    protected: int
    retained_optional: int
    reasons: dict[str, int]
    latency_ms: float
    artifact_writes: int = 0
    source_cache_hits: int = 0


@dataclass(slots=True)
class RealtimeCodingContext:
    """Host-owned inputs and the exact view to checkpoint after acceptance."""

    focus: str
    relevant_paths: frozenset[str] = frozenset()
    diagnostic_paths: frozenset[str] = frozenset()
    source_tools: frozenset[str] = frozenset()
    settled_call_ids: frozenset[str] = frozenset()
    retain: Callable[[dict], str] | None = None
    selected: ContextSelection | None = field(default=None, init=False)
    prior_call_ids: frozenset[str] = field(default_factory=frozenset, init=False)
    mandatory_only: bool = False
    retained_source: tuple[dict, ...] = ()
    restore_budget_chars: int = 12_000


@dataclass(slots=True)
class _Group:
    start: int
    messages: list[Message]
    tokens: int
    protected: bool
    observations: tuple[dict, ...] = ()
    identity: tuple = ()
    paths: frozenset[str] = frozenset()
    historical: bool = False
    score: float = 0.0


def _words(text: str) -> set[str]:
    return set(_WORDS.findall(text[:4096].casefold()))


def _read_observations(messages: list[Message]) -> tuple[dict, ...]:
    try:
        rows = tuple(json.loads(message.content) for message in messages[1:])
    except (ValueError, TypeError):
        return ()
    return rows if all(isinstance(row, dict) and (
        row.get("ok") is True or (row.get("stale") and not row.get("permission_required"))
    ) and not any(row.get(key) for key in ("mutations", "action_id", "permission_required", "verification_policy_scope"))
        for row in rows) else ()


def _observation_digest(row: dict) -> str:
    facts = {key: value for key, value in row.items() if key not in {
        "execution", "duration_ms", "retained_detail_identity", "repository_evidence_refs", "cache_hit",
        "artifact_ref", "operation_id", "working_context", "reused", "reused_source_lines", "new_source_lines",
        "reused_source_refs", "source_revalidated",
    }}
    return sha256(json.dumps(facts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _groups(messages, prefix, context, count):
    newest_call = next((i for i in range(len(messages) - 1, -1, -1) if messages[i].tool_calls), -1)
    index = 0
    while index < len(messages):
        message = messages[index]
        end = index + 1
        observations = ()
        protected = index < prefix or message.message_id not in _OPTIONAL_MESSAGE_IDS
        if message.tool_calls:
            pending = {call.id for call in message.tool_calls}
            while pending and end < len(messages):
                pending.discard(messages[end].tool_call_id)
                end += 1
            if (not pending and index >= prefix and index != newest_call
                    and all(call.name in context.source_tools for call in message.tool_calls)
                    and all(part.role == "tool" for part in messages[index + 1:end])):
                observations = _read_observations(messages[index:end])
                protected = not observations
        group_messages = messages[index:end]
        stamps = tuple(sorted({
            tuple(str(stamp.get(key) or "") for key in ("path", "sha256", "start_line", "end_line", "symbol"))
            for observation in observations for row in source_rows(observation) for stamp in source_stamps(row)
            if stamp.get("path") and stamp.get("sha256")
        }))
        paths = frozenset(stamp[0] for stamp in stamps)
        historical = bool(observations) and any(
            observation.get("stale") or observation.get("freshness") == "historical"
            or any(row.get("stale") for row in source_rows(observation)) for observation in observations
        )
        identity = ()
        if stamps:
            identity = (stamps, tuple((call.name, json.dumps(call.args, sort_keys=True, ensure_ascii=False))
                                      for call in message.tool_calls), tuple(map(_observation_digest, observations)))
        yield _Group(index, group_messages, sum(count(part) for part in group_messages),
                     protected, observations, identity, paths, historical)
        index = end


def _score(group: _Group, focus: set[str], context: RealtimeCodingContext, budget: int,
           weights: Mapping[str, float], novelty: float) -> float:
    summary = " ".join(str(message.content)[:1024] for message in group.messages[:4])
    words = _words(summary + " " + " ".join(sorted(group.paths)))
    overlap = len(words & focus) / max(1, len(focus))
    dependency = bool(group.paths & context.relevant_paths)
    diagnostic = bool(group.paths & context.diagnostic_paths)
    signals = {
        "relevance": overlap, "provenance": float(bool(group.identity)),
        "freshness": 0.0 if group.historical else 1.0 if group.identity else 0.5,
        "dependency": float(dependency), "diagnostic": float(diagnostic), "novelty": novelty,
        "blocker": float(any(row.get("error_code") for row in group.observations)),
        "verification": float(diagnostic or dependency),
        "token_cost": -min(1.0, group.tokens / max(1, budget)),
    }
    return sum(weights[name] * value for name, value in signals.items())


def _compact(group: _Group, available: int, context: RealtimeCodingContext, count) -> tuple[list[Message], int, int]:
    if context.retain is None:
        return group.messages, group.tokens, 0
    if not group.observations:
        message = group.messages[0]
        if message.message_id not in _OPTIONAL_MESSAGE_IDS or not isinstance(message.content, str):
            return group.messages, group.tokens, 0
        content = message.content
        excerpt = content[:420] + "\n[…]\n" + content[-220:]
        preview = message.model_copy(update={
            "content": f"{excerpt}\nHistorical context excerpt. Original artifact: sha256:" + "0" * 64,
        })
        if count(preview) >= group.tokens or count(preview) > available:
            return group.messages, group.tokens, 0
        try:
            reference = context.retain({"content": content, "context_kind": message.message_id})
        except OSError:
            return group.messages, group.tokens, 0
        shortened = preview.model_copy(update={
            "content": f"{excerpt}\nHistorical context excerpt. Original artifact: {reference}",
        })
        return [shortened], count(shortened), 1
    projected = [group.messages[0]]
    originals = []
    for message, value in zip(group.messages[1:], group.observations):
        view = engineering_projection(value, focus=context.focus[:500])
        if view != value:
            originals.append((len(projected), value))
            # The reference has fixed length. Persist the original only if the view fits.
            view["artifact_ref"] = "sha256:" + "0" * 64
            message = message.model_copy(update={"content": json.dumps(view, ensure_ascii=False)})
        projected.append(message)
    size = sum(count(message) for message in projected)
    if not originals or size >= group.tokens or size > available:
        return group.messages, group.tokens, 0
    try:
        for position, original in originals:
            view = json.loads(projected[position].content)
            view["artifact_ref"] = context.retain(original)
            projected[position] = projected[position].model_copy(
                update={"content": json.dumps(view, ensure_ascii=False)},
            )
    except OSError:
        return group.messages, group.tokens, 0
    return projected, sum(count(message) for message in projected), len(originals)


def select_context(
    messages: list[Message], *, context: RealtimeCodingContext, prefix: int,
    budget: int, fixed_tokens: int, count: Callable[[Message], int],
    weights: Mapping[str, float], estimated_before: int | None = None,
) -> ContextSelection:
    """Select only host-classified groups, preserving accepted messages and protocol order."""
    started = perf_counter()
    before = estimated_before if estimated_before is not None else fixed_tokens + sum(map(count, messages))
    if before <= budget and not context.mandatory_only:
        view = messages
        restored = 0
        reasons: dict[str, int] = {}
        if context.retained_source:
            from mana_agent.coding.working_context import restore_retained_source

            view, restored = restore_retained_source(
                messages, retained_rows=context.retained_source, focus_paths=tuple(context.relevant_paths),
                budget_chars=context.restore_budget_chars, protected_prefix=prefix,
            )
            if restored:
                reasons["restored_retained_source"] = restored
        after = fixed_tokens + sum(map(count, view))
        if after > budget:
            view, after, restored = messages, before, 0
            reasons.pop("restored_retained_source", None)
        return ContextSelection(view, before, after, budget, 0, 0, reasons,
                                (perf_counter() - started) * 1000, 0, restored)
    groups = list(_groups(messages, prefix, context, count))
    required = [group for group in groups if group.protected]
    protected = sum(group.tokens for group in required)
    available = max(0, budget - fixed_tokens - protected)
    known = {group.identity for group in required if group.identity}
    selected_action = next((group.messages[0].tool_calls for group in reversed(groups)
                            if group.messages[0].tool_calls), ())
    action_terms = " ".join(f"{call.name} {json.dumps(call.args, ensure_ascii=False)}" for call in selected_action[:4])
    focus = _words(context.focus) | _words(action_terms)
    reasons: Counter[str] = Counter()
    ranked = []
    for group in reversed(groups):
        if group.protected:
            continue
        if group.identity and group.identity in known:
            reasons["duplicate_observation"] += 1
            continue
        if group.identity:
            known.add(group.identity)
        if group.historical:
            reasons["superseded_observation"] += 1
            continue
        group.score = _score(group, focus, context, budget, weights, float(bool(group.identity)))
        ranked.append(group)
    selected = {group.start: group.messages for group in required}
    retained_optional = artifact_writes = 0
    for group in sorted(ranked, key=lambda item: (-item.score, -item.start)):
        if context.mandatory_only:
            reasons["confirmed_capacity_retry"] += 1
            continue
        content, size, writes = (group.messages, group.tokens, 0)
        if size > available and available > 0:
            content, size, writes = _compact(group, available, context, count)
        if size > available:
            reasons["utility_budget"] += 1
            continue
        selected[group.start] = content
        retained_optional += 1
        available -= size
        artifact_writes += writes
        if writes:
            reasons["lossless_projection"] += 1
    view = [message for index in sorted(selected) for message in selected[index]]
    restored = 0
    if context.retained_source:
        from mana_agent.coding.working_context import restore_retained_source

        view, restored = restore_retained_source(
            view, retained_rows=context.retained_source, focus_paths=tuple(context.relevant_paths),
            budget_chars=context.restore_budget_chars, protected_prefix=prefix,
        )
        if restored:
            reasons["restored_retained_source"] += restored
    after = fixed_tokens + sum(map(count, view))
    source_cache_hits = sum(bool(row.get("cache_hit") or row.get("reused"))
                            for group in groups for row in group.observations) + restored
    return ContextSelection(view, before, after, budget, len(required), retained_optional,
                            dict(reasons), (perf_counter() - started) * 1000, artifact_writes, source_cache_hits)
