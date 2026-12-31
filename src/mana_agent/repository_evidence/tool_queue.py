"""Persistence and atomic claims for existing tool queues, without a scheduler."""

import json
from threading import current_thread
from typing import Any

from mana_agent.multi_agent.core.types import QueueJobStatus
from mana_agent.multi_agent.taskboard.deserializers import queue_job_from_dict, serialize
from mana_agent.repository_evidence.service import EvidenceConflict


class ToolQueueStore:
    def __init__(self, db):
        self.db = db
        self._instances: dict[str, Any] = {}

    def jobs(self):
        with self.db.connect() as conn:
            rows = conn.execute("SELECT payload FROM tool_queue_jobs WHERE kind='queue_job'").fetchall()
        result = {}
        for row in rows:
            payload = json.loads(row["payload"])
            if payload.get("kind") == "queue_job":
                item = queue_job_from_dict(payload["job"])
                if item.job_id in self._instances:
                    cached = self._instances[item.job_id]
                    for k, v in item.__dict__.items():
                        setattr(cached, k, v)
                    result[item.job_id] = cached
                else:
                    self._instances[item.job_id] = item
                    result[item.job_id] = item
        return result

    def save(self, job):
        self._instances[job.job_id] = job
        with self.db.transaction() as conn:
            prior = conn.execute("SELECT row_version FROM tool_queue_jobs WHERE job_id=?", (job.job_id,)).fetchone()
            current = int(prior["row_version"]) if prior else 0
            if current != job.row_version:
                raise EvidenceConflict("Tool queue job changed before publication")
            serialized = serialize(job)
            serialized["row_version"] = current + 1
            from mana_agent.utils.redaction import redact_secrets
            from mana_agent.chat.activity import safe_text
            from mana_agent.services.activity_context import current_activity_context
            activity = current_activity_context()
            original = json.dumps({"kind": "queue_job", "job": serialized}, sort_keys=True)
            encoded = safe_text(json.dumps(redact_secrets({"kind": "queue_job", "job": serialized}), sort_keys=True),
                                None, protected=getattr(activity, "protected_text", ()))
            if encoded != original:
                raise PermissionError("Durable tool jobs require credential references instead of inline secrets")
            conn.execute("""INSERT INTO tool_queue_jobs(job_id,task_id,fingerprint,status,worker_id,payload,row_version)
                VALUES (?,?,?,?,?,?,?) ON CONFLICT(job_id) DO UPDATE SET status=excluded.status,
                worker_id=excluded.worker_id,payload=excluded.payload,row_version=excluded.row_version""",
                (job.job_id, job.task_id, job.fingerprint, job.status.value, job.assigned_worker_agent_id or "", encoded, current + 1))
        job.row_version = current + 1

    def admit(self, job):
        self._instances[job.job_id] = job
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT job_id FROM tool_queue_jobs WHERE kind='queue_job' AND task_id=? AND fingerprint=? AND status IN ('pending','queued','claimed','running')",
                (job.task_id, job.fingerprint),
            ).fetchone()
            if row:
                return self.jobs()[row["job_id"]]
            self.save(job)
        return job

    def claim(self, job_id, worker_id):
        with self.db.transaction() as conn:
            job = self.jobs()[job_id]
            if job.assigned_worker_agent_id != worker_id:
                raise PermissionError("Tool queue claim belongs to another worker")
            jobs = self.jobs()
            if any(dep not in jobs or jobs[dep].status != QueueJobStatus.DONE for dep in job.depends_on):
                return None
            if job.status not in {QueueJobStatus.QUEUED, QueueJobStatus.PENDING}:
                return None
            job.status = QueueJobStatus.CLAIMED
            job.agent_id = worker_id
            if worker_id.startswith("subagent_"):
                job.subagent_id = worker_id
            job.payload = {**job.payload, "claimed_by_agent_id": worker_id}
            self.save(job)
            return job

    @staticmethod
    def operation_key(request) -> str:
        return f"{request.task_id}:{request.attempt_generation}:{request.operation_id}"

    @staticmethod
    def _operation_payload(request):
        from mana_agent.chat.activity import safe_text
        from mana_agent.coding.programmatic import operation_fingerprint
        from hashlib import sha256
        from mana_agent.services.activity_context import current_activity_context
        from mana_agent.utils.redaction import redact_secrets

        activity = current_activity_context()
        data = request.model_dump(mode="json")
        # Older callers and persisted standalone jobs used the same digest
        # without a parent, so only bind this field when there is a parent.
        if not request.parent_operation_id:
            data.pop("parent_operation_id", None)
        encoded = json.dumps(data, sort_keys=True)
        digest = sha256(encoded.encode()).hexdigest()
        sanitized = json.loads(safe_text(
            json.dumps(redact_secrets(request.model_dump(mode="json", exclude={"arguments"}))), None,
            protected=getattr(activity, "protected_text", ()),
        ))
        return {"kind": "operation", "request": sanitized, "request_digest": digest,
                "operation_fingerprint": operation_fingerprint(request.tool_name, request.arguments)}

    @staticmethod
    def _operation_lease(task_id: str) -> dict:
        from mana_agent.services.activity_context import current_activity_context

        activity = current_activity_context()
        if activity is None or activity.supervisor is None:
            return {}
        task = activity.supervisor.get_task(task_id)
        return {
            "attempt_generation": task.attempt_generation,
            "heartbeat_at": task.heartbeat_at.isoformat() if task.heartbeat_at else "",
            "expires_at": task.lease_expires_at.isoformat() if task.lease_expires_at else "",
            "processor": str(task.assigned_worker or ""),
            "worker": current_thread().name,
            "slot": activity.model_slot,
        }

    def _stage(self, conn, hub, event):
        if hub.db is not self.db:
            raise EvidenceConflict("Tool event requires the operation workspace database")
        if hub.stage(conn, event):
            self.db.after_commit(lambda: hub.notify_committed(event))
            return event
        return None

    def _stage_job(self, conn, hub, key, payload, status):
        if hub is None:
            return
        from mana_agent.multi_agent.communication.broadcast import BroadcastEvent, BroadcastScope

        request = payload["request"]
        event = BroadcastEvent(
            event_id=f"job:{key}:{status}", producer="toolrunner",
            task_id=request["task_id"], attempt_id=request["attempt_id"],
            attempt_generation=request["attempt_generation"], job_id=key,
            scope=BroadcastScope(self.db.workspace_id, request["root_task_id"],
                                 assignment_id=request["task_id"]),
            sequence=0, topic="tool.job", event_type=f"job.{status}",
            correlation_id=request["tool_call_id"], causation_id=request["decision_id"],
            priority="default" if status in {"ready", "claimed", "running"} else "terminal",
            revision=request.get("registration_revision") or "", payload_ref="",
            owner=request["requested_by_agent_id"], status=status,
            required_grant=request["authorization_scope"],
            payload={"tool": request["tool_name"], "worker": request["agent_id"],
                     "lease": payload.get("lease", {}), "parent_task_id": request["parent_task_id"],
                     "parent_operation_id": request.get("parent_operation_id", ""),
                     "reason": payload.get("termination_reason", "")},
        )
        self._stage(conn, hub, event)

    def _insert_operation(self, conn, key, request, payload, status):
        prior = conn.execute("SELECT payload FROM tool_queue_jobs WHERE job_id=?", (key,)).fetchone()
        if prior:
            saved = json.loads(prior["payload"])
            if saved.get("request_digest") != payload["request_digest"]:
                raise EvidenceConflict("Operation identity already has different arguments")
            raise EvidenceConflict("Operation already admitted; reconcile its durable state before replay")
        conn.execute(
            "INSERT INTO tool_queue_jobs(job_id,task_id,fingerprint,status,worker_id,payload,kind) VALUES (?,?,?,?,?,?,?)",
            (key, request.task_id, request.tool_call_id, status, request.agent_id, json.dumps(payload), "operation"),
        )

    def submit_operation(self, request, *, broadcast_hub=None, read_key=""):
        key, _ = self.admit_operation(request, broadcast_hub=broadcast_hub, read_key=read_key)
        return key

    def admit_operation(self, request, *, broadcast_hub=None, read_key="", read_owner_retired=None):
        """Choose the producer and record each caller in the same workspace transaction."""
        key = self.operation_key(request)
        payload = self._operation_payload(request)
        producer = ""
        with self.db.transaction() as conn:
            if read_key:
                existing = conn.execute(
                    """SELECT job_id, status, payload FROM tool_queue_jobs
                       WHERE kind='operation' AND status IN ('ready','claimed','running')
                         AND json_extract(payload, '$.read_key') = ?""", (read_key,),
                ).fetchone()
                if existing and read_owner_retired is not None:
                    previous = json.loads(existing["payload"])
                    if not previous.get("result") and read_owner_retired(previous["request"]):
                        self._expire_operation(conn, existing["job_id"], existing["status"], previous, broadcast_hub)
                        existing = None
                if not existing:
                    existing = conn.execute(
                        """SELECT job_id, status FROM tool_queue_jobs
                           WHERE kind='operation' AND status='success'
                             AND json_extract(payload, '$.read_key') = ?
                             AND json_extract(payload, '$.observation.source_versions') IS NOT NULL
                             AND json_extract(payload, '$.result.trace_complete') = 1
                             AND COALESCE(json_extract(payload, '$.observation.selector.partial'), 0) = 0
                           ORDER BY rowid DESC LIMIT 1""", (read_key,),
                    ).fetchone()
                if existing:
                    producer = existing["job_id"]
                    payload["joined_producer"] = producer
                    payload["read_join_mode"] = "retained" if existing["status"] == "success" else "active"
                else:
                    payload["read_key"] = read_key
            self._insert_operation(conn, key, request, payload, "ready")
            self._stage_job(conn, broadcast_hub, key, payload, "ready")
        return key, producer

    def recover_joined_read(self, request, producer, *, read_key, read_owner_retired, broadcast_hub=None):
        """Rebind an admitted follower only after its original producer was fenced."""
        key = self.operation_key(request)
        expected = self._operation_payload(request)
        with self.db.transaction() as conn:
            origin = conn.execute(
                "SELECT status,payload FROM tool_queue_jobs WHERE job_id=? AND kind='operation'", (producer,),
            ).fetchone()
            if origin is None:
                return producer
            old = json.loads(origin["payload"])
            if (old.get("read_key") != read_key or old.get("result") or not read_owner_retired(old["request"])):
                return producer
            follower = conn.execute(
                "SELECT payload FROM tool_queue_jobs WHERE job_id=? AND kind='operation' AND status='ready' AND worker_id=?",
                (key, request.agent_id),
            ).fetchone()
            if follower is None:
                return producer
            payload = json.loads(follower["payload"])
            if payload["request_digest"] != expected["request_digest"] or payload.get("joined_producer") != producer:
                raise EvidenceConflict("Shared read recovery differs from the admitted follower")
            if origin["status"] in {"ready", "claimed", "running"}:
                self._expire_operation(conn, producer, origin["status"], old, broadcast_hub)
            elif origin["status"] != "expired":
                return producer
            replacement = conn.execute(
                """SELECT job_id FROM tool_queue_jobs
                   WHERE kind='operation' AND json_extract(payload, '$.read_key') = ?
                     AND (status IN ('ready','claimed','running') OR (
                       status='success' AND json_extract(payload, '$.replaced_producer') = ?
                     ))
                   ORDER BY status IN ('ready','claimed','running') DESC, rowid DESC LIMIT 1""",
                (read_key, producer),
            ).fetchone()
            if replacement:
                chosen = payload["joined_producer"] = replacement["job_id"]
            else:
                chosen = ""
                del payload["joined_producer"]
                payload["read_key"] = read_key
            payload["replaced_producer"] = producer
            conn.execute("UPDATE tool_queue_jobs SET payload=?,row_version=row_version+1 WHERE job_id=? AND status='ready'",
                         (json.dumps(payload), key))
            return chosen

    def _advance_operation(self, request, previous, status, *, broadcast_hub=None):
        key = self.operation_key(request)
        expected = self._operation_payload(request)
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT payload FROM tool_queue_jobs WHERE kind='operation' AND job_id=? AND status=? AND worker_id=?",
                (key, previous, request.agent_id),
            ).fetchone()
            if row is None:
                raise EvidenceConflict(f"Operation has no current {previous} claim")
            payload = json.loads(row["payload"])
            if payload["request_digest"] != expected["request_digest"]:
                raise EvidenceConflict("Operation claim differs from its admitted request")
            payload["lease"] = self._operation_lease(request.task_id)
            if status == "running":
                from datetime import datetime, timezone

                payload["started_at"] = datetime.now(timezone.utc).isoformat()
            claim = conn.execute(
                "UPDATE tool_queue_jobs SET status=?,payload=?,row_version=row_version+1 "
                "WHERE job_id=? AND status=? AND worker_id=?",
                (status, json.dumps(payload), key, previous, request.agent_id),
            )
            if claim.rowcount != 1:
                raise EvidenceConflict("Another worker already claimed the admitted operation")
            self._stage_job(conn, broadcast_hub, key, payload, status)
        return key

    def claim_operation(self, request, *, broadcast_hub=None):
        return self._advance_operation(request, "ready", "claimed", broadcast_hub=broadcast_hub)

    def refresh_operation_leases(self, task):
        """Project a successful supervisor renewal onto its still-owned job rows."""
        if task.heartbeat_at is None or task.lease_expires_at is None:
            return
        with self.db.transaction() as conn:
            rows = conn.execute(
                "SELECT job_id,payload FROM tool_queue_jobs WHERE task_id=? AND kind='operation' "
                "AND status IN ('claimed','running')", (task.task_id,),
            ).fetchall()
            for row in rows:
                payload = json.loads(row["payload"])
                request = payload["request"]
                if (request["attempt_id"], request["attempt_generation"]) != (task.attempt_id, task.attempt_generation):
                    continue
                lease = payload.get("lease")
                if not lease or lease["heartbeat_at"] >= task.heartbeat_at.isoformat():
                    continue
                lease.update(heartbeat_at=task.heartbeat_at.isoformat(), expires_at=task.lease_expires_at.isoformat())
                conn.execute(
                    "UPDATE tool_queue_jobs SET payload=?,row_version=row_version+1 WHERE job_id=?",
                    (json.dumps(payload), row["job_id"]),
                )

    def operation_status(self, task_id, *, now):
        """Bounded activity projection. Never expose arguments or lease credentials."""
        from datetime import datetime

        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT job_id,status,payload FROM tool_queue_jobs WHERE task_id=? AND kind='operation' "
                "ORDER BY status IN ('ready','claimed','running','waiting_approval') DESC, rowid DESC LIMIT 64",
                (task_id,),
            ).fetchall()
        jobs = []
        for row in rows:
            payload = json.loads(row["payload"])
            request, lease = payload["request"], payload.get("lease") or {}
            result = payload.get("result") or {}
            heartbeat = lease.get("heartbeat_at")
            jobs.append({
                "job_id": row["job_id"], "status": row["status"], "operation": request["tool_name"],
                "owner": request["requested_by_agent_id"], "worker": request["agent_id"],
                "executor": lease.get("worker"), "slot": lease.get("slot"),
                "attempt_generation": request["attempt_generation"],
                "started_at": result.get("started_at") or payload.get("started_at"),
                "duration_ms": result.get("duration_ms"), "lease_expires_at": lease.get("expires_at"),
                "joined_producer": payload.get("joined_producer") or "",
                "joined_inflight": result.get("joined_inflight") is True,
                "retained_read_reuse": result.get("retained_read_reuse") is True,
                "shared_read_miss": result.get("shared_read_miss"),
                "heartbeat_age_ms": max(0, round((now - datetime.fromisoformat(heartbeat)).total_seconds() * 1000))
                if heartbeat and row["status"] in {"claimed", "running"} else None,
                "blocked_reason": "approval" if row["status"] == "waiting_approval" else
                                  "shared_read_producer" if row["status"] == "ready" and payload.get("joined_producer") else
                                  payload.get("termination_reason", ""),
            })
        return jobs

    def begin_operation(self, request, *, queued=False, broadcast_hub=None):
        if queued:
            return self._advance_operation(request, "claimed", "running", broadcast_hub=broadcast_hub)
        key = self.operation_key(request)
        payload = self._operation_payload(request)
        with self.db.transaction() as conn:
            self._insert_operation(conn, key, request, payload, "running")
        return key

    def abandon_unstarted_operation(self, request, *, reason, broadcast_hub=None):
        # Claimed jobs can already be crossing the supervisor action boundary.
        # Only the undispatched ready state is safe to retire without reconciliation.
        key = self.operation_key(request)
        expected = self._operation_payload(request)
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT payload FROM tool_queue_jobs WHERE job_id=? AND kind='operation' AND status='ready'",
                (key,),
            ).fetchone()
            if row is None:
                return
            payload = json.loads(row["payload"])
            if payload["request_digest"] != expected["request_digest"]:
                raise EvidenceConflict("Abandonment differs from the admitted operation")
            payload["termination_reason"] = reason
            conn.execute(
                "UPDATE tool_queue_jobs SET status='cancelled',payload=?,row_version=row_version+1 "
                "WHERE job_id=? AND status='ready'", (json.dumps(payload), key),
            )
            self._stage_job(conn, broadcast_hub, key, payload, "cancelled")

    def recovery_operation(self, task_id: str, call_id: str, *,
                           first_generation: int, current_generation: int) -> dict | None:
        """Resolve the latest retired receipt for an exact provider call."""
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT job_id,status,payload FROM tool_queue_jobs WHERE task_id=? AND kind='operation' AND fingerprint=?",
                (task_id, call_id),
            ).fetchall()
        candidates = {}
        for row in rows:
            payload = json.loads(row["payload"])
            generation = payload["request"]["attempt_generation"]
            if not first_generation <= generation < current_generation:
                continue
            if generation in candidates:
                raise EvidenceConflict("Multiple retired operations claim the same native tool call")
            candidates[generation] = {**payload, "job_key": row["job_id"], "status": row["status"]}
        if not candidates:
            return None
        return candidates[max(candidates)]

    def expire_unstarted_operation(self, row: dict, *, current_generation: int, broadcast_hub=None) -> None:
        if row["status"] not in {"ready", "claimed"}:
            raise EvidenceConflict("Only an unstarted operation can expire here")
        self._expire_retired_operation(row, current_generation, broadcast_hub)

    def expire_abandoned_read(self, row: dict, *, current_generation: int, broadcast_hub=None) -> None:
        from mana_agent.coding.runtime_observations import observation_registration

        request = row["request"]
        registration = observation_registration(request["tool_name"], request)
        if (row["status"] != "running" or not row.get("read_key") or registration is None
                or not registration.repository or registration.effect != "read_only"
                or registration.identity != request["tool_identity"]
                or registration.revision != request["registration_revision"]
                or request["invocation_mode"] not in registration.modes):
            raise EvidenceConflict("Only an abandoned shared repository read can expire after starting")
        self._expire_retired_operation(row, current_generation, broadcast_hub)

    def _expire_retired_operation(self, row, current_generation, broadcast_hub):
        request = row["request"]
        if request["attempt_generation"] >= current_generation:
            raise EvidenceConflict("An active attempt cannot expire during recovery")
        key = row["job_key"]
        with self.db.transaction() as conn:
            prior = conn.execute(
                "SELECT payload FROM tool_queue_jobs WHERE kind='operation' AND task_id=? AND job_id=? AND status=?",
                (request["task_id"], key, row["status"]),
            ).fetchone()
            if prior is None:
                raise EvidenceConflict("Retired operation changed before recovery")
            payload = json.loads(prior["payload"])
            if (payload["request_digest"] != row["request_digest"]
                    or payload.get("read_key") != row.get("read_key") or payload.get("result")):
                raise EvidenceConflict("Retired operation differs from the recovery receipt")
            self._expire_operation(conn, key, row["status"], payload, broadcast_hub)

    def _expire_operation(self, conn, key, status, payload, broadcast_hub):
        payload["termination_reason"] = ("The supervisor retired the attempt during a shared read"
                                         if status == "running"
                                         else "The supervisor retired the attempt before tool execution")
        conn.execute(
            "UPDATE tool_queue_jobs SET status='expired',payload=?,row_version=row_version+1 "
            "WHERE job_id=? AND status=?", (json.dumps(payload), key, status),
        )
        self._stage_job(conn, broadcast_hub, key, payload, "expired")

    def finish_operation(self, key, result, *, broadcast_hub=None, sharing=None):
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT payload,worker_id FROM tool_queue_jobs WHERE job_id=? AND kind='operation' AND status='running'",
                (key,),
            ).fetchone()
            if row is None:
                return None
            payload = json.loads(row["payload"])
            request = payload["request"]
            identity_fields = (
                "task_id", "root_task_id", "operation_id", "operation_attempt_id", "attempt_generation", "attempt_id",
                "tool_call_id", "tool_name", "decision_id", "requested_by_agent_id", "agent_id",
            )
            if (row["worker_id"] != result.agent_id
                    or any(request[field] != getattr(result, field) for field in identity_fields)):
                raise EvidenceConflict("Tool result does not belong to the admitted operation attempt")
            payload["result"] = result.model_dump(mode="json", exclude={"result", "mutations"})
            if request.get("parent_operation_id"):
                payload["result"]["parent_operation_id"] = request["parent_operation_id"]
            if payload.get("joined_producer"):
                payload["result"]["joined_producer"] = payload["joined_producer"]
                payload["result"]["joined_inflight"] = result.result.get("joined_inflight") is True
            if payload.get("replaced_producer"):
                payload["result"]["replaced_producer"] = payload["replaced_producer"]
            payload["result"]["retained_read_reuse"] = result.result.get("retained_read_reuse") is True
            if reason := result.result.get("shared_read_miss"):
                payload["result"]["shared_read_miss"] = reason
            payload["result"]["mutations"] = [item.model_dump(exclude={"diff"}) for item in result.mutations]
            if sharing is not None:
                payload["observation"] = sharing
            conn.execute("UPDATE tool_queue_jobs SET status=?,payload=?,row_version=row_version+1 WHERE job_id=? AND status='running'",
                         (result.status, json.dumps(payload), key))
            if broadcast_hub is not None:
                return self._stage_operation_result(conn, broadcast_hub, key, request, result)
        return None

    def _stage_operation_result(self, conn, hub, key, request, result):
        from mana_agent.coding.runtime_observations import observation_grant
        from mana_agent.multi_agent.communication.broadcast import BroadcastEvent, BroadcastScope

        if hub.db is not self.db:
            raise EvidenceConflict("Tool result broadcast requires the operation workspace database")
        revision = str(result.result.get("source_revision") or result.result.get("revision") or "")
        event_type = "tool.waiting_approval" if result.status == "waiting_approval" else "tool.settled"
        artifacts = [row for row in result.output_references.get("result", ()) if row.get("reference")]
        metadata = {
            "receipt_key": key,
            "tool": result.tool_name,
            "duration_ms": result.duration_ms,
            "started_at": result.started_at.isoformat() if result.started_at else "",
            "ended_at": result.ended_at.isoformat() if result.ended_at else "",
            "trace_complete": result.trace_complete,
            "parent_task_id": result.parent_task_id,
            "parent_operation_id": request.get("parent_operation_id", ""),
            "reused": bool(result.result.get("reused") or result.result.get("cache_hit")),
            "joined_inflight": result.result.get("joined_inflight") is True,
            "outcome": str(result.result.get("retrieval_status") or result.result.get("search_status") or ""),
            "result_artifacts": artifacts,
        }
        grant = request["authorization_scope"]
        payload_ref = hub.stage_payload(conn, metadata, required_grant=grant) if artifacts else ""
        event = BroadcastEvent(
            event_id=f"tool-result:{key}",
            producer="toolrunner",
            task_id=result.task_id,
            attempt_id=result.attempt_id,
            attempt_generation=result.attempt_generation,
            scope=BroadcastScope(self.db.workspace_id, request["root_task_id"],
                                 assignment_id=request["task_id"], worktree_revision=revision),
            sequence=0, topic="tool.result", event_type=event_type,
            correlation_id=result.tool_call_id, causation_id=result.decision_id,
            priority="default" if result.status == "waiting_approval" else "terminal",
            revision=revision, payload_ref=payload_ref,
            job_id=key, owner=result.requested_by_agent_id, status=result.status,
            required_grant=observation_grant(request["root_task_id"]),
            payload=metadata if not payload_ref else {},
        )
        return self._stage(conn, hub, event)

    def retained_observation(self, key, *, root_task_id):
        """Host-side lookup only. The recipient still revalidates its own access."""
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT payload FROM tool_queue_jobs WHERE kind='operation' AND job_id=?",
                (key,),
            ).fetchone()
        if row is None:
            return None
        payload = json.loads(row["payload"])
        request = payload.get("request") or {}
        sharing = payload.get("observation")
        if request.get("root_task_id") != root_task_id or not payload.get("result"):
            return None
        return request, payload["result"], sharing or {}

    def observation_events(self, *, root_task_id, producer, generation, tool="", tool_identity="", job_id="", operation_id=""):
        """Read one producer's durable settlements in newest-first bounded pages."""
        conditions = [
            "jobs.task_id = ?", "jobs.kind = 'operation'", "events.root_task_id = ?",
            "json_extract(jobs.payload, '$.request.attempt_generation') = ?",
        ]
        parameters = [producer, root_task_id, generation]
        if tool_identity:
            conditions.append("json_extract(jobs.payload, '$.request.tool_identity') = ?")
            parameters.append(tool_identity)
        elif tool:
            conditions.append("json_extract(jobs.payload, '$.request.tool_name') = ?")
            parameters.append(tool)
        for column, value in (
            ("jobs.job_id", job_id), ("json_extract(jobs.payload, '$.request.operation_id')", operation_id),
        ):
            if value:
                conditions.append(f"{column} = ?")
                parameters.append(value)
        where = " AND ".join(conditions)
        before = None
        while True:
            with self.db.connect() as conn:
                rows = conn.execute(
                    f"""SELECT events.sequence, events.payload AS event, jobs.payload AS receipt
                        FROM tool_queue_jobs jobs JOIN broadcast_events events
                            ON events.event_id = 'tool-result:' || jobs.job_id
                        WHERE {where} AND (? IS NULL OR events.sequence < ?)
                        ORDER BY events.sequence DESC LIMIT 32""",
                    (*parameters, before, before),
                ).fetchall()
            if not rows:
                return
            for row in rows:
                receipt = json.loads(row["receipt"])
                yield json.loads(row["event"]), receipt["request"], receipt["result"], receipt.get("observation") or {}
            before = rows[-1]["sequence"]

    def mission_positions(self, task_ids):
        """Return independent operation positions scoped to the admitted mission children."""
        if not task_ids:
            return {}
        placeholders = ", ".join("?" for _ in task_ids)
        with self.db.connect() as conn:
            rows = conn.execute(
                f"""SELECT task_id, COUNT(*) AS jobs, SUM(row_version) AS revisions,
                           SUM(status IN ('ready','claimed','running')) AS unsettled
                    FROM tool_queue_jobs
                    WHERE kind='operation' AND task_id IN ({placeholders}) GROUP BY task_id""",
                tuple(task_ids),
            ).fetchall()
        return {row["task_id"]: [row["jobs"], row["revisions"], row["unsettled"]] for row in rows}

    def unsettled_operations(self, task_id):
        """Inspect admitted work by assignment, including retired attempt generations."""
        with self.db.connect() as conn:
            rows = conn.execute(
                """SELECT job_id, status, payload FROM tool_queue_jobs
                   WHERE kind='operation' AND task_id=? AND status IN ('ready','claimed','running')
                   ORDER BY rowid""", (task_id,),
            ).fetchall()
        return [{**json.loads(row["payload"]), "job_key": row["job_id"], "status": row["status"]}
                for row in rows]

    def unsettled_operation(self, task_id, generation):
        """Check current admitted operations before the coordinator closes admission."""
        with self.db.connect() as conn:
            row = conn.execute(
                """SELECT job_id FROM tool_queue_jobs
                   WHERE task_id = ? AND kind = 'operation' AND status IN ('ready','claimed','running')
                     AND json_extract(payload, '$.request.attempt_generation') = ?
                   LIMIT 1""", (task_id, generation),
            ).fetchone()
        return row["job_id"] if row else ""

    def is_retained_read_join(self, request) -> bool:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT json_extract(payload, '$.read_join_mode') AS mode FROM tool_queue_jobs WHERE job_id = ?",
                (self.operation_key(request),),
            ).fetchone()
        return bool(row and row["mode"] == "retained")

    def shared_read_status(self, key, *, root_task_id):
        """Return the producer identity and state for an admitted shareable read."""
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT task_id,status,payload FROM tool_queue_jobs WHERE job_id=? AND kind='operation'",
                (key,),
            ).fetchone()
        if row is not None:
            payload = json.loads(row["payload"])
            if payload.get("read_key") and payload["request"]["root_task_id"] == root_task_id:
                return row["task_id"], row["status"], payload["request"]["attempt_generation"]
        return None

    def operation_receipts(self, task_id, *, limit=None):
        with self.db.connect() as conn:
            if limit is None:
                rows = conn.execute("SELECT payload FROM tool_queue_jobs WHERE task_id=? AND kind='operation' ORDER BY rowid",
                                    (task_id,)).fetchall()
            else:
                rows = conn.execute("SELECT payload FROM tool_queue_jobs WHERE task_id=? AND kind='operation' AND status!='running' "
                                    "ORDER BY rowid DESC LIMIT ?", (task_id, limit)).fetchall()[::-1]
        return [receipt for row in rows if (receipt := json.loads(row["payload"]).get("result"))]
