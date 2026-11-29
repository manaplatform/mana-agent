from __future__ import annotations

from mana_agent.config.user_config import load_user_config
from mana_agent.llm.types import ModelResponse, StreamEvent
from mana_agent.multi_agent.runtime.qna_chain import QnAChain
from mana_agent.runtime.desktop import _public_answer_prefix
from mana_agent.runtime.protocol import RuntimePreferences
from mana_agent.runtime.workspace_preferences import read_preferences, save_preferences


def test_model_and_coding_preferences_share_existing_config(tmp_path, monkeypatch):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    values = read_preferences() | {"provider": "openai", "model": "unit-model", "engine": "internal"}
    save_preferences(RuntimePreferences.model_validate(values))
    stored = load_user_config()
    assert stored["MANA_PRIMARY_MODEL"] == "openai/unit-model"
    assert stored["coding_engine"]["mode"] == "internal"
    assert read_preferences()["model"] == "unit-model"


def test_answer_preview_excludes_private_segments_and_secret_fragments():
    protected = ("secret-value-only-for-test",)
    text = "Visible answer. <analysis>hidden reasoning</analysis> " + protected[0] + " text " * 45
    preview = _public_answer_prefix(text, protected)
    assert preview.startswith("Visible answer.")
    assert "hidden reasoning" not in preview and protected[0] not in preview
    assert "unfinished" not in _public_answer_prefix("public " * 40 + "<think>unfinished", protected)


def test_conversation_publishes_provider_assistant_deltas_and_keeps_final_response(monkeypatch):
    chain = QnAChain(api_key="fixture", model="fixture", provider="openai")

    class Profile:
        def supports(self, name):
            return name == "streaming"

    async def stream(_messages):
        yield StreamEvent(type="summary", request_id="x", sequence=1, delta="private")
        yield StreamEvent(type="text.delta", request_id="x", sequence=2, delta="Visible")
        yield StreamEvent(type="completed", request_id="x", sequence=3, response=ModelResponse(content="Visible answer"))

    monkeypatch.setattr(chain.llm, "profile", Profile)
    monkeypatch.setattr(chain.llm, "stream", stream)
    captured = []
    assert chain.chat("Question", on_answer_delta=captured.append) == "Visible answer"
    assert captured == ["Visible"]
