"""Canned native responses for gateway tests that need repository evidence."""

import json
from types import SimpleNamespace

from mana_agent.llm.messages import ToolCall
from mana_agent.llm.types import ModelResponse


def investigation(scope, *calls, **fields):
    if not calls and fields.get("recovery") is None:
        paths = fields.get("paths") or [scope]
        calls = tuple(evidence_call(f"read-{index}", paths=[path]) for index, path in enumerate(paths))
    return {"action": "investigate", "reason": "Repository evidence is needed",
            "objective": "Explain the current behavior", "scope": scope,
            "requests": [{"tool": call.name, **call.args} for call in calls], **fields}


def evidence_call(identity, tool="read_file", **arguments):
    return ToolCall(id=identity, name=tool, args={"level": 1, "reason": "Observe the named target", **arguments})


def inspection(path=None, *calls):
    if path is not None:
        calls = (evidence_call("read", paths=[path]), *calls)
    return {"action": "inspect", "reason": "Read evidence needed for the next decision",
            "requests": [{"tool": call.name, **call.args} for call in calls]}


def report_call(*references):
    return ToolCall(id="report-1", name="report_investigation", args={
        "findings": "Observed the current repository behavior", "evidence_ids": list(references), "gaps": "",
    })


def codex_inspection_report(path):
    return {"findings": [{
        "category": "behavior", "statement": "The first line shows the existing value.",
        "classification": "inferred", "confidence": 0.9,
        "sources": [{"path": path, "source_kind": "file", "start_line": 1, "end_line": 1}],
    }]}


def offline_coding_review(messages):
    """Return a Main coding-review decision when the payload is a review request."""
    try:
        payload = json.loads(messages[-1].content)
    except (TypeError, ValueError, AttributeError, IndexError):
        return None
    if not isinstance(payload, dict) or "review_id" not in payload or "point" not in payload:
        return None
    result = {
        "review_id": payload["review_id"],
        "action": "FINALIZE" if payload["point"] == "completion" else "CONTINUE",
        "summary": "Continue within the assigned goal",
        "questions": [],
    }
    if payload["point"] == "stalled":
        result.update(
            directive="START_EDIT",
            target=str(payload.get("objective") or payload.get("goal") or "app.py")[:300] or "app.py",
            objective="Apply the requested scoped change",
            reason="The retained source supports the requested edit",
        )
    return result


def validate_offline_decision(raw, schema):
    if isinstance(schema, dict):
        return raw if isinstance(raw, dict) else json.loads(getattr(raw, "content", raw))
    if isinstance(raw, schema):
        return raw
    if isinstance(raw, dict):
        return schema.model_validate(raw)
    return schema.model_validate_json(getattr(raw, "content", raw))


class FileInvestigator:
    investigation_path = "app.py"
    provider = "offline-fixture"
    model = "file-investigator"

    def profile(self):
        return SimpleNamespace(require=lambda *_: None, supports=lambda _: False)

    def with_tools(self, tools):
        assert {"read_file", "report_investigation"}.issubset({tool["name"] for tool in tools})

        def generate(messages, *, continuation):
            if len(messages) == 2:
                return ModelResponse(tool_calls=[evidence_call("read-1", paths=[self.investigation_path])])
            return ModelResponse(tool_calls=[report_call("evidence-1")])

        return SimpleNamespace(generate_sync=generate)
