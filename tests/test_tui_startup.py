from __future__ import annotations

import asyncio
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import httpx
import pytest
from textual.widgets import Static, TabbedContent
from typer.testing import CliRunner

from mana_agent.chat.attachments import ChatAttachment
from mana_agent.chat.history import ChatHistory
from mana_agent.commands import chat_cli, main_cli
from mana_agent.commands.cli import app as cli
from mana_agent.config.session import ConfigurationDraft
from mana_agent.coding.facade import UnifiedCodingAgentFacade
from mana_agent.gateway.chat_gateway import RichChatContext
from mana_agent.gateway.config import ChatGatewayConfig
from mana_agent.llm.discovery import ModelDiscoveryService
from mana_agent.llm.registry import ModelCapabilityRegistry
from mana_agent.services.chat_session_history import ChatSessionHistory
from mana_agent.startup_timing import mark_startup
from mana_agent.tui.app import ManaChatApp
from mana_agent.tui.configuration_app import ManaConfigurationApp
from mana_agent.tui.startup import TuiRuntime
from mana_agent.workspaces.service import WorkspaceService


@pytest.fixture(autouse=True)
def mana_home(monkeypatch, tmp_path):
    monkeypatch.setenv("MANA_HOME", str(tmp_path / "profile"))


@pytest.mark.parametrize("arguments", [[], ["--chat"], ["chat"]])
def test_terminal_entry_opens_tui_without_constructing_runtime(monkeypatch, arguments):
    def unexpected(*args, **kwargs):
        pytest.fail("runtime work ran before the TUI launched")

    launched = []
    checks = []
    warmups = []
    monkeypatch.setattr(main_cli, "_is_interactive_terminal", lambda: True)
    monkeypatch.setattr(chat_cli, "_is_interactive_terminal", lambda: True)
    monkeypatch.setattr(chat_cli, "ensure_setup", lambda **kwargs: checks.append(kwargs))
    monkeypatch.setattr(chat_cli, "AgentChatGateway", unexpected)
    monkeypatch.setattr(WorkspaceService, "open_chat_session", unexpected)
    monkeypatch.setattr("mana_agent.memory.service.create_memory_backend", unexpected)
    monkeypatch.setattr("mana_agent.model_routing.repository.RepositoryMetadataInspector.inspect", unexpected)
    monkeypatch.setattr(chat_cli, "_warm_public_model_catalog", lambda: warmups.append(True))
    monkeypatch.setattr("mana_agent.tui.app.run_chat_tui", lambda **kwargs: launched.append(kwargs))
    result = CliRunner().invoke(cli, arguments)
    assert result.exit_code == 0, result.exception
    assert len(checks) == 1
    assert len(launched) == 1
    assert callable(launched[0]["runtime_factory"])
    assert warmups == [True]


def test_interactive_runtime_persists_the_session_on_first_submission(tmp_path, monkeypatch):
    launches = []
    opened_sessions = []

    class Gateway:
        def __init__(self, root, *, config, settings):
            assert root == tmp_path.resolve()
            self.config = config

        def get_stack(self):
            return SimpleNamespace(tool_worker_client=None)

        def set_index_dirs(self, **kwargs):
            pass

        def create_session(self, *, frontend, session_id):
            assert frontend == "tui"
            assert session_id == self.config.session_id
            opened_sessions.append(WorkspaceService().store.get_session(session_id))

        def close_session(self, session_id):
            pass

    monkeypatch.setattr(chat_cli, "AgentChatGateway", Gateway)
    monkeypatch.setattr(chat_cli, "_warm_public_model_catalog", lambda: None)
    monkeypatch.setattr("mana_agent.tui.app.run_chat_tui", lambda **kwargs: launches.append(kwargs))
    chat_cli._launch_interactive_chat(root_dir=str(tmp_path), config=ChatGatewayConfig(auto_index_missing=False),
                                     initial_prompt=None, ephemeral_index=False, planning_mode=False)

    launch, = launches
    assert not opened_sessions
    runtime = launch["runtime_factory"](Event(), None)
    assert runtime is not None
    try:
        session, = opened_sessions
        assert session.session_id == launch["composer_session_id"] == runtime.session_id
        assert session.status == "active"
    finally:
        runtime.close()
    assert WorkspaceService().store.get_session(session.session_id).status == "closed"


def fake_runtime(app, closed):
    return TuiRuntime(
        SimpleNamespace(get_rich_context=lambda _: RichChatContext(chat_service=None)),
        "session_fixture",
        lambda: closed.append(app._gateway_session_id),
    )


def test_tui_keeps_early_message_and_attachments_through_retry(tmp_path, monkeypatch, caplog):
    async def run():
        started = Event()
        release = Event()
        calls = []
        turns = asyncio.Queue()
        closed = []

        def prepare(cancelled, model):
            calls.append(model)
            if len(calls) == 1:
                started.set()
                assert release.wait(timeout=5)
                mark_startup("settings_ready")
                raise RuntimeError("provider offline")
            return fake_runtime(app, closed)

        app = ManaChatApp(history=ChatHistory(), repo_root=tmp_path, runtime_factory=prepare)
        monkeypatch.setattr(app, "_attach_session_events", lambda session_id: None)
        monkeypatch.setattr(app, "_handle_real_turn_guarded", turns.put)
        async with app.run_test() as pilot:
            await pilot.press("h", "i")
            assert app.input.value == "hi"
            assert calls == []
            attachment = ChatAttachment("first", "notes.txt", "text/plain", 1, "document", "/fixture")
            app.attachment_bar.add_attachment(attachment)
            await pilot.press("enter")
            assert await asyncio.to_thread(started.wait, 2)
            assert app.input.value == ""
            assert "Preparing" in app._startup_text
            assert [event.content for event in app.history.get_events() if event.__class__.__name__ == "UserMessageEvent"] == ["hi"]
            await pilot.pause()
            assert "Preparing" in str(app.chat_log.live.renderable)
            assert turns.empty()
            release.set()
            await asyncio.wait_for(app.workers.wait_for_complete(), timeout=3)
            assert "setup failed" in app._startup_text
            assert "TUI runtime setup failed after settings_ready: RuntimeError" in caplog.text
            assert "provider offline" not in caplog.text
            assert app.input.value == ""
            assert [event.content for event in app.history.get_events() if event.__class__.__name__ == "UserMessageEvent"] == ["hi"]
            assert not app.attachment_bar.attachments
            assert app._startup_input is not None
            assert app._startup_input.attachments == (attachment,)

            await pilot.press("/", "r", "e", "t", "r", "y", "enter")
            turn = await asyncio.wait_for(turns.get(), timeout=3)
            assert turn.content == "hi"
            assert [row["attachment_id"] for row in turn.attachments] == ["first"]
            assert not app.attachment_bar.attachments
            assert app.input.value == ""
            assert len(calls) == 2
            assert turns.empty()
            assert [event.content for event in app.history.get_events() if event.__class__.__name__ == "UserMessageEvent"] == ["hi"]
        assert len(closed) == 1

    asyncio.run(run())


@pytest.mark.parametrize("quit_during_startup", [False, True])
def test_cancel_prevents_late_dispatch_and_releases_runtime(tmp_path, monkeypatch, quit_during_startup):
    async def run():
        started = Event()
        closed = []
        close_finished = Event()
        turns = asyncio.Queue()

        def prepare(cancelled, model):
            started.set()
            assert cancelled.wait(3)
            runtime = fake_runtime(app, closed)

            def close():
                runtime.close()
                close_finished.set()

            return TuiRuntime(runtime.gateway, runtime.session_id, close)

        app = ManaChatApp(history=ChatHistory(), repo_root=tmp_path, runtime_factory=prepare)
        monkeypatch.setattr(app, "_handle_real_turn_guarded", turns.put)
        async with app.run_test() as pilot:
            await pilot.press("x", "enter")
            assert await asyncio.to_thread(started.wait, 2)
            assert app.input.value == ""
            assert [event.content for event in app.history.get_events() if event.__class__.__name__ == "UserMessageEvent"] == ["x"]
            if quit_during_startup:
                app.action_quit()
            else:
                await pilot.press("escape")
                await asyncio.wait_for(app.workers.wait_for_complete(), timeout=3)
                assert app.input.value == "x"
                assert not [event for event in app.history.get_events() if event.__class__.__name__ == "UserMessageEvent"]
        assert app.gateway is None
        assert turns.empty()
        assert await asyncio.to_thread(close_finished.wait, 2)
        assert closed == [None]

    asyncio.run(run())


def test_setup_checks_github_only_when_tab_opens(monkeypatch):
    async def run():
        started = asyncio.Event()
        cancelled = asyncio.Event()

        async def check():
            started.set()
            try:
                await asyncio.Future()
            finally:
                cancelled.set()

        monkeypatch.setattr(ManaConfigurationApp, "_github_cli_status", staticmethod(check))
        app = ManaConfigurationApp()
        async with app.run_test(size=(300, 45)) as pilot:
            tabs = app.query_one(TabbedContent)
            await pilot.pause()
            assert tabs.active in {"overview", "providers"}
            assert not started.is_set()
            assert await pilot.click(tabs.get_tab("github"))
            await asyncio.wait_for(started.wait(), timeout=3)
            assert str(app.query_one("#github-status", Static).renderable) == "GitHub CLI status pending"
            assert await pilot.click(tabs.get_tab("overview"))
            await pilot.pause()
            assert tabs.active == "overview"
        assert cancelled.is_set()

    asyncio.run(run())


def test_setup_discovers_selected_models_inline_without_a_capability_tab(monkeypatch):
    async def run():
        started = asyncio.Event()
        release = asyncio.Event()

        async def inspect(_service, **request):
            assert request["selections"]["high-model"].model == "fixture-model"
            started.set()
            await release.wait()
            return {"diagnostics": {"fast-model": "Unsupported: Tool calling. Choose another model for this role."},
                    "refresh_at": None}

        monkeypatch.setattr("mana_agent.tui.configuration_app.inspect_selected_models", inspect)
        values = {"MANA_AI_PROVIDER": "openai", "OPENAI_API_KEY": "fixture-key", "OPENAI_CHAT_MODEL": "fixture-model"}
        app = ManaConfigurationApp(draft=ConfigurationDraft(original=dict(values), values=values))
        async with app.run_test(size=(200, 40)) as pilot:
            tabs = app.query_one(TabbedContent)
            assert len(app.query("#model-capabilities")) == 0
            await pilot.click(tabs.get_tab("models"))
            await asyncio.wait_for(started.wait(), 3)
            diagnostic = app.query_one("#fast-model-diagnostic", Static)
            assert not diagnostic.display
            release.set()
            await pilot.pause()
            assert diagnostic.display
            assert "Unsupported: Tool calling" in str(diagnostic.renderable)
            assert not app.query_one("#high-model-diagnostic", Static).display

    asyncio.run(run())


def test_resume_history_reads_only_requested_tail(tmp_path, monkeypatch):
    history = ChatSessionHistory("session_fixture")
    path = history.path()
    path.parent.mkdir(parents=True)
    path.write_bytes((b'{"role":"assistant","content":"' + b"a" * 100 + b'"}\n') * 8_000)
    history.append(role="user", content="final\u2028line", turn_id="turn_fixture")
    read_text = Path.read_text

    def no_full_read(self, *args, **kwargs):
        assert self != path
        return read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", no_full_read)
    rows = history.list(limit=2)
    assert len(rows) == 2
    assert rows[-1].content == "final\u2028line"


def test_resume_paints_while_history_and_gateway_are_pending(tmp_path, monkeypatch):
    async def run():
        history_started = Event()
        release_history = Event()
        gateway_started = Event()
        release_gateway = Event()
        restored = []
        closed = []

        def load_transcript():
            history_started.set()
            assert release_history.wait(3)
            return [{"content": "Earlier message", "role": "assistant"}]

        def prepare(cancelled, model):
            gateway_started.set()
            assert release_gateway.wait(3)
            return fake_runtime(app, closed)

        app = ManaChatApp(
            history=ChatHistory(), repo_root=tmp_path, runtime_factory=prepare,
            transcript_loader=load_transcript,
        )
        monkeypatch.setattr(app, "_replace_timeline", restored.extend)
        monkeypatch.setattr(app, "_attach_session_events", lambda session_id: None)
        async with app.run_test() as pilot:
            assert await asyncio.to_thread(history_started.wait, 2)
            await pilot.press("x")
            assert app.input.value == "x"
            assert not gateway_started.is_set()
            release_history.set()
            assert await asyncio.to_thread(gateway_started.wait, 2)
            assert restored == [{"content": "Earlier message", "role": "assistant"}]
            release_gateway.set()
            await asyncio.wait_for(app.workers.wait_for_complete(), timeout=3)
            assert app._gateway_session_id == "session_fixture"
            assert app.input.value == "x"

    asyncio.run(run())


def test_coding_facade_defers_native_engine_until_requested(tmp_path):
    engine = SimpleNamespace()
    calls = []

    def make_engine():
        calls.append("initialized")
        return engine

    facade = UnifiedCodingAgentFacade(
        repo_root=tmp_path, routing_authority=object(), internal_engine_factory=make_engine,
    )
    assert calls == []
    assert facade.get_internal_engine() is engine
    assert facade.get_internal_engine() is engine
    assert calls == ["initialized"]


def test_metadata_refresh_coalesces_and_queries_only_configured_details(tmp_path, monkeypatch):
    async def run():
        calls = []

        async def respond(request):
            calls.append((request.headers["authorization"], request.url.path))
            if request.url.path == "/v1/models":
                return httpx.Response(200, json={"data": [{"id": "a"}, {"id": "b"}, {"id": "unrelated"}]})
            return httpx.Response(200, json={"id": request.url.path.rsplit("/", 1)[-1]})

        async def catalog():
            return {}

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            service = ModelDiscoveryService(registry=ModelCapabilityRegistry(tmp_path / "registry.json"), client=client)
            service.bind_routing_models([("openai", "a"), ("openai", "b")])
            monkeypatch.setattr(service, "catalog", catalog)
            settings = dict(provider="openai", base_url="https://provider.example/v1", default_headers={}, query_params={})
            a, b = await asyncio.gather(
                service.refresh_metadata(**settings, api_key="fixture-one", model_id="a"),
                service.refresh_metadata(**settings, api_key="fixture-one", model_id="b"),
            )
            assert [profile.model_id for profile in a] == [profile.model_id for profile in b] == ["a", "b"]
            await service.refresh_metadata(**settings, api_key="fixture-two", model_id="a")
        assert sorted(calls) == [
            (f"Bearer fixture-{revision}", path)
            for revision in ("one", "two")
            for path in ("/v1/models", "/v1/models/a", "/v1/models/b")
        ]

    asyncio.run(run())


def test_metadata_refresh_has_a_total_deadline(tmp_path, monkeypatch):
    async def run():
        monkeypatch.setattr("mana_agent.llm.discovery._REFRESH_DEADLINE_SECONDS", 0.05)
        cancelled = asyncio.Event()
        service = ModelDiscoveryService(registry=ModelCapabilityRegistry(tmp_path / "registry.json"))

        async def slow_discovery(**kwargs):
            try:
                await asyncio.Future()
            finally:
                cancelled.set()

        monkeypatch.setattr(service, "discover", slow_discovery)
        with pytest.raises((TimeoutError, asyncio.TimeoutError), match="timed out after"):
            await service.refresh_metadata(
                provider="openai", base_url="https://provider.example/v1", api_key="fixture", model_id="a",
            )
        assert cancelled.is_set()

    asyncio.run(run())
