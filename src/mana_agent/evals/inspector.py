from __future__ import annotations

import json
from typing import Any

from .storage import EvalStorage
from .manifest import read_manifest
from .lab_manifest import read_telemetry


def inspect_run(storage: EvalStorage, run_id: str, *, event_type: str | None = None) -> dict[str, Any]:
    run = storage.load_run(run_id, allow_incomplete=True)
    events: list[dict[str, Any]] = []
    path = storage.run_dir(run_id) / "events.jsonl"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            event = json.loads(line)
            if event_type and event.get("event_type") != event_type:
                continue
            events.append(event)
    run_dir = storage.run_dir(run_id)
    manifest_path = run_dir / "manifest.json"
    manifest = read_manifest(manifest_path).model_dump(mode="json") if manifest_path.is_file() else None
    telemetry = [item.model_dump(mode="json") for item in read_telemetry(run_dir / "telemetry.jsonl")
                 if not event_type or item.event_type.value == event_type]
    return {"run": run.model_dump(mode="json"), "timeline": events, "telemetry": telemetry,
            "manifest": manifest, "incomplete": not (run_dir / ".complete").exists(),
            "patch_path": str(run_dir / "final.patch")}


def inspect_text(payload: dict[str, Any]) -> str:
    run = payload["run"]
    outcome = run.get("outcome") or {}
    lines = [
        f"Run: {run['run_id']}",
        f"Task / variant: {run['task_id']} / {run['variant_id']}",
        f"Status: {run['status']}{' (incomplete)' if payload['incomplete'] else ''}",
        f"Score: {outcome.get('normalized_score', 'n/a')}",
        f"Success: {outcome.get('task_success', False)}",
        f"Latency: {run.get('latency_seconds', 0):.3f}s",
        f"Cost: {run.get('calculated_cost') if run.get('calculated_cost') is not None else 'unknown'}",
        f"Patch: {payload['patch_path']}",
        "",
        "Timeline:",
    ]
    for event in payload["timeline"]:
        lines.append(f"  {event['sequence']:04d} {event['event_type']} {event.get('created_at', '')}")
    if payload.get("manifest"):
        lines.extend(["", f"Manifest validity: {payload['manifest']['validity']}"])
    if payload.get("telemetry"):
        lines.extend(["", "Telemetry:"])
        for event in payload["telemetry"]:
            lines.append(f"  {event['event_type']} {event['span_id']} {event['timestamp']}")
    if run.get("errors"):
        lines.extend(["", "Errors:", *(f"  - {item}" for item in run["errors"])])
    return "\n".join(lines)
