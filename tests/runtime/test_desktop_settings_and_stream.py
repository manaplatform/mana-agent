from __future__ import annotations

from contextlib import closing
from types import SimpleNamespace

import pytest

from mana_agent.config.catalog_service import ProviderConnectionFailedError
from mana_agent.config.inference_provider import resolve_inference_connection
from mana_agent.config.session import ConfigurationDraft
from mana_agent.config.user_config import load_model_cache, load_user_config, save_effective_user_config, save_user_secrets
from mana_agent.llm.types import ModelResponse, StreamEvent
from mana_agent.multi_agent.runtime.qna_chain import QnAChain
from mana_agent.runtime import desktop, protocol as p
from mana_agent.runtime.workspace_preferences import read_preferences, save_preferences


def test_model_and_coding_preferences_share_existing_config(tmp_path, monkeypatch):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    values = read_preferences() | {
        "provider": "nvidia", "model": "nvidia/main", "coding_model": "nvidia/coding", "engine": "internal",
    }
    save_preferences(p.RuntimePreferences.model_validate(values))
    stored = load_user_config()
    assert stored["MANA_PRIMARY_MODEL"] == "nvidia/nvidia/main"
    assert stored["MANA_CONFIGURED_PROVIDERS"] == ["nvidia", "openai"]
    assert stored["coding_engine"]["mode"] == "internal"
    assert read_preferences()["model"] == "nvidia/main"
    configure = ConfigurationDraft.load()
    assert configure.values["OPENAI_CODING_PLANNER_MODEL"] == "nvidia/coding"
    assert configure.values["OPENAI_TOOL_WORKER_MODEL"] == "nvidia/main"

    with pytest.raises(ValueError, match="Choose a Main model"):
        save_preferences(p.RuntimePreferences.model_validate(read_preferences() | {"provider": "xai", "model": " "}))
    assert load_user_config() == stored


def test_desktop_catalog_reuses_the_selected_providers_configure_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    key = "fixture-nvidia-key-from-configure"
    configure = ConfigurationDraft.load()
    configure.values["NVIDIA_BASE_URL"] = "https://nvidia.example.test/v1"
    configure.set_secret("NVIDIA_API_KEY", key)
    configure.set_models(provider="nvidia", high="nvidia/main", coding="", fast="")
    configure.save()

    def fetch(*, provider, base_url, api_key, timeout_seconds):
        assert (provider, base_url, api_key) == ("nvidia", "https://nvidia.example.test/v1", key)
        assert timeout_seconds > 0
        return [
            {"id": "nvidia/main", "output_modalities": ["text"]},
            {"id": "fixture-image", "output_modalities": ["image"]},
            {"id": "nvidia/disabled", "output_modalities": ["text"], "deprecated": True},
        ]

    monkeypatch.setattr("mana_agent.tui.model_picker.fetch_provider_models", fetch)
    warmups = []
    monkeypatch.setattr(desktop.ModelDiscoveryService, "warm_public_catalog", lambda _service: warmups.append(True))
    runtime = desktop.DesktopRuntime()
    settings = runtime.settings_read(p.Parameters())
    assert settings["provider"] == "nvidia"
    assert next(item for item in settings["providers"] if item["id"] == "nvidia")["configured"]
    assert key not in repr(settings)
    assert runtime.settings_read(p.Parameters()) == settings
    assert warmups == [True]
    catalog = runtime.settings_models(p.ModelCatalogRequest(provider="nvidia"))
    assert catalog["provider"] == "nvidia"
    assert [item["id"] for item in catalog["models"]] == ["nvidia/main"]
    assert "text_generation" in catalog["models"][0]["capabilities"]
    assert load_model_cache("nvidia", "https://nvidia.example.test/v1") is not None

    with pytest.raises(ValueError, match="Save a provider key for Anthropic"):
        runtime.settings_models(p.ModelCatalogRequest(provider="anthropic"))

    def failed_fetch(**_kwargs):
        raise ProviderConnectionFailedError(f"Timed out with provider credential {key}")

    monkeypatch.setattr("mana_agent.tui.model_picker.fetch_provider_models", failed_fetch)
    with pytest.raises(ValueError, match="Timed out") as error:
        runtime.settings_models(p.ModelCatalogRequest(provider="nvidia"))
    assert key not in str(error.value)


def test_desktop_provider_url_preserves_saved_keys_and_refreshes_the_selected_catalog(tmp_path, monkeypatch):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    monkeypatch.setattr(desktop.ModelDiscoveryService, "warm_public_catalog", lambda _: None)
    save_effective_user_config({
        "MANA_AI_PROVIDER": "custom",
        "OPENAI_BASE_URL": "https://openai-proxy.example.test/v1",
        "OPENAI_API_KEY": "fixture-openai-key",
        "OPENROUTER_API_KEY": "fixture-openrouter-key",
        "CUSTOM_BASE_URL": "https://custom.example.test/compatible-mode/v1",
        "CUSTOM_API_KEY": "fixture-custom-key",
    }, merge=False)
    secrets_before = (tmp_path / "secrets.toml").read_text()
    seen = []

    def fetch(*, provider, base_url, api_key, timeout_seconds):
        seen.append((provider, base_url, api_key))
        return [{"id": "fixture-chat", "output_modalities": ["text"]}]

    monkeypatch.setattr("mana_agent.tui.model_picker.fetch_provider_models", fetch)
    with closing(desktop.DesktopRuntime()) as runtime:
        status = runtime.settings_read(p.Parameters())
        providers = {item["id"]: item for item in status["providers"]}
        assert providers["openai"]["base_url"] == "https://openai-proxy.example.test/v1"
        assert all(providers[provider]["configured"] for provider in ("custom", "openai", "openrouter"))
        assert "fixture-custom-key" not in repr(status)

        change = p.ProviderURL(provider="openai", base_url=providers["openai"]["default_base_url"] + "/",
                               previous_base_url=providers["openai"]["base_url"])
        assert runtime.settings_provider_url(change) == {"saved": True}
        assert (tmp_path / "secrets.toml").read_text() == secrets_before
        assert runtime.settings_read(p.Parameters())["provider"] == "custom"
        with pytest.raises(ValueError, match="API URL changed"):
            runtime.settings_provider_url(change)
        for provider in ("openai", "openrouter", "custom"):
            runtime.settings_models(p.ModelCatalogRequest(provider=provider))
            connection = resolve_inference_connection(desktop.Settings(), provider=provider)
            assert seen[-1] == (provider, connection.base_url, connection.api_key)

    assert seen == [
        ("openai", "https://api.openai.com/v1", "fixture-openai-key"),
        ("openrouter", "https://openrouter.ai/api/v1", "fixture-openrouter-key"),
        ("custom", "https://custom.example.test/compatible-mode/v1", "fixture-custom-key"),
    ]


@pytest.mark.parametrize("value", [
    "file:///tmp/provider", "https://user:secret@fixture.test/v1", "https://fixture.test/v1?key=secret",
    "https://fixture.test/v1#token", "https://fixture.test:99999/v1",
])
def test_desktop_rejects_invalid_provider_urls(tmp_path, monkeypatch, value):
    monkeypatch.setenv("MANA_HOME", str(tmp_path))
    runtime = desktop.DesktopRuntime()
    try:
        with pytest.raises(ValueError, match="Enter an HTTP or HTTPS API base URL"):
            runtime.settings_provider_url(p.ProviderURL(
                provider="openai", base_url=value, previous_base_url="https://api.openai.com/v1",
            ))
        assert not load_user_config()
    finally:
        runtime.close()


def test_chat_model_override_uses_explicit_provider_and_reloads_shared_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("MANA_HOME", str(tmp_path / "home"))
    configure = ConfigurationDraft.load()
    configure.set_models(provider="openrouter", high="anthropic/saved-main", coding="", fast="")
    configure.set_secret("OPENAI_API_KEY", "fixture-openai-key")
    configure.set_secret("OPENROUTER_API_KEY", "fixture-openrouter-key")
    configure.set_secret("NVIDIA_API_KEY", "fixture-nvidia-key")
    configure.save()
    gateways = []

    class Gateway:
        def __init__(self, root, *, config, settings):
            self.config = config
            self.settings = settings
            gateways.append(self)

        def create_session(self, **kwargs):
            pass

        def close_session(self, **kwargs):
            pass

        def process_turn(self, *_args, **_kwargs):
            return SimpleNamespace(answer="ok", error=None, mode="auto", changed_files=[],
                                   warnings=[], execution_id=None, checkpoint_available=False, payload={})

    monkeypatch.setattr(desktop, "AgentChatGateway", Gateway)
    warmups = []
    monkeypatch.setattr(desktop.ModelDiscoveryService, "warm_public_catalog", lambda _service: warmups.append(True))
    runtime = desktop.DesktopRuntime()
    monkeypatch.setattr(runtime, "_root", lambda _project: tmp_path)
    monkeypatch.setattr(runtime, "_session", lambda _params: None)
    turn = {"project": "project", "session": "session_example", "turn": "turn", "text": "Hello"}
    with pytest.raises(ValueError, match="Choose a model"):
        runtime.execution_start(p.Start(**turn, provider="openai"))
    assert not gateways
    assert warmups == []

    runtime.execution_start(p.Start(**turn))
    assert warmups == [True]
    assert gateways[-1].config.model is None
    assert not gateways[-1].config.pin_models
    assert gateways[-1].settings.mana_ai_provider == "openrouter"

    runtime.execution_start(p.Start(**turn, provider="openai", model="gpt-fixture"))
    assert gateways[-1].config.model == "gpt-fixture"
    assert gateways[-1].settings.mana_ai_provider == "openai"

    runtime.execution_start(p.Start(**turn, provider="openrouter", model="openai/gpt-fixture"))
    assert gateways[-1].config.model == "openrouter/openai/gpt-fixture"
    assert gateways[-1].settings.mana_ai_provider == "openrouter"

    runtime.execution_start(p.Start(**turn, provider="openrouter", model="openrouter/auto"))
    assert gateways[-1].config.model == "openrouter/openrouter/auto"

    override = p.Start(**turn, provider="nvidia", model="nvidia/nemotron-fixture")
    runtime.execution_start(override)
    assert gateways[-1].config.model == "nvidia/nvidia/nemotron-fixture"
    assert gateways[-1].settings.mana_ai_provider == "nvidia"

    previous = gateways[-1]
    runtime.execution_start(override)
    assert gateways[-1] is previous
    save_user_secrets({"NVIDIA_API_KEY": "fixture-replacement-key"})
    runtime.execution_start(override)
    assert gateways[-1] is not previous
    assert gateways[-1].settings.nvidia_api_key == "fixture-replacement-key"


def test_answer_preview_excludes_private_segments_and_secret_fragments():
    protected = ("secret-value-only-for-test",)
    text = "Visible answer. <analysis>hidden reasoning</analysis> " + protected[0] + " text " * 45
    preview = desktop._public_answer_prefix(text, protected)
    assert preview.startswith("Visible answer.")
    assert "hidden reasoning" not in preview and protected[0] not in preview
    assert "unfinished" not in desktop._public_answer_prefix("public " * 40 + "<think>unfinished", protected)


def test_cancel_scopes_to_the_active_desktop_entry_decision(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    monkeypatch.setenv("MANA_HOME", str(tmp_path / "home"))
    runtime = desktop.DesktopRuntime()
    entered = Event()

    class Gateway:
        settings = SimpleNamespace()

        def process_turn(self, *_args, entry_routing_control, **_kwargs):
            entry_routing_control.begin()
            entered.set()
            assert entry_routing_control.cancelled.wait(5)
            return SimpleNamespace(answer="Run cancelled", error="cancelled", mode="cancelled", changed_files=[],
                                   warnings=[], execution_id=None, checkpoint_available=False, payload={})

    monkeypatch.setattr(runtime, "_root", lambda _project: tmp_path)
    monkeypatch.setattr(runtime, "_session", lambda _params: None)
    monkeypatch.setattr(runtime, "_gateway", lambda *args, **kwargs: Gateway())
    target = {"project": "project", "session": "session_example", "turn": "turn"}
    with ThreadPoolExecutor(max_workers=1) as executor:
        run = executor.submit(runtime.execution_start, p.Start(**target, text="ping"))
        assert entered.wait(5)
        with pytest.raises(ValueError, match="no longer active"):
            runtime.execution_cancel(p.Execution(**(target | {"turn": "wrong-turn"})))
        assert runtime.execution_cancel(p.Execution(**target)) == {"cancelled": True}
        assert run.result(timeout=5)["error"] == "cancelled"
    with pytest.raises(ValueError, match="no longer active"):
        runtime.execution_cancel(p.Execution(**target))


def test_desktop_titles_use_redacted_text_and_preserve_manual_names(tmp_path, monkeypatch):
    monkeypatch.setenv("MANA_HOME", str(tmp_path / "home"))
    root = tmp_path / "project"
    root.mkdir()
    runtime = desktop.DesktopRuntime()
    project = runtime.project_open(p.OpenProject(directory=str(root)))["id"]
    settings = desktop.Settings(OPENAI_API_KEY="fixture-title-provider")
    messages = []
    renamed = None

    class Model:
        def decide_sync(self, prompt, schema, **kwargs):
            messages.append(prompt[-1].content)
            assert kwargs["decision_timeout"] == 10
            if renamed:
                runtime.sessions.rename(renamed, "My manual title")
            return schema(title="Project release notes")

    monkeypatch.setattr("mana_agent.llm.engine.create_model", lambda **kwargs: Model())
    try:
        session = runtime.session_create(p.Workspace(project=project))["session_id"]
        runtime._generate_title(p.Session(project=project, session=session),
                                "Summarize the release. api_key=fixture-title-provider", settings, "fixture")
        assert runtime.projects.get_session(session).title == "Project release notes"
        assert "fixture-title-provider" not in messages[-1]
        assert "[REDACTED]" in messages[-1]

        renamed = runtime.session_create(p.Workspace(project=project))["session_id"]
        runtime._generate_title(p.Session(project=project, session=renamed), "Explain the build", settings, "fixture")
        assert runtime.projects.get_session(renamed).title == "My manual title"
        runtime._generate_title(p.Session(project=project, session=renamed), "Leave this alone", settings, "fixture")
        assert len(messages) == 2
    finally:
        runtime.close()


def test_conversation_publishes_provider_assistant_deltas_and_keeps_final_response(monkeypatch):
    chain = QnAChain(api_key="fixture", model="fixture", provider="openai")

    class Profile:
        def supports(self, name):
            return name == "streaming"

    async def stream(_messages, **_kwargs):
        yield StreamEvent(type="summary", request_id="x", sequence=1, delta="private")
        yield StreamEvent(type="text.delta", request_id="x", sequence=2, delta="Visible")
        yield StreamEvent(type="completed", request_id="x", sequence=3, response=ModelResponse(content="Visible answer"))

    monkeypatch.setattr(chain.llm, "profile", Profile)
    monkeypatch.setattr(chain.llm, "stream", stream)
    captured = []
    assert chain.chat("Question", on_answer_delta=captured.append) == "Visible answer"
    assert captured == ["Visible"]


def test_conversation_streams_when_context_tools_are_bound(monkeypatch):
    from mana_agent.llm.tools import ToolBinding

    chain = QnAChain(api_key="fixture", model="fixture", provider="openai")

    class Profile:
        def supports(self, name):
            return name in {"streaming", "tool_call_streaming"}

    async def stream(_messages, **_kwargs):
        yield StreamEvent(type="text.delta", request_id="x", sequence=1, delta="Pong")
        yield StreamEvent(type="completed", request_id="x", sequence=2, response=ModelResponse(content="Pong"))

    def retrieve(query: str = "", max_turns: int = 1, **_extra):
        return {"turns": []}

    tool = ToolBinding.from_callable(
        func=retrieve,
        name="conversation_context_read",
        description="Read history",
        input_model={"type": "object", "properties": {"query": {"type": "string"}, "max_turns": {"type": "integer"}}},
    )
    monkeypatch.setattr(chain.llm, "profile", Profile)
    monkeypatch.setattr(chain.llm, "stream", stream)
    monkeypatch.setattr(chain.llm, "with_tools", lambda tools, **_kwargs: chain.llm)
    captured = []
    assert chain.chat("ping", context_tools=[tool], on_answer_delta=captured.append) == "Pong"
    assert captured == ["Pong"]


def test_conversation_does_not_stream_without_verified_support(monkeypatch):
    chain = QnAChain(api_key="fixture", model="fixture", provider="openai")

    class Profile:
        def supports(self, name):
            return False

    def generate_sync(_messages, **_kwargs):
        return ModelResponse(content="Pong")

    async def stream(_messages, **_kwargs):
        raise AssertionError("unknown streaming evidence must not start a stream")
        yield  # pragma: no cover

    monkeypatch.setattr(chain.llm, "profile", Profile)
    monkeypatch.setattr(chain.llm, "generate_sync", generate_sync)
    monkeypatch.setattr(chain.llm, "stream", stream)
    captured = []
    assert chain.chat("ping", on_answer_delta=captured.append) == "Pong"
    assert captured == []
