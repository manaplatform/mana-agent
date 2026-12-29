import json

import pytest

from mana_agent.context_cost.artifact_store import ArtifactAccessError, ContextArtifactStore
from mana_agent.context_cost.selection import (
    HISTORICAL_CONTEXT, RealtimeCodingContext, select_context, utility_weights,
)
from mana_agent.llm.messages import (
    AssistantMessage, SystemMessage, ToolResultMessage, UserMessage, validate_conversation,
)


def _read(call_id, path, text, *, sha="a" * 64, stale=False, caller=None):
    call = {"id": call_id, "name": "read_file", "args": {"path": path}, "caller": caller}
    result = {"ok": not stale, "stale": stale, "source_evidence": {
        "path": path, "sha256": sha, "start_line": 1, "end_line": 15,
    }, "content": text}
    return AssistantMessage(tool_calls=[call]), ToolResultMessage(
        json.dumps(result), tool_call_id=call_id, caller=caller,
    )


def _select(messages, *, prefix=0, budget=800, retain=None, mandatory=False, weights=None):
    return select_context(
        messages, context=RealtimeCodingContext(
            focus="Locate current app.py", relevant_paths=frozenset({"app.py"}),
            source_tools=frozenset({"read_file"}), retain=retain, mandatory_only=mandatory,
        ), prefix=prefix, budget=budget, fixed_tokens=0,
        count=lambda message: len(message.model_dump_json()),
        weights=utility_weights(weights or {}),
    )


def test_adaptive_selection_preserves_provider_prefix_and_group_correlation():
    call, result = _read("accepted", "app.py", "accepted payload", caller={"type": "programmatic", "id": "program"})
    pending = [SystemMessage("fixed policy"), UserMessage("current scope"), call, result]
    history = UserMessage("archived context " * 500, message_id=HISTORICAL_CONTEXT)
    messages = [*pending, history, *_read("first", "other.py", "current output")]
    selected = _select(messages, prefix=3, budget=1, mandatory=True)
    validate_conversation(selected.messages)
    assert selected.messages == [*pending, *messages[-2:]]
    assert all(selected.messages[i] is pending[i] for i in range(len(pending)))
    assert selected.reasons == {"confirmed_capacity_retry": 1}


@pytest.mark.parametrize("budget", [10000, 500])
def test_retained_content_never_rewrites_the_accepted_prefix(budget):
    from mana_agent.llm.engine import _conversation_fingerprint

    calls = [SystemMessage("policy"), UserMessage("goal")]
    for identity in ("accepted", "new"):
        assistant, result = _read(identity, "app.py", "")
        payload = json.loads(result.content)
        payload.pop("content")
        payload.update(start_line=1, end_line=1, omitted_ranges=[[1, 1]])
        calls.extend([assistant, result.model_copy(update={"content": json.dumps(payload)})])
    prefix = _conversation_fingerprint(calls[:4])
    selected = select_context(
        calls, context=RealtimeCodingContext(
            focus="app.py", relevant_paths=frozenset({"app.py"}), source_tools=frozenset({"read_file"}),
            retained_source=({"path": "app.py", "sha256": "a" * 64, "start_line": 1,
                              "end_line": 1, "content": "current\n"},),
        ), prefix=4, budget=budget, fixed_tokens=0, count=lambda message: len(message.model_dump_json()),
        weights=utility_weights({}),
    )
    assert _conversation_fingerprint(selected.messages[:4]) == prefix
    assert json.loads(selected.messages[-1].content)["content"] == "current\n"
    validate_conversation(selected.messages)


def test_adaptive_selection_deduplicates_revision_bound_groups_and_keeps_distinct_evidence():
    messages = [SystemMessage("fixed policy"), UserMessage("current scope")]
    messages.extend(_read("duplicate", "app.py", "same bytes"))
    messages.extend(_read("current-app", "app.py", "same bytes"))
    messages.extend(_read("different-range-output", "app.py", "different observation"))
    messages.extend(_read("different-file", "helper.py", "same bytes"))
    messages.extend(_read("superseded", "old.py", "outdated material", stale=True))
    messages.extend(_read("most-recent", "current.py", "result needed by next provider call"))
    selected = _select(messages, budget=sum(len(m.model_dump_json()) for m in messages) - 5)
    validate_conversation(selected.messages)
    assert {m.tool_call_id for m in selected.messages if m.role == "tool"} == {
        "current-app", "different-range-output", "different-file", "most-recent",
    }
    assert selected.reasons == {"superseded_observation": 1, "duplicate_observation": 1}


def test_adaptive_selection_compacts_history_with_a_scoped_lossless_artifact(tmp_path):
    store = ContextArtifactStore(tmp_path)
    scope = {"session_id": "session", "repository_id": "repository", "workspace_id": "workspace"}
    content = "\n".join(f"Historical detail {i}" for i in range(300))
    history = UserMessage(content, message_id=HISTORICAL_CONTEXT)
    projection = _select(
        [SystemMessage("fixed policy"), history, UserMessage("current scope")],
        budget=1450, retain=lambda value: store.put(value, content_type="json", **scope).artifact_id,
    )
    assert projection.reasons == {"lossless_projection": 1}
    assert projection.artifact_writes == 1
    reference = projection.messages[1].content.split()[-1]
    original, _ = store.verified_content(reference, **scope)
    assert json.loads(original)["content"] == content
    with pytest.raises(ArtifactAccessError):
        store.verified_content(reference, **(scope | {"workspace_id": "different"}))


def test_adaptive_selection_rejects_invalid_weights_and_keeps_the_fast_path():
    with pytest.raises(ValueError, match="known signals"):
        utility_weights({"invented": 1})
    with pytest.raises(ValueError, match="finite"):
        utility_weights({"freshness": float("nan")})
    messages = [SystemMessage("fixed policy"), UserMessage("goal")]
    selected = _select(messages, budget=10000)
    assert selected.messages is messages
    assert selected.before == selected.after and selected.reasons == {}


def test_adaptive_selection_fences_a_settled_call_missing_from_projected_history():
    from mana_agent.llm.engine import NativeLLMEngine
    from mana_agent.llm.errors import InvalidResponseError
    from mana_agent.llm.types import InferenceRequest, ModelResponse

    engine = NativeLLMEngine(provider="openai", model="fixture", api_key="offline",
                             base_url="https://fixture.invalid", endpoint="chat_completions")
    request = InferenceRequest(provider="openai", model="fixture", messages=[UserMessage("current scope")])
    context = RealtimeCodingContext(focus="scope", settled_call_ids=frozenset({"earlier"}))
    context.prior_call_ids = context.settled_call_ids
    repeated = ModelResponse(tool_calls=[{"id": "earlier", "name": "read_file", "args": {"path": "app.py"}}])
    with pytest.raises(InvalidResponseError) as error:
        engine._complete(request, repeated, "", 0, realtime_context=context)
    assert error.value.reason_code == "tool_call_id_reused"
