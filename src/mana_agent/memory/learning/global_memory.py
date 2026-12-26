"""Central authority for the Global Self-Learning Memory System."""

from __future__ import annotations

import logging
import re
import uuid
from pathlib import Path
from typing import Any

from mana_agent.evals.ids import stable_hash
from mana_agent.memory.freshness import WorkspaceFreshness, age_days, score, terms
from mana_agent.memory.learning.engine import MemoryLearningEngine
from mana_agent.memory.learning.models import (
    LearningCategory,
    LearningHistoryEntry,
    LearningMemory,
    LearningScope,
    LearningStatus,
    utc_now,
)
from mana_agent.memory.learning.store import LearningMemoryStore

logger = logging.getLogger(__name__)

# Patterns for scrubbing credentials before memory persistence
SECRET_PATTERNS = [
    re.compile(r"(Bearer\s+)[A-Za-z0-9_\-\.]{10,}", re.IGNORECASE),
    re.compile(r"((?:api[_-]?key|token|secret|password|passwd|client[_-]?secret)\s*[:=]\s*['\"]?)[A-Za-z0-9_\-\.]{8,}(['\"]?)", re.IGNORECASE),
    re.compile(r"(https?://[^:/@\s]+:)[^@\s/]+(@)", re.IGNORECASE),
]


def redact_secrets(text: str) -> str:
    if not text:
        return ""
    redacted = text
    for pattern in SECRET_PATTERNS:
        redacted = pattern.sub(r"\1[REDACTED]\2" if r"\2" in pattern.pattern else r"\1[REDACTED]", redacted)
    return redacted


class GlobalMemory:
    """Central authority for learned mistakes, corrections, and reusable execution knowledge."""

    def __init__(
        self,
        store: LearningMemoryStore | None = None,
        engine: MemoryLearningEngine | None = None,
        *,
        default_project_id: str | None = None,
        default_environment_fingerprint: str | None = None,
    ) -> None:
        self.store = store or LearningMemoryStore()
        self.engine = engine or MemoryLearningEngine()
        self.default_project_id = default_project_id
        self.default_environment_fingerprint = default_environment_fingerprint

    def record_failure(
        self,
        *,
        attempted_action: str,
        error: str,
        category: LearningCategory | str = LearningCategory.GENERAL,
        context: str = "",
        scope: LearningScope | str = LearningScope.PROJECT,
        execution_id: str = "",
        project_id: str | None = None,
        environment_fingerprint: str | None = None,
        evidence_references: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> LearningMemory | None:
        """Record an observed execution failure. If it represents a real mistake, create or update a learning record."""
        try:
            clean_action = redact_secrets(attempted_action).strip()
            clean_error = redact_secrets(error).strip()
            clean_context = redact_secrets(context).strip()
            cat = category if isinstance(category, LearningCategory) else LearningCategory(str(category).upper())

            analysis = self.engine.analyze_mistake(
                attempted_action=clean_action,
                error=clean_error,
                category=cat,
                context=clean_context,
                metadata=metadata,
            )

            if not analysis.get("is_meaningful_mistake"):
                logger.debug("Skipping non-meaningful or transient error: %s", analysis.get("reason"))
                return None

            scp = scope if isinstance(scope, LearningScope) else LearningScope(str(scope).upper())
            proj_id = project_id or self.default_project_id
            env_fp = environment_fingerprint or self.default_environment_fingerprint
            sig = analysis.get("failure_signature")

            # Check if this failure was already recorded
            existing = self.store.find_by_signature(sig, project_id=proj_id) if sig else []
            existing = [item for item in existing if (
                item.scope == scp and item.project_id == proj_id and item.environment_fingerprint == env_fp
                and item.status == LearningStatus.CANDIDATE
            )]
            observation = stable_hash([execution_id, cat.value, clean_action, sig, clean_error])
            if existing:
                def observe(memory: LearningMemory) -> LearningHistoryEntry | None:
                    if memory.status != LearningStatus.CANDIDATE:
                        return None
                    seen = list(memory.provenance.get("failure_observations", ()))
                    if observation in seen:
                        return None
                    memory.provenance["failure_observations"] = [*seen[-63:], observation]
                    memory.failure_count += 1
                    memory.evidence_references = list(dict.fromkeys([*memory.evidence_references, *(evidence_references or ())]))[-64:]
                    return LearningHistoryEntry(
                        id=uuid.uuid4().hex, memory_id=memory.id, action="failure_reoccurred",
                        execution_id=execution_id, evidence=clean_error[:200],
                        previous_confidence=memory.confidence, new_confidence=memory.confidence,
                        details={"failure_count": memory.failure_count},
                    )

                return self.store.mutate(existing[0].id, observe)

            # Create new learning record
            mem_id = stable_hash([scp.value, proj_id, env_fp, cat.value, sig or observation])
            has_correction = bool(analysis.get("correction"))
            initial_status = LearningStatus.CANDIDATE
            initial_confidence = 0.8 if (has_correction and not analysis.get("is_hypothesis")) else 0.5

            memory = LearningMemory(
                id=mem_id,
                category=cat,
                scope=scp,
                context=clean_context,
                attempted_action=clean_action,
                failure_signature=sig,
                error=clean_error,
                root_cause=analysis.get("root_cause"),
                correction=analysis.get("correction"),
                prevention_rule=analysis.get("prevention_rule"),
                status=initial_status,
                confidence=initial_confidence,
                source_execution_id=execution_id,
                evidence_references=list(evidence_references or []),
                project_id=proj_id,
                environment_fingerprint=env_fp,
                is_hypothesis=analysis.get("is_hypothesis", False),
                provenance={"failure_observations": [observation]},
                metadata=dict(metadata or {}),
            )
            return self.store.create_observation(
                memory,
                LearningHistoryEntry(
                    id=uuid.uuid4().hex,
                    memory_id=memory.id,
                    action="created",
                    execution_id=execution_id,
                    evidence=clean_error[:200],
                    previous_confidence=0.0,
                    new_confidence=memory.confidence,
                    details={"is_hypothesis": memory.is_hypothesis, "has_correction": has_correction},
                ),
            )

        except Exception as exc:
            logger.warning("GlobalMemory.record_failure failed safely: %s", exc)
            return None

    def record_correction(
        self,
        memory_id: str,
        correction: str,
        *,
        root_cause: str | None = None,
        prevention_rule: str | None = None,
        evidence: str = "",
        execution_id: str = "",
    ) -> LearningMemory | None:
        """Capture a proposed correction. An observation cannot promote it."""
        clean_corr = redact_secrets(correction).strip()
        if not clean_corr:
            return None

        def propose(memory: LearningMemory) -> LearningHistoryEntry | None:
            if memory.status in {LearningStatus.QUARANTINED, LearningStatus.SUPERSEDED, LearningStatus.DISPUTED}:
                return None
            clean_rule = redact_secrets(prevention_rule or "").strip() or (
                f"Consider '{clean_corr}' when diagnosing '{memory.attempted_action}'."
            )
            if (memory.correction, memory.prevention_rule) == (clean_corr, clean_rule):
                return None
            memory.correction = clean_corr
            memory.prevention_rule = clean_rule
            memory.root_cause = redact_secrets(root_cause or "").strip() or memory.root_cause
            memory.status = LearningStatus.CANDIDATE
            memory.is_hypothesis = True
            memory.provenance.pop("verification_receipt", None)
            return LearningHistoryEntry(
                id=uuid.uuid4().hex, memory_id=memory.id, action="correction_proposed",
                execution_id=execution_id, evidence=redact_secrets(evidence)[:200],
                previous_confidence=memory.confidence, new_confidence=memory.confidence,
                details={"proposed_correction": clean_corr[:500], "proposed_rule": clean_rule[:500]},
            )

        return self.store.mutate(memory_id, propose)

    def verify_learning(
        self,
        memory_id: str,
        success: bool,
        *,
        evidence: str = "",
        execution_id: str = "",
    ) -> LearningMemory | None:
        """Compatibility boundary for legacy observations, with no positive authority."""
        if success:
            return None
        return self.invalidate(memory_id, reason=evidence or "A learning observation was disputed")

    def record_verified_repair(self, repair: Any) -> LearningMemory | None:
        """Publish a source-bound repair assembled by the host completion gate."""
        from mana_agent.memory.learning.receipts import VerifiedRepair

        if not isinstance(repair, VerifiedRepair):
            raise TypeError("Learning requires a host verification observation")
        origin = stable_hash([repair.project_id, repair.binding, repair.check_identity, repair.failed_tests])
        memory = LearningMemory(
            id=origin, category=LearningCategory.EXECUTION, scope=LearningScope.PROJECT,
            context="Verified repository repair", attempted_action=repair.check,
            failure_signature=stable_hash([repair.project_id, repair.binding["workspace"],
                                           repair.binding["revision"], repair.check_identity, repair.failed_tests]),
            error="Failed verification: " + ", ".join(repair.failed_tests),
            correction="Repair changed " + ", ".join(repair.changed_paths),
            prevention_rule="For a matching failure, inspect " + ", ".join(repair.changed_paths)
                            + " and compare current evidence with the recorded verification check.",
            project_id=repair.project_id, source_execution_id=repair.task_id, confidence=0.0,
            dependency_versions=repair.binding["dependencies"],
            evidence_references=[repair.baseline_id, repair.receipt_id],
        )

        def publish(current: LearningMemory) -> LearningHistoryEntry:
            previous = current.confidence
            # An operator's quarantine or withdrawal must survive a replay or a
            # second successful check for the same revision and repair.
            if current.status in {LearningStatus.CANDIDATE, LearningStatus.VERIFIED}:
                current.correction = memory.correction
                current.prevention_rule = memory.prevention_rule
                current.root_cause = None
                self.engine.verify_project_repair(current)
                current.last_applied_at = utc_now()
                current.evidence_references = list(dict.fromkeys([
                    *current.evidence_references, repair.baseline_id, repair.receipt_id,
                ]))[-64:]
                current.provenance["verification_receipt"] = repair.receipt_id
            return LearningHistoryEntry(
                id=uuid.uuid4().hex, memory_id=current.id, action="receipt_observed",
                execution_id=repair.task_id, evidence=repair.receipt_id,
                previous_confidence=previous, new_confidence=current.confidence,
                details={"baseline_receipt": repair.baseline_id, "status": current.status.value},
            )

        return self.store.record_receipt(
            memory, repair.receipt_id, repair.binding, publish, changed_paths=repair.changed_paths,
        )

    def retrieve_relevant(
        self,
        action_or_query: str,
        *,
        category: LearningCategory | str | None = None,
        scope: LearningScope | str | None = None,
        project_id: str | None = None,
        environment_fingerprint: str | None = None,
        workspace_root: Path | str | None = None,
        limit: int = 5,
    ) -> list[LearningMemory]:
        """Rank current receipt-backed observations inside the selected checkout."""
        if workspace_root is None or project_id is None or limit <= 0:
            return []
        try:
            query = redact_secrets(action_or_query).strip()
            query_terms = terms(query)
            if not query_terms:
                return []
            workspace = WorkspaceFreshness(Path(workspace_root))
            rows = self.store.search(query, category=category, scope=scope, project_id=project_id,
                                     environment_fingerprint=environment_fingerprint,
                                     status=LearningStatus.VERIFIED, active_only=False, limit=min(60, limit * 6))
            ranked = []
            now = utc_now()
            for row in rows:
                if row.project_id != project_id or row.scope != LearningScope.PROJECT or not row.is_active():
                    continue
                binding = self.store.receipt_binding(row.id, row.provenance.get("verification_receipt", ""))
                if (not binding or binding.get("workspace") != str(workspace.root)
                        or binding.get("revision") != workspace.revision
                        or not workspace.matches(binding["sources"])
                        or not workspace.matches(binding["dependencies"])):
                    continue
                text = " ".join(filter(None, (row.attempted_action, row.error, row.correction, row.prevention_rule)))
                similarity = len(query_terms & terms(text)) / len(query_terms)
                if similarity:
                    ranked.append((score(similarity=similarity, scope_fit=1.0, evidence_quality=row.confidence,
                                         age_days=age_days(now, row.last_applied_at or row.updated_at),
                                         verified_reuse=row.success_count, byte_cost=len(text.encode())), row))
            ranked.sort(key=lambda pair: (-pair[0], pair[1].id))
            return [row for _, row in ranked[:limit]]
        except Exception as exc:
            logger.debug("GlobalMemory retrieval failed safely: %s", type(exc).__name__)
            return []

    def search(
        self,
        query: str,
        *,
        category: LearningCategory | str | None = None,
        scope: LearningScope | str | None = None,
        project_id: str | None = None,
        limit: int = 10,
    ) -> list[LearningMemory]:
        try:
            return self.store.search(
                redact_secrets(query),
                category=category,
                scope=scope,
                project_id=project_id or self.default_project_id,
                active_only=False,
                limit=limit,
            )
        except Exception as exc:
            logger.warning("GlobalMemory.search failed safely: %s", exc)
            return []

    def invalidate(self, memory_id: str, reason: str = "") -> LearningMemory | None:
        """Mark a memory record as disputed/invalidated."""
        return self._withdraw(memory_id, LearningStatus.DISPUTED, "invalidated", reason)

    def quarantine(self, memory_id: str, reason: str = "") -> LearningMemory | None:
        return self._withdraw(memory_id, LearningStatus.QUARANTINED, "quarantined", reason)

    def rollback(self, memory_id: str, reason: str = "") -> LearningMemory | None:
        return self._withdraw(memory_id, LearningStatus.QUARANTINED, "promotion_rolled_back", reason)

    def _withdraw(self, memory_id, status, action, reason) -> LearningMemory | None:
        def withdraw(memory: LearningMemory) -> LearningHistoryEntry:
            previous = memory.confidence
            memory.status = status
            memory.confidence = 0.0
            return LearningHistoryEntry(
                id=uuid.uuid4().hex, memory_id=memory.id, action=action, evidence=redact_secrets(reason),
                previous_confidence=previous, new_confidence=0.0,
            )

        return self.store.mutate(memory_id, withdraw)

    def supersede(
        self,
        old_memory_id: str,
        new_memory_id: str,
        reason: str = "",
    ) -> tuple[LearningMemory | None, LearningMemory | None]:
        """Replace an obsolete memory rule with a superseding rule."""
        return self.store.supersede(old_memory_id, new_memory_id, redact_secrets(reason))

    def get_learning_history(self, memory_id: str) -> list[dict[str, Any]]:
        try:
            return [e.to_dict() for e in self.store.get_history(memory_id)]
        except Exception as exc:
            logger.warning("GlobalMemory.get_learning_history failed safely: %s", exc)
            return []

    def format_retrieved_rules(self, memories: list[LearningMemory]) -> str:
        """Project scoped, verified historical evidence as advisory context."""
        if not memories:
            return ""
        lines = ["## Verified past observations (context only, verify applicability before use)"]
        for m in memories:
            if m.status != LearningStatus.VERIFIED or not m.provenance.get("verification_receipt"):
                continue
            if m.prevention_rule:
                lines.append(f"- **[Rule - {m.category.value}]**: {m.prevention_rule} (Confidence: {m.confidence:.1f})")
            elif m.correction:
                lines.append(f"- **[Mistake Avoidance]**: When attempting '{m.attempted_action}', use '{m.correction}' instead.")
            elif m.error:
                lines.append(f"- **[Past Failure]**: Avoid '{m.attempted_action}' - failed with: {m.error[:120]}")
        return "\n".join(lines) if len(lines) > 1 else ""


# Global singleton cache
_GLOBAL_MEMORY_INSTANCE: GlobalMemory | None = None


def get_global_memory(
    *,
    db_path: str | Path | None = None,
    project_id: str | None = None,
    environment_fingerprint: str | None = None,
) -> GlobalMemory:
    """Retrieve or initialize the centralized GlobalMemory authority."""
    global _GLOBAL_MEMORY_INSTANCE
    if _GLOBAL_MEMORY_INSTANCE is None or db_path is not None:
        store = LearningMemoryStore(db_path=db_path)
        _GLOBAL_MEMORY_INSTANCE = GlobalMemory(store=store)
    shared = _GLOBAL_MEMORY_INSTANCE
    if project_id is None and environment_fingerprint is None:
        return shared
    return GlobalMemory(store=shared.store, engine=shared.engine, default_project_id=project_id,
                        default_environment_fingerprint=environment_fingerprint)


def reset_global_memory() -> None:
    """Reset cached singleton instance (primarily for test isolation)."""
    global _GLOBAL_MEMORY_INSTANCE
    _GLOBAL_MEMORY_INSTANCE = None
