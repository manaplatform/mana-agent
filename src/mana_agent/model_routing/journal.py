"""Indexed routing evidence and cross-process activation fencing."""

from __future__ import annotations

from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Callable, Iterator

from mana_agent.model_routing.telemetry import DecisionEvidence, ExecutionObservation

_SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
    decision_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS decisions_time ON decisions(created_at);
CREATE TABLE IF NOT EXISTS observations (
    decision_id TEXT NOT NULL REFERENCES decisions(decision_id),
    task_id TEXT NOT NULL, attempt_id TEXT NOT NULL, recorded_at TEXT NOT NULL,
    result_id TEXT NOT NULL UNIQUE, activation TEXT NOT NULL, scope TEXT NOT NULL, evidence_group TEXT NOT NULL, payload TEXT NOT NULL,
    PRIMARY KEY (decision_id, task_id, attempt_id)
);
CREATE INDEX IF NOT EXISTS observations_activation
    ON observations(activation, scope, recorded_at);
CREATE TABLE IF NOT EXISTS rollbacks (
    activation TEXT PRIMARY KEY, policy_version TEXT NOT NULL,
    safe_policy TEXT NOT NULL, reason TEXT NOT NULL,
    decision_id TEXT NOT NULL, recorded_at TEXT NOT NULL
);
"""


class RoutingJournal:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._initialized = False

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        if not self._initialized:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.path.touch(mode=0o600, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=1)
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            if not self._initialized:
                connection.executescript(_SCHEMA)
                self._initialized = True
            with connection:
                yield connection
        finally:
            connection.close()

    def record_decision(
        self, row: DecisionEvidence, baseline: DecisionEvidence, *, rollback_reason: str = "",
    ) -> DecisionEvidence:
        with self._connect() as conn:
            if row.rollout.activation:
                conn.execute("BEGIN IMMEDIATE")
                if rollback_reason:
                    self._rollback(conn, row, rollback_reason, row.created_at.isoformat())
                if not rollback_reason and conn.execute(
                    "SELECT 1 FROM rollbacks WHERE activation=?", (row.rollout.activation,)
                ).fetchone():
                    row = baseline
            written = conn.execute(
                "INSERT INTO decisions VALUES (?, ?, ?) ON CONFLICT(decision_id) DO NOTHING",
                (row.decision_id, row.created_at.isoformat(), row.model_dump_json()),
            ).rowcount
            if not written:
                prior = DecisionEvidence.model_validate_json(conn.execute(
                    "SELECT payload FROM decisions WHERE decision_id=?", (row.decision_id,),
                ).fetchone()[0])
                if prior.model_dump(exclude={"created_at"}) != row.model_dump(exclude={"created_at"}):
                    raise ValueError("routing decision identity already binds different evidence")
                return prior
        return row

    def get_decision(self, decision_id: str) -> DecisionEvidence | None:
        if not self.path.exists():
            return None
        with self._connect() as conn:
            row = conn.execute("SELECT payload FROM decisions WHERE decision_id=?", (decision_id,)).fetchone()
        return DecisionEvidence.model_validate_json(row[0]) if row else None

    def recent(self, limit: int) -> list[DecisionEvidence]:
        if not self.path.exists():
            return []
        with self._connect() as conn:
            rows = conn.execute("SELECT payload FROM decisions ORDER BY rowid DESC LIMIT ?", (limit,)).fetchall()
        return [DecisionEvidence.model_validate_json(row[0]) for row in reversed(rows)]

    def record_observation(
        self, row: ExecutionObservation, decision: DecisionEvidence,
        guard: Callable[[list[ExecutionObservation]], str | None] | None = None,
        *, window: int = 1,
    ) -> bool:
        if (
            row.decision_id != decision.decision_id or row.source != decision.source
            or f"{row.provider}/{row.model}" != decision.selected_key
        ):
            raise ValueError("outcome does not match the originating routing decision")
        activation = decision.rollout.activation if decision.rollout.applied else ""
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            prior = conn.execute(
                "SELECT payload FROM observations WHERE decision_id=? AND task_id=? AND attempt_id=?",
                (row.decision_id, row.task_id, row.attempt_id),
            ).fetchone()
            if prior:
                current = ExecutionObservation.model_validate_json(prior[0])
                # Verification can recheck escrow without repeating execution.
                # Adopt a qualifying success in place of its earlier failed check.
                if not (
                    current.result_id == row.result_id and current.status == "verification_failed"
                    and row.status == "completed" and row.recorded_at >= current.recorded_at
                ):
                    return False
                row = row.model_copy(update={
                    "safety_violation": row.safety_violation or current.safety_violation,
                    "authorization_violation": row.authorization_violation or current.authorization_violation,
                })
                written = conn.execute(
                    "UPDATE observations SET recorded_at=?, payload=? WHERE result_id=?",
                    (row.recorded_at.isoformat(), row.model_dump_json(), row.result_id),
                ).rowcount
            else:
                written = conn.execute(
                    "INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                    (row.decision_id, row.task_id, row.attempt_id, row.recorded_at.isoformat(),
                     row.result_id, activation, decision.guard_scope,
                     decision.assignment_group or decision.group_id or row.task_id, row.model_dump_json()),
                ).rowcount
            if written and activation and guard is not None:
                recent = conn.execute(
                    "SELECT payload FROM (SELECT payload, recorded_at, "
                    "ROW_NUMBER() OVER (PARTITION BY evidence_group ORDER BY recorded_at DESC, rowid DESC) AS rank "
                    "FROM observations WHERE activation=? AND scope=?) "
                    "WHERE rank=1 ORDER BY recorded_at DESC LIMIT ?",
                    (activation, decision.guard_scope, window),
                )
                try:
                    reason = guard([ExecutionObservation.model_validate_json(item[0]) for item in recent])
                except ValueError:
                    reason = "corrupt_policy_evidence"
                if reason:
                    self._rollback(conn, decision, reason, row.recorded_at.isoformat())
        return bool(written)

    def rollback(self, decision: DecisionEvidence, reason: str) -> None:
        with self._connect() as conn:
            self._rollback(conn, decision, reason, datetime.now(timezone.utc).isoformat())

    @staticmethod
    def _rollback(conn, decision: DecisionEvidence, reason: str, timestamp: str) -> None:
        conn.execute(
            "INSERT INTO rollbacks VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
            (decision.rollout.activation, decision.rollout.policy_version, f"{decision.baseline_policy}:{decision.baseline_revision}",
             reason, decision.decision_id, timestamp),
        )

    def observations_since(self, cutoff: str) -> Iterator[tuple[DecisionEvidence, ExecutionObservation]]:
        if not self.path.exists():
            return
        uri = self.path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=1)) as conn:
            rows = conn.execute(
                "SELECT d.payload, o.payload FROM observations o JOIN decisions d USING(decision_id) "
                "WHERE o.recorded_at >= ? ORDER BY o.recorded_at, o.result_id", (cutoff,),
            )
            for decision, observation in rows:
                yield DecisionEvidence.model_validate_json(decision), ExecutionObservation.model_validate_json(observation)
