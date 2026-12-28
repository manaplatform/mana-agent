from __future__ import annotations

import shutil
import os
import asyncio
from datetime import datetime, timezone
from typing import Any

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Collapsible, Footer, Header, Input, Label, Select, Static, Switch, TabbedContent, TabPane
from textual.worker import WorkerFailed

from mana_agent.config.catalog_service import (
    ModelCatalogService,
    ModelListFetchFailedError,
    ProviderAuthenticationFailedError,
    ProviderConnectionFailedError,
    ProviderValidationError,
)
from mana_agent.config.inference_provider import credentials_from_mapping
from mana_agent.config.model_catalog import ModelPurpose, filter_models, search_models
from mana_agent.config.provider_registry import PROVIDERS, provider_credential_env_names, split_qualified_model_id
from mana_agent.config.selected_model_capabilities import (
    TEXT_REQUIREMENTS, TOOL_REQUIREMENTS, SelectedModel, inspect_selected_models,
)
from mana_agent.config.session import ConfigurationDraft
from mana_agent.config.user_config import migrate_legacy_config
from mana_agent.llm.discovery import ModelDiscoveryService
from mana_agent.search.registry import SEARCH_PROVIDERS
from mana_agent.tui.theme import ManaThemeApp


_MODEL_ROLES = ("role-main", "role-head", "role-planner", "role-coding", "role-verifier", "role-reviewer",
                "role-tool", "role-summarizer")
_MEDIA_MODEL_SETTINGS = {
    "media-image": ("media-image-model", ("output_image",)),
    "media-voice": ("media-voice-model", ("text_to_speech",)),
    "media-video": ("media-video-model", ("output_video",)),
    "live": ("live-model", ("realtime",)),
    "media-transcription": ("media-transcription-model", ("speech_to_text",)),
}
_MODEL_SETTINGS = {"high-model", "coding-model", "fast-model", "live-delegation-model", *_MODEL_ROLES,
                   *(selector for selector, _ in _MEDIA_MODEL_SETTINGS.values())}


def validate_memory_connection(values: dict[str, Any]) -> None:
    from mana_agent.memory import MemoryConfig, MemoryService

    config = MemoryConfig.load(values)

    async def check() -> None:
        service = MemoryService(config=config)
        try:
            health = await service.healthcheck()
            if not health.healthy:
                raise ValueError(health.detail or health.status.value)
        finally:
            await service.close()

    asyncio.run(check())


def validate_search_connection(values: dict[str, Any]) -> None:
    from mana_agent.search.web_provider import ConfiguredWebSearchProvider

    provider = str(values.get("MANA_WEB_SEARCH_PROVIDER") or "")
    if not provider:
        raise ValueError("Select a web search provider first.")
    client = ConfiguredWebSearchProvider(
        provider=provider,
        api_key=str(values.get("MANA_WEB_SEARCH_API_KEY") or ""),
        endpoint=str(values.get("MANA_WEB_SEARCH_ENDPOINT") or ""),
        engine_id=str(values.get("MANA_WEB_SEARCH_ENGINE_ID") or ""),
        timeout_seconds=int(values.get("MANA_SEARCH_TIMEOUT_SECONDS") or 15),
    )
    client.search_sync("Mana-Agent connection test", max_results=1)


def validate_github_connection(values: dict[str, Any]) -> str:
    from mana_agent.search.config import github_credential
    from mana_agent.search.github_provider import GitHubSearchProvider

    source = str(values.get("MANA_GITHUB_CREDENTIAL_SOURCE") or "disabled")
    if source == "disabled":
        raise ValueError("Select a GitHub credential source first.")
    token = github_credential(
        source,
        str(values.get("MANA_GITHUB_SECRET_REF") or ""),
        str(values.get("MANA_GITHUB_TOKEN") or ""),
    )
    return GitHubSearchProvider(token=token, credential_source=source).verify_account()["username"]


class DiscardChangesScreen(ModalScreen[bool]):
    def compose(self) -> ComposeResult:
        with Vertical(id="discard-dialog"):
            yield Label("Discard unsaved configuration changes?")
            with Horizontal(classes="actions"):
                yield Button("Keep editing", id="keep-editing", variant="primary")
                yield Button("Discard", id="discard", variant="error")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "discard")


class ManaConfigurationApp(ManaThemeApp[bool]):
    """Full-screen configuration editor; credentials never enter widget output."""

    TITLE = "Mana-Agent Configuration"
    _first_frame_stage = "setup_first_frame"
    CSS = """
    Header, Footer { background: $panel; color: $accent; }
    TabbedContent { height: 1fr; }
    TabPane { padding: 1 2; overflow-y: auto; }
    .section-title { text-style: bold; color: $accent; margin-bottom: 1; }
    .hint { color: $text-muted; margin-bottom: 1; }
    .status { min-height: 1; color: $text; margin: 1 0; }
    Input, Select { margin-bottom: 1; }
    .actions { height: 3; dock: bottom; align-horizontal: right; }
    .actions Button { margin-left: 1; }
    #discard-dialog { width: 60; height: 9; padding: 1 2; border: round $border; background: $panel; }
    #overview-grid { padding: 1; border: round $border-blurred; }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancel"), Binding("ctrl+s", "save", "Save")]

    def __init__(self, *, draft: ConfigurationDraft | None = None, catalog_service: ModelCatalogService | None = None) -> None:
        super().__init__()
        migrate_legacy_config()
        self.draft = draft or ConfigurationDraft.load()
        self.catalog_service = catalog_service or ModelCatalogService()
        self._model_discovery = ModelDiscoveryService()
        self._model_capability_timer = None
        self._model_capability_generation = 0
        self._tested_model_connection: tuple[str, str, str] | None = None
        self._force_model_refresh = False
        self.saved = False
        self._models: list[Any] = []
        self._github_status_loaded = False
        self._current_provider = str(self.draft.values.get("MANA_AI_PROVIDER") or "openai")
        self._provider_validated = bool(
            self._provider_api_key(self.draft.original, str(self.draft.original.get("MANA_AI_PROVIDER") or "openai"))
            and self._provider_base_url(self.draft.original, str(self.draft.original.get("MANA_AI_PROVIDER") or "openai"))
            and self.draft.original.get("OPENAI_CHAT_MODEL")
        )
        self._search_validated = bool(
            not self.draft.original.get("MANA_SEARCH_ENABLE_WEB")
            or (
                self.draft.original.get("MANA_WEB_SEARCH_PROVIDER")
                and self.draft.original.get("MANA_WEB_SEARCH_API_KEY")
            )
        )
        self._github_validated = bool(
            not self.draft.original.get("MANA_SEARCH_ENABLE_GITHUB")
            or self.draft.original.get("MANA_GITHUB_CREDENTIAL_SOURCE") not in (None, "", "disabled")
        )
        self._memory_validated = str(self.draft.original.get("MANA_MEMORY_MODE") or "internal") == "internal"

    def _memory_provider(self) -> str:
        mode = str(self.query_one("#memory-mode", Select).value) if self.is_mounted else str(self.draft.values.get("MANA_MEMORY_MODE") or "internal")
        if mode == "internal":
            return "mana"
        if self.is_mounted:
            return str(self.query_one("#memory-provider", Select).value or "mem0")
        return str(self.draft.values.get("MANA_MEMORY_PROVIDER") or "mem0")

    def _memory_secret_placeholder(self, provider: str) -> str:
        key_name = "SUPERMEMORY_API_KEY" if provider == "supermemory" else "MEM0_API_KEY"
        return "Configured •••••••• (leave blank to preserve)" if self.draft.values.get("MANA_MEMORY_SECRET_REF") or self.draft.values.get(key_name) else "Not configured"

    def compose(self) -> ComposeResult:
        values = self.draft.values
        media = values.get("media") if isinstance(values.get("media"), dict) else {}
        image_media = media.get("image") if isinstance(media.get("image"), dict) else {}
        voice_media = media.get("voice") if isinstance(media.get("voice"), dict) else {}
        video_media = media.get("video") if isinstance(media.get("video"), dict) else {}
        live_config = values.get("live") if isinstance(values.get("live"), dict) else {}
        transcription_media = media.get("transcription") if isinstance(media.get("transcription"), dict) else {}
        provider_id = str(values.get("MANA_AI_PROVIDER") or "openai")
        provider_options = [(item.display_name, item.id) for item in PROVIDERS.all()]
        search_options = [("Disabled", "disabled"), *((item.display_name, item.id) for item in SEARCH_PROVIDERS)]
        github_source = str(values.get("MANA_GITHUB_CREDENTIAL_SOURCE") or "disabled")
        yield Header()
        with TabbedContent(initial="overview"):
            with TabPane("Overview", id="overview"):
                yield Static(self._overview_text(), id="overview-grid")
                yield Static("Use Continue or the tabs to review every section. Secrets are stored separately and never displayed.", classes="hint")
            with TabPane("Provider", id="providers"):
                yield Label("Inference provider", classes="section-title")
                yield Select(provider_options, value=provider_id, id="provider-select", allow_blank=False)
                yield Input(value=self._provider_base_url(values, provider_id), placeholder="https://api.example.com/v1", id="provider-base-url")
                yield Input(password=True, placeholder=self._secret_placeholder(self._provider_secret_name(provider_id)), id="provider-api-key")
                yield Input(value=str(values.get("MANA_PROVIDER_DISPLAY_NAME") or ""), placeholder="Custom provider display name (optional)", id="provider-display-name")
                with Horizontal(classes="actions-inline"):
                    yield Button("Test", id="test-provider", variant="primary")
                    yield Button("Remove credential", id="remove-provider-secret", variant="warning")
                yield Static("Not tested", id="provider-status", classes="status")
            with TabPane("Model routing", id="models"):
                high_opts = self._initial_model_options("OPENAI_CHAT_MODEL")
                high_val = self._initial_model_value("OPENAI_CHAT_MODEL", high_opts)
                coding_opts = self._initial_model_options("OPENAI_CODING_PLANNER_MODEL")
                coding_val = self._initial_model_value("OPENAI_CODING_PLANNER_MODEL", coding_opts)
                fast_opts = self._initial_model_options("OPENAI_TOOL_WORKER_MODEL")
                fast_val = self._initial_model_value("OPENAI_TOOL_WORKER_MODEL", fast_opts)
                yield Label("Recommended logical levels", classes="section-title")
                yield Static("Choose the Main, Coding and Tool models.", classes="hint")
                yield Select(high_opts, value=high_val, id="high-model", allow_blank=True)
                yield self._model_diagnostic("high-model")
                yield Select(coding_opts, value=coding_val, id="coding-model", allow_blank=True)
                yield self._model_diagnostic("coding-model")
                yield Select(fast_opts, value=fast_val, id="fast-model", allow_blank=True)
                yield self._model_diagnostic("fast-model")
                yield Static(self._role_mapping_text(), id="role-mapping")
                with Collapsible(title="Advanced role mappings"):
                    for selector, setting in zip(_MODEL_ROLES, ("MANA_MODEL_MAIN", "MANA_MODEL_HEAD_DECISION",
                        "MANA_MODEL_PLANNER", "MANA_MODEL_CODING", "MANA_MODEL_VERIFIER", "MANA_MODEL_REVIEWER",
                        "MANA_MODEL_TOOL", "MANA_MODEL_SUMMARIZER")):
                        current = str(values.get(setting) or "MODEL_LEVEL_3_HIGH_REASONING")
                        yield Select(self._role_options(setting), value=current, id=selector, allow_blank=False)
                        yield self._model_diagnostic(selector)
            with TabPane("Image generation", id="media-image"):
                yield Switch(value=bool(image_media.get("enabled", False)), id="media-image-enabled")
                yield Label("Enable image generation", classes="hint")
                yield Static(self._active_provider_text(), id="media-image-active-provider", classes="hint")
                yield Input(placeholder="Search compatible image models", id="media-image-search")
                yield Select(self._media_model_options(image_media, "gpt-image-1", purpose="image"), id="media-image-model", allow_blank=False)
                yield self._model_diagnostic("media-image-model")
                yield Input(value=str(image_media.get("timeout_seconds") or 120), placeholder="Timeout seconds", id="media-image-timeout")
                yield Input(value=str(image_media.get("max_output_bytes") or 52428800), placeholder="Maximum output bytes", id="media-image-max-bytes")
                yield Input(value=str((image_media.get("defaults") or {}).get("size") or "1024x1024"), placeholder="Default size", id="media-image-default-size")
                yield Input(value=str((image_media.get("defaults") or {}).get("aspect_ratio") or "1:1"), placeholder="Default aspect ratio (e.g. 1:1, 16:9)", id="media-image-default-aspect-ratio")
                yield Input(value=str((image_media.get("defaults") or {}).get("quality") or "auto"), placeholder="Default quality", id="media-image-default-quality")
                yield Input(value=str((image_media.get("defaults") or {}).get("output_format") or "png"), placeholder="Default format", id="media-image-default-format")
            with TabPane("Voice generation", id="media-voice"):
                yield Switch(value=bool(voice_media.get("enabled", False)), id="media-voice-enabled")
                yield Label("Enable voice/audio generation", classes="hint")
                yield Static(self._active_provider_text(), id="media-voice-active-provider", classes="hint")
                yield Input(placeholder="Search compatible voice models", id="media-voice-search")
                yield Select(self._media_model_options(voice_media, "gpt-4o-mini-tts", purpose="voice"), id="media-voice-model", allow_blank=False)
                yield self._model_diagnostic("media-voice-model")
                yield Input(value=str(voice_media.get("timeout_seconds") or 120), placeholder="Timeout seconds", id="media-voice-timeout")
                yield Input(value=str(voice_media.get("max_output_bytes") or 52428800), placeholder="Maximum output bytes", id="media-voice-max-bytes")
                yield Input(value=str((voice_media.get("defaults") or {}).get("voice") or "alloy"), placeholder="Default voice", id="media-voice-default")
                yield Input(value=str((voice_media.get("defaults") or {}).get("output_format") or "mp3"), placeholder="Default format", id="media-voice-default-format")
                yield Input(value=str((voice_media.get("defaults") or {}).get("speed") or 1.0), placeholder="Default speed", id="media-voice-default-speed")
            with TabPane("Video generation", id="media-video"):
                yield Switch(value=bool(video_media.get("enabled", False)), id="media-video-enabled")
                yield Label("Enable video generation", classes="hint")
                yield Static(self._active_provider_text(), id="media-video-active-provider", classes="hint")
                yield Input(placeholder="Search compatible video models", id="media-video-search")
                yield Select(self._media_model_options(video_media, "sora-2", purpose="video"), id="media-video-model", allow_blank=False)
                yield self._model_diagnostic("media-video-model")
                yield Input(value=str(video_media.get("timeout_seconds") or 600), placeholder="Timeout seconds", id="media-video-timeout")
                yield Input(value=str(video_media.get("max_output_bytes") or 524288000), placeholder="Maximum output bytes", id="media-video-max-bytes")
                yield Input(value="" if video_media.get("max_duration_seconds") is None else str(video_media.get("max_duration_seconds")), placeholder="Maximum duration seconds (optional)", id="media-video-max-duration")
                yield Input(value=str((video_media.get("defaults") or {}).get("duration_seconds") or 4), placeholder="Default duration seconds", id="media-video-default-duration")
                yield Input(value=str((video_media.get("defaults") or {}).get("resolution") or "720x1280"), placeholder="Default resolution", id="media-video-default-resolution")
            with TabPane("Live", id="live"):
                yield Switch(value=bool(live_config.get("enabled", False)), id="live-enabled")
                yield Label("Enable realtime voice interaction (mana-agent live)", classes="hint")
                yield Static(self._active_provider_text(), id="live-active-provider", classes="hint")
                yield Input(placeholder="Search compatible realtime models", id="live-model-search")
                yield Select(self._media_model_options(live_config, "gpt-4o-realtime-preview", purpose="realtime", config_key="realtime_model"), id="live-model", allow_blank=False)
                yield self._model_diagnostic("live-model")
                yield Label("Realtime voice model (e.g. gpt-4o-realtime-preview, gpt-live)", classes="hint")
                yield Input(placeholder="Search delegation model for code/tasks", id="live-delegation-model-search")
                yield Select(self._media_model_options(live_config, "", purpose="agent", config_key="delegation_model", allow_none=True), id="live-delegation-model", allow_blank=True)
                yield self._model_diagnostic("live-delegation-model")
                yield Label("Delegation model for code/backend tasks (e.g. gpt-4o, o3, gpt-5.6-luna)", classes="hint")
                yield Select(
                    [("Alloy", "alloy"), ("Ash", "ash"), ("Ballad", "ballad"),
                     ("Coral", "coral"), ("Echo", "echo"), ("Sage", "sage"),
                     ("Shimmer", "shimmer"), ("Verse", "verse")],
                    value=str(live_config.get("voice") or "alloy"),
                    id="live-voice", allow_blank=False,
                )
                yield Label("Voice for Live responses", classes="hint")
                yield Select(
                    [("Server VAD (recommended)", "server"), ("Disabled (push-to-talk)", "disabled")],
                    value=str(live_config.get("vad_mode") or "server"),
                    id="live-vad", allow_blank=False,
                )
                yield Label("Voice activity detection mode", classes="hint")
                yield Input(
                    value=str(live_config.get("turn_detection_silence_ms") or 500),
                    placeholder="Silence duration before turn ends (ms)",
                    id="live-silence-ms",
                )
            with TabPane("Transcription", id="media-transcription"):
                yield Switch(value=bool(transcription_media.get("enabled", False)), id="media-transcription-enabled")
                yield Label("Enable speech-to-text transcription", classes="hint")
                yield Static(self._active_provider_text(), id="media-transcription-active-provider", classes="hint")
                yield Input(placeholder="Search compatible transcription models", id="media-transcription-search")
                yield Select(self._media_model_options(transcription_media, "", purpose="transcription"), id="media-transcription-model", allow_blank=False)
                yield self._model_diagnostic("media-transcription-model")
            with TabPane("Coding runtime", id="coding-runtime"):
                yield Label("Coding backend", classes="section-title")
                ce_val = values.get("coding_engine")
                mode_from_ce = ce_val.get("mode") if isinstance(ce_val, dict) else None
                raw_mode = str(values.get("MANA_CODING_BACKEND") or mode_from_ce or "codex").strip().lower()
                backend_val = "internal" if raw_mode == "internal" else "codex"
                yield Select(
                    [
                        ("Codex (External)", "codex"),
                        ("Internal (Mana Native)", "internal"),
                    ],
                    value=backend_val,
                    id="coding-backend",
                    allow_blank=False,
                )
                yield Static(
                    "Select the active coding engine: Codex (External) or Internal (Mana-Agent Native with Programmatic Tool Calling).",
                    id="coding-backend-hint",
                    classes="hint",
                )
                yield Label("Adaptive multi-agent (opt-in)", classes="section-title")
                yield Switch(value=bool(values.get("MANA_ADAPTIVE_MULTI_AGENT_ENABLED")), id="adaptive-multi-agent")
                yield Switch(value=bool(values.get("MANA_AGENT_CONSULTATION_ENABLED")), id="agent-consultation")
                yield Switch(value=bool(values.get("MANA_AGENT_BROADCAST_ENABLED")), id="agent-broadcast")
                yield Static(
                    "Leave these off for the current default concurrency. Enable the 1/4/8 topology only after reviewing the operator runbook.",
                    id="adaptive-multi-agent-hint",
                    classes="hint",
                )
            with TabPane("Memory", id="memory"):
                yield Label("Memory mode", classes="section-title")
                yield Select(
                    [("Internal", "internal"), ("External", "external")],
                    value=str(values.get("MANA_MEMORY_MODE") or "internal"),
                    id="memory-mode",
                    allow_blank=False,
                )
                yield Static("Internal memory is locally managed by Mana-Agent and remains the default.", id="memory-hint", classes="hint")
                yield Select(
                    [("Mem0", "mem0"), ("Supermemory", "supermemory")],
                    value=(
                        str(values.get("MANA_MEMORY_PROVIDER") or "mem0")
                        if str(values.get("MANA_MEMORY_PROVIDER") or "mem0") in {"mem0", "supermemory"}
                        else "mem0"
                    ),
                    id="memory-provider",
                    allow_blank=False,
                )
                yield Input(password=True, placeholder="External memory API key (stored securely)", id="memory-api-key")
                yield Input(value=str(values.get("MEM0_ORG_ID") or ""), placeholder="Organization ID (optional)", id="mem0-org-id")
                yield Input(value=str(values.get("MEM0_PROJECT_ID") or ""), placeholder="Project ID (optional)", id="mem0-project-id")
                yield Input(value=str(values.get("MEM0_BASE_URL") or ""), placeholder="Custom base URL (optional)", id="mem0-base-url")
                yield Button("Test memory", id="test-memory", variant="primary")
                yield Static("Local memory ready", id="memory-status", classes="status")
            with TabPane("Web search", id="search"):
                yield Switch(value=bool(values.get("MANA_SEARCH_ENABLE_WEB", False)), id="search-enabled")
                yield Label("Enable web search", classes="hint")
                yield Select(search_options, value=str(values.get("MANA_WEB_SEARCH_PROVIDER") or "disabled"), id="search-provider", allow_blank=False)
                yield Input(password=True, placeholder=self._secret_placeholder("MANA_WEB_SEARCH_API_KEY"), id="search-api-key")
                yield Input(value=str(values.get("MANA_WEB_SEARCH_ENGINE_ID") or ""), placeholder="Engine ID (Google CSE only)", id="search-engine-id")
                yield Input(value=str(values.get("MANA_WEB_SEARCH_ENDPOINT") or ""), placeholder="Custom endpoint (custom provider only)", id="search-endpoint")
                with Horizontal(classes="actions-inline"):
                    yield Button("Test", id="test-search", variant="primary")
                    yield Button("Remove credential", id="remove-search-secret", variant="warning")
                yield Static("Not tested", id="search-status", classes="status")
            with TabPane("GitHub", id="github"):
                yield Switch(value=bool(values.get("MANA_SEARCH_ENABLE_GITHUB", False)), id="github-search-enabled")
                yield Label("Enable GitHub search", classes="hint")
                yield Switch(value=bool(values.get("MANA_GITHUB_METADATA_ENABLED", False)), id="github-metadata-enabled")
                yield Label("Enable repository metadata access", classes="hint")
                yield Select(
                    [("Disabled", "disabled"), ("GitHub CLI authentication", "gh_cli"), ("Manual token", "token"), ("Environment secret reference", "environment"), ("Stored credential reference", "reference")],
                    value=github_source,
                    id="github-source",
                    allow_blank=False,
                )
                yield Input(password=True, placeholder=self._secret_placeholder("MANA_GITHUB_TOKEN"), id="github-token")
                yield Input(value=str(values.get("MANA_GITHUB_SECRET_REF") or ""), placeholder="Environment variable name or stored credential reference", id="github-secret-ref")
                with Horizontal(classes="actions-inline"):
                    yield Button("Test", id="test-github", variant="primary")
                    yield Button("Remove credential", id="remove-github-secret", variant="warning")
                yield Static("GitHub CLI status pending", id="github-status", classes="status")
            with TabPane("Protocols", id="protocols"):
                yield Label("Agent Client Protocol", classes="section-title")
                yield Switch(value=bool(values.get("MANA_ACP_ENABLED", True)), id="acp-enabled")
                yield Label("Enable ACP stdio support", classes="hint")
                yield Input(value=str(values.get("MANA_ACP_ALLOWED_ROOTS") or ""), placeholder="Additional allowed roots (comma-separated)", id="acp-roots")
                yield Switch(value=bool(values.get("MANA_ACP_MCP_FORWARDING", True)), id="acp-mcp-forwarding")
                yield Label("Allow per-session MCP forwarding", classes="hint")
                yield Label("Agent2Agent 1.0", classes="section-title")
                yield Switch(value=bool(values.get("MANA_A2A_SERVER_ENABLED", False)), id="a2a-server-enabled")
                yield Label("Enable authenticated A2A server", classes="hint")
                yield Input(value=str(values.get("MANA_A2A_HOST") or "127.0.0.1"), placeholder="Bind host", id="a2a-host")
                yield Input(value=str(values.get("MANA_A2A_PORT") or 8766), placeholder="Port", id="a2a-port")
                yield Input(value=str(values.get("MANA_A2A_PUBLIC_BASE_URL") or ""), placeholder="https://agent.example", id="a2a-public-url")
                yield Input(password=True, placeholder=self._secret_placeholder("MANA_A2A_SERVER_TOKEN"), id="a2a-token")
                yield Input(value=str(values.get("MANA_A2A_ENABLED_SKILLS") or ""), placeholder="Enabled skill IDs (comma-separated)", id="a2a-skills")
                yield Input(value=str(values.get("MANA_A2A_MAX_CONCURRENT_TASKS") or 4), placeholder="Maximum concurrent tasks", id="a2a-concurrency")
                yield Switch(value=bool(values.get("MANA_A2A_DELEGATION_ENABLED", False)), id="a2a-delegation-enabled")
                yield Label("Enable explicitly authorized remote delegation", classes="hint")
                yield Input(value=str(values.get("MANA_A2A_MAX_DELEGATION_DEPTH") or 3), placeholder="Maximum delegation depth", id="a2a-depth")
            with TabPane("Computer control", id="computer-control"):
                computer = values.get("computer_control") if isinstance(values.get("computer_control"), dict) else {}
                yield Label("Local desktop automation", classes="section-title")
                yield Switch(value=bool(computer.get("enabled", False)), id="computer-enabled")
                yield Label("Enable scoped computer-control tools (disabled by default)", classes="hint")
                yield Switch(value=bool(computer.get("allow_remote_control", False)), id="computer-remote")
                yield Label("Allow authenticated remote clients (private-data scopes remain separately disabled)", classes="hint")
                yield Switch(value=bool(computer.get("require_local_confirmation_for_high_risk", True)), id="computer-local-confirmation")
                yield Label("Require trusted local confirmation for high-risk remote actions", classes="hint")
                yield Switch(value=bool(computer.get("audit_enabled", True)), id="computer-audit")
                yield Label("Keep sanitized action audit records (never note/page/clipboard/screenshot content)", classes="hint")
                yield Input(
                    value=",".join(str(item) for item in computer.get("allowed_paths", [])),
                    placeholder="Allowed filesystem roots (comma-separated absolute paths)",
                    id="computer-paths",
                )
                yield Static(
                    "Fine-grained permission decisions and the live supported/unsupported capability matrix are available in Desktop → Computer Control.",
                    classes="hint",
                )
            with TabPane("Review and save", id="review"):
                yield Label("Review", classes="section-title")
                yield Static(self._overview_text(), id="review-summary")
                yield Static("Ctrl+S saves atomically. Existing credentials are preserved when masked fields are left empty.", classes="hint")
        with Horizontal(classes="actions"):
            yield Button("Back", id="back")
            yield Button("Continue", id="continue", variant="primary")
            yield Button("Cancel", id="cancel")
            yield Button("Save", id="save", variant="primary")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#provider-select", Select).focus()
        self._update_memory_fields()

    def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        self._schedule_selected_model_discovery()
        if event.pane.id == "github" and not self._github_status_loaded:
            self._github_status_loaded = True
            self.run_worker(self._load_github_cli_status(), group="github-status")

    @staticmethod
    def _model_diagnostic(selector: str) -> Static:
        widget = Static("", id=f"{selector}-diagnostic", markup=False, classes="status")
        widget.display = False
        return widget

    def _schedule_selected_model_discovery(self) -> None:
        if self._model_capability_timer is not None:
            self._model_capability_timer.stop()
        self._model_capability_generation += 1
        self.workers.cancel_group(self, "selected-model-metadata")
        tab = self.query_one(TabbedContent).active
        if tab != "models" and tab not in _MEDIA_MODEL_SETTINGS:
            return
        generation = self._model_capability_generation

        def start_discovery() -> None:
            self.run_worker(self._discover_selected_models(tab, generation), group="selected-model-metadata", exclusive=True)

        self._model_capability_timer = self.set_timer(0.15, start_discovery)

    def _model_selection(self, tab: str) -> dict[str, SelectedModel]:
        def value(selector: str) -> str:
            return self._select_value(self.query_one(f"#{selector}", Select))

        if tab in _MEDIA_MODEL_SETTINGS:
            selector, required = _MEDIA_MODEL_SETTINGS[tab]
            enabled = self.query_one(f"#{tab}-enabled", Switch).value
            result = {selector: SelectedModel(value(selector), required if enabled else ())}
            if tab == "live":
                result["live-delegation-model"] = SelectedModel(value("live-delegation-model"), TEXT_REQUIREMENTS if enabled else ())
            return result

        coding = TOOL_REQUIREMENTS if value("coding-backend") == "internal" else ()
        main = value("high-model")
        selections = {
            "high-model": SelectedModel(main, TEXT_REQUIREMENTS),
            "coding-model": SelectedModel(value("coding-model") or main, coding),
            "fast-model": SelectedModel(value("fast-model") or main, TOOL_REQUIREMENTS),
        }
        levels = {"MODEL_LEVEL_3_HIGH_REASONING", "MODEL_LEVEL_2_CODING", "MODEL_LEVEL_1_FAST_TOOL"}
        for selector in _MODEL_ROLES:
            selected = value(selector)
            required = {"role-coding": coding, "role-tool": TOOL_REQUIREMENTS}.get(selector, TEXT_REQUIREMENTS)
            selections[selector] = SelectedModel("" if selected in levels else selected, required)
        return selections

    async def _discover_selected_models(self, tab: str, generation: int) -> None:
        provider = self._select_value(self.query_one("#provider-select", Select))
        saved_key, saved_url = credentials_from_mapping(self.draft.original, provider=provider)
        key = self.query_one("#provider-api-key", Input).value.strip() or self._provider_api_key(self.draft.values, provider)
        url = self.query_one("#provider-base-url", Input).value.strip().rstrip("/") or PROVIDERS.get(provider).default_base_url
        selections = self._model_selection(tab)
        grouped: dict[str, dict[str, SelectedModel]] = {}
        for role, selection in selections.items():
            self.query_one(f"#{role}-diagnostic", Static).display = False
            if not selection.model:
                continue
            target, model = (split_qualified_model_id(selection.model, default_provider=provider)
                             if role in _MODEL_ROLES else (provider, selection.model))
            grouped.setdefault(target, {})[role] = SelectedModel(model, selection.required)

        semaphore = asyncio.Semaphore(2)

        async def discover(target: str, assignments: dict[str, SelectedModel]):
            if target != provider:
                target_key, target_url = credentials_from_mapping(self.draft.original, provider=target)
            else:
                target_key, target_url = key, url
                if key and (provider, key, url) not in {(provider, saved_key, saved_url), self._tested_model_connection}:
                    return {"diagnostics": {role: "Test the connection in Provider to check this model’s required capabilities."
                            for role, selection in assignments.items() if selection.required}, "refresh_at": None}
            async with semaphore:
                return await inspect_selected_models(self._model_discovery, provider=target, base_url=target_url,
                    api_key=target_key, selections=assignments, force=self._force_model_refresh)

        results = await asyncio.gather(*(discover(target, assignments) for target, assignments in grouped.items()))
        if generation != self._model_capability_generation:
            return
        if results:
            self._force_model_refresh = False
        for result in results:
            for role, message in result["diagnostics"].items():
                widget = self.query_one(f"#{role}-diagnostic", Static)
                widget.update(message)
                widget.display = True
        refresh_at = min((result["refresh_at"] for result in results if result["refresh_at"]), default=None)
        if refresh_at:
            delay = (datetime.fromisoformat(refresh_at) - datetime.now(timezone.utc)).total_seconds()
            self._model_capability_timer = self.set_timer(max(1, delay), self._schedule_selected_model_discovery)

    async def _load_github_cli_status(self) -> None:
        status = await self._github_cli_status()
        widget = self.query_one("#github-status", Static)
        if str(widget.renderable) == "GitHub CLI status pending":
            widget.update(status)

    def _secret_placeholder(self, key: str) -> str:
        return "Configured •••••••• (leave blank to preserve)" if self.draft.values.get(key) else "Not configured"

    @staticmethod
    def _provider_secret_name(provider: str) -> str:
        return provider_credential_env_names(provider)[0]

    @staticmethod
    def _provider_base_key(provider: str) -> str:
        return provider_credential_env_names(provider)[1]

    def _provider_base_url(self, values: dict[str, Any], provider: str) -> str:
        _api_key, base_url = credentials_from_mapping(values, provider=provider)
        return base_url or PROVIDERS.get(provider).default_base_url

    def _provider_api_key(self, values: dict[str, Any], provider: str) -> str:
        api_key, _base_url = credentials_from_mapping(values, provider=provider)
        return api_key

    @staticmethod
    def _select_value(widget: Select[Any]) -> str:
        val = widget.value
        if val is Select.BLANK or val is None:
            return ""
        s = str(val).strip()
        return "" if s == "<Select.BLANK>" else s

    def _initial_model_options(self, key: str) -> list[tuple[str, str]]:
        provider = getattr(self, "_current_provider", "") or str(self.draft.values.get("MANA_AI_PROVIDER") or "")
        descriptors = self.catalog_service.cached_profiles(provider=provider, base_url=self._provider_base_url(self.draft.values, provider))
        current = str(self.draft.values.get(key) or "").strip()
        return self._inference_model_options(descriptors, current=current)

    def _inference_model_options(self, models: list[Any], *, current: str = "") -> list[tuple[str, str]]:
        options = [("Select an inference model", "")]
        options.extend((model.id, model.id) for model in models if model.available)
        if current and current not in {value for _, value in options}:
            options.append((f"{current} · configured", current))
        return options

    def _initial_model_value(self, key: str, options: list[tuple[str, str]]) -> str:
        current = str(self.draft.values.get(key) or "").strip()
        return current if current in {value for _, value in options} else ""

    def _role_options(self, key: str) -> list[tuple[str, str]]:
        current = str(self.draft.values.get(key) or "MODEL_LEVEL_3_HIGH_REASONING")
        levels = [
            ("High reasoning", "MODEL_LEVEL_3_HIGH_REASONING"),
            ("Coding", "MODEL_LEVEL_2_CODING"),
            ("Fast/tool", "MODEL_LEVEL_1_FAST_TOOL"),
        ]
        if current not in {value for _, value in levels}:
            levels.append((f"Direct: {current}", current))
        return levels

    def _active_provider_text(self, provider: str = "") -> str:
        prov = provider or str(self.draft.values.get("MANA_AI_PROVIDER") or "openai")
        return f"Active provider: {prov} (configured in Provider tab)"

    @staticmethod
    def _media_model_options(
        values: dict[str, Any],
        default: str = "",
        *,
        provider: str = "",
        purpose: str = "image",
        config_key: str = "model",
        allow_none: bool = False,
    ) -> list[tuple[str, str]]:
        from mana_agent.config.model_catalog import ModelCapability
        from mana_agent.config.provider_registry import PROVIDERS
        from mana_agent.config.user_config import load_model_cache

        model = str(
            values.get(config_key)
            or (values.get("realtime_model") if config_key == "model" else values.get("model"))
            or default
        ).strip()
        options: list[tuple[str, str]] = []
        if allow_none:
            options.append(("(Default / Gateway model)", ""))
        if model:
            options.append((f"{model}  · current/manual", model))
        target_provider = provider or str(values.get("provider") or "openai")
        base_url = str(values.get("base_url") or "").strip()
        if not base_url:
            try:
                base_url = PROVIDERS.get(target_provider).default_base_url
            except Exception:
                base_url = ""
        cached = (
            load_model_cache(target_provider, base_url)
            if target_provider and base_url
            else None
        )
        cached_models = cached.models if cached else []
        for item in cached_models:
            if isinstance(item, dict):
                model_id = str(item.get("id") or "").strip()
                caps = item.get("capabilities") or []
                display_name = item.get("name", model_id)
            else:
                model_id = str(item).strip()
                caps = []
                display_name = model_id
            if not model_id:
                continue
            if not caps:
                from mana_agent.config.model_catalog import normalize_capabilities

                norm_caps = normalize_capabilities(target_provider, model_id)
                caps = [c.value for c in norm_caps]
            if purpose == "image" and (
                ModelCapability.IMAGE_GENERATION.value in caps
                or ModelCapability.IMAGE_EDITING.value in caps
            ):
                if model_id != model:
                    options.append((f"{model_id}  · {display_name}", model_id))
            elif purpose == "voice" and (
                ModelCapability.TEXT_TO_SPEECH.value in caps
                or ModelCapability.AUDIO_GENERATION.value in caps
            ):
                if model_id != model:
                    options.append((f"{model_id}  · {display_name}", model_id))
            elif purpose == "video" and ModelCapability.VIDEO_GENERATION.value in caps:
                if model_id != model:
                    options.append((f"{model_id}  · {display_name}", model_id))
            elif purpose == "realtime" and ModelCapability.REALTIME.value in caps:
                if model_id != model:
                    options.append((f"{model_id}  · {display_name}", model_id))
            elif purpose == "transcription" and ModelCapability.SPEECH_TO_TEXT.value in caps:
                if model_id != model:
                    options.append((f"{model_id}  · {display_name}", model_id))
            elif purpose == "agent" and (
                ModelCapability.TEXT_GENERATION.value in caps
                and ModelCapability.REALTIME.value not in caps
            ):
                if model_id != model:
                    options.append((f"{model_id}  · {display_name}", model_id))
        if not options:
            options.append(("No models discovered", ""))
        return options

    def _input_int(self, selector: str, default: int) -> int:
        value = self.query_one(selector, Input).value.strip()
        return int(value) if value else default

    def _optional_input_int(self, selector: str) -> int | None:
        value = self.query_one(selector, Input).value.strip()
        return int(value) if value else None

    def _input_float(self, selector: str, default: float) -> float:
        value = self.query_one(selector, Input).value.strip()
        return float(value) if value else default

    def _overview_text(self) -> str:
        v = self.draft.values
        provider = str(v.get("MANA_AI_PROVIDER") or "openai")
        key_status = "Configured" if self._provider_api_key(v, provider) else "Not configured"
        search = str(v.get("MANA_WEB_SEARCH_PROVIDER") or "Disabled") if v.get("MANA_SEARCH_ENABLE_WEB") else "Disabled"
        github = str(v.get("MANA_GITHUB_CREDENTIAL_SOURCE") or "Disabled")
        memory = f"{v.get('MANA_MEMORY_MODE', 'internal')} / {v.get('MANA_MEMORY_PROVIDER', 'mana')}"
        return (
            f"AI provider       {v.get('MANA_AI_PROVIDER', 'openai')} ({key_status})\n"
            f"Primary model     {v.get('MANA_PRIMARY_MODEL') or v.get('OPENAI_CHAT_MODEL', 'Not selected')}\n"
            f"Web search        {search}\n"
            f"GitHub            {github}\n"
            f"Memory            {memory}"
            f"\nCoding backend    {v.get('MANA_CODING_BACKEND') or 'codex'}"
        )

    def _role_mapping_text(self) -> str:
        return "Main / Head decision / Planner / Reviewer → High reasoning\nCoding / Verifier → Coding\nTool / Summarizer → Fast/tool"

    @staticmethod
    async def _github_cli_status() -> str:
        executable = shutil.which("gh")
        if executable is None:
            return "GitHub CLI not installed"
        process = None
        try:
            process = await asyncio.create_subprocess_exec(
                executable, "auth", "status",
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            )
            await asyncio.wait_for(process.wait(), timeout=5)
        except (OSError, asyncio.TimeoutError):
            return "GitHub CLI status unavailable"
        finally:
            if process is not None and process.returncode is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
                await process.wait()
        return "GitHub CLI authenticated" if process.returncode == 0 else "GitHub CLI installed but not authenticated"

    def _collect(self) -> None:
        provider = str(self.query_one("#provider-select", Select).value)
        base_key = self._provider_base_key(provider)
        self.draft.values.update(
            {
                "MANA_AI_PROVIDER": provider,
                base_key: self.query_one("#provider-base-url", Input).value.strip() or PROVIDERS.get(provider).default_base_url,
                "MANA_PROVIDER_DISPLAY_NAME": self.query_one("#provider-display-name", Input).value.strip(),
                "MANA_SEARCH_ENABLE_WEB": self.query_one("#search-enabled", Switch).value,
                "MANA_WEB_SEARCH_PROVIDER": "" if str(self.query_one("#search-provider", Select).value) == "disabled" else str(self.query_one("#search-provider", Select).value),
                "MANA_WEB_SEARCH_ENGINE_ID": self.query_one("#search-engine-id", Input).value.strip(),
                "MANA_WEB_SEARCH_ENDPOINT": self.query_one("#search-endpoint", Input).value.strip(),
                "MANA_SEARCH_ENABLE_GITHUB": self.query_one("#github-search-enabled", Switch).value,
                "MANA_GITHUB_METADATA_ENABLED": self.query_one("#github-metadata-enabled", Switch).value,
                "MANA_GITHUB_CREDENTIAL_SOURCE": str(self.query_one("#github-source", Select).value),
                "MANA_GITHUB_SECRET_REF": self.query_one("#github-secret-ref", Input).value.strip(),
                "MANA_MEMORY_MODE": str(self.query_one("#memory-mode", Select).value),
                "MANA_MEMORY_PROVIDER": "mana" if str(self.query_one("#memory-mode", Select).value) == "internal" else str(self.query_one("#memory-provider", Select).value),
                "MANA_MEMORY_FALLBACK_TO_INTERNAL": False,
                "MANA_CODING_BACKEND": str(self.query_one("#coding-backend", Select).value),
                "MANA_ADAPTIVE_MULTI_AGENT_ENABLED": bool(self.query_one("#adaptive-multi-agent", Switch).value),
                "MANA_AGENT_CONSULTATION_ENABLED": bool(self.query_one("#agent-consultation", Switch).value),
                "MANA_AGENT_BROADCAST_ENABLED": bool(self.query_one("#agent-broadcast", Switch).value),
                "MANA_CODING_SLOTS": 4 if bool(self.query_one("#adaptive-multi-agent", Switch).value) else 1,
                "MANA_TOOLS_MODEL_SLOTS": 8 if bool(self.query_one("#adaptive-multi-agent", Switch).value) else 0,
                "MANA_CODEX_ENABLED": True,
                "MANA_INTERNAL_CODING_ENABLED": True,
                "MEM0_ORG_ID": self.query_one("#mem0-org-id", Input).value.strip(),
                "MEM0_PROJECT_ID": self.query_one("#mem0-project-id", Input).value.strip(),
                "MEM0_BASE_URL": self.query_one("#mem0-base-url", Input).value.strip(),
                "SUPERMEMORY_BASE_URL": "",
                "MANA_MODEL_MAIN": str(self.query_one("#role-main", Select).value),
                "MANA_MODEL_HEAD_DECISION": str(self.query_one("#role-head", Select).value),
                "MANA_MODEL_PLANNER": str(self.query_one("#role-planner", Select).value),
                "MANA_MODEL_CODING": str(self.query_one("#role-coding", Select).value),
                "MANA_MODEL_VERIFIER": str(self.query_one("#role-verifier", Select).value),
                "MANA_MODEL_REVIEWER": str(self.query_one("#role-reviewer", Select).value),
                "MANA_MODEL_TOOL": str(self.query_one("#role-tool", Select).value),
                "MANA_MODEL_SUMMARIZER": str(self.query_one("#role-summarizer", Select).value),
                "MANA_ACP_ENABLED": self.query_one("#acp-enabled", Switch).value,
                "MANA_ACP_ALLOWED_ROOTS": self.query_one("#acp-roots", Input).value.strip(),
                "MANA_ACP_MCP_FORWARDING": self.query_one("#acp-mcp-forwarding", Switch).value,
                "MANA_A2A_SERVER_ENABLED": self.query_one("#a2a-server-enabled", Switch).value,
                "MANA_A2A_HOST": self.query_one("#a2a-host", Input).value.strip(),
                "MANA_A2A_PORT": int(self.query_one("#a2a-port", Input).value),
                "MANA_A2A_PUBLIC_BASE_URL": self.query_one("#a2a-public-url", Input).value.strip(),
                "MANA_A2A_ENABLED_SKILLS": self.query_one("#a2a-skills", Input).value.strip(),
                "MANA_A2A_MAX_CONCURRENT_TASKS": int(self.query_one("#a2a-concurrency", Input).value),
                "MANA_A2A_DELEGATION_ENABLED": self.query_one("#a2a-delegation-enabled", Switch).value,
                "MANA_A2A_MAX_DELEGATION_DEPTH": int(self.query_one("#a2a-depth", Input).value),
                "MANA_COMPUTER_CONTROL_ENABLED": self.query_one("#computer-enabled", Switch).value,
            }
        )
        existing_computer = self.draft.values.get("computer_control")
        computer = dict(existing_computer) if isinstance(existing_computer, dict) else {}
        computer.update({
            "enabled": self.query_one("#computer-enabled", Switch).value,
            "allow_remote_control": self.query_one("#computer-remote", Switch).value,
            "require_local_confirmation_for_high_risk": self.query_one("#computer-local-confirmation", Switch).value,
            "audit_enabled": self.query_one("#computer-audit", Switch).value,
            "allowed_paths": [
                item.strip()
                for item in self.query_one("#computer-paths", Input).value.split(",")
                if item.strip()
            ],
        })
        self.draft.values["computer_control"] = computer
        coding_backend_val = str(self.query_one("#coding-backend", Select).value)
        ce_mode = "internal" if coding_backend_val == "internal" else "external"
        existing_ce = self.draft.values.get("coding_engine")
        coding_engine = dict(existing_ce) if isinstance(existing_ce, dict) else {}
        coding_engine["mode"] = ce_mode
        self.draft.values["coding_engine"] = coding_engine
        existing_media = self.draft.values.get("media")
        media = dict(existing_media) if isinstance(existing_media, dict) else {}
        image_model = self.query_one("#media-image-model", Select).value
        media["image"] = {
            **(dict(media.get("image") or {}) if isinstance(media.get("image"), dict) else {}),
            "enabled": self.query_one("#media-image-enabled", Switch).value,
            "provider": provider,
            "model": "" if image_model == Select.BLANK else str(image_model or ""),
            "credential_ref": "",
            "base_url": "",
            "timeout_seconds": self._input_int("#media-image-timeout", 120),
            "max_output_bytes": self._input_int("#media-image-max-bytes", 52428800),
            "defaults": {
                "size": self.query_one("#media-image-default-size", Input).value.strip() or "1024x1024",
                "aspect_ratio": self.query_one("#media-image-default-aspect-ratio", Input).value.strip() or "1:1",
                "quality": self.query_one("#media-image-default-quality", Input).value.strip() or "auto",
                "output_format": self.query_one("#media-image-default-format", Input).value.strip() or "png",
            },
        }
        voice_model = self.query_one("#media-voice-model", Select).value
        media["voice"] = {
            **(dict(media.get("voice") or {}) if isinstance(media.get("voice"), dict) else {}),
            "enabled": self.query_one("#media-voice-enabled", Switch).value,
            "provider": provider,
            "model": "" if voice_model == Select.BLANK else str(voice_model or ""),
            "credential_ref": "",
            "base_url": "",
            "timeout_seconds": self._input_int("#media-voice-timeout", 120),
            "max_output_bytes": self._input_int("#media-voice-max-bytes", 52428800),
            "defaults": {
                "voice": self.query_one("#media-voice-default", Input).value.strip() or "alloy",
                "output_format": self.query_one("#media-voice-default-format", Input).value.strip() or "mp3",
                "speed": self._input_float("#media-voice-default-speed", 1.0),
            },
        }
        video_model = self.query_one("#media-video-model", Select).value
        media["video"] = {
            **(dict(media.get("video") or {}) if isinstance(media.get("video"), dict) else {}),
            "enabled": self.query_one("#media-video-enabled", Switch).value,
            "provider": provider,
            "model": "" if video_model == Select.BLANK else str(video_model or ""),
            "credential_ref": "",
            "base_url": "",
            "timeout_seconds": self._input_int("#media-video-timeout", 600),
            "max_output_bytes": self._input_int("#media-video-max-bytes", 524288000),
            "max_duration_seconds": self._optional_input_int("#media-video-max-duration"),
            "defaults": {
                "duration_seconds": self._input_int("#media-video-default-duration", 4),
                "resolution": self.query_one("#media-video-default-resolution", Input).value.strip() or "720x1280",
            },
        }
        # Live config
        live = dict(self.draft.values.get("live") or {}) if isinstance(self.draft.values.get("live"), dict) else {}
        live_model = self.query_one("#live-model", Select).value
        live_delegation = self.query_one("#live-delegation-model", Select).value
        live_model_str = "" if live_model == Select.BLANK else str(live_model or "")
        live_delegation_str = "" if live_delegation in (Select.BLANK, None) else str(live_delegation or "")
        live.update({
            "enabled": self.query_one("#live-enabled", Switch).value,
            "realtime_model": live_model_str,
            "delegation_model": live_delegation_str or None,
            "voice": str(self.query_one("#live-voice", Select).value or "alloy"),
            "vad_mode": str(self.query_one("#live-vad", Select).value or "server"),
            "turn_detection_silence_ms": self._input_int("#live-silence-ms", 500),
        })
        self.draft.values["live"] = live
        media["realtime"] = {
            **(dict(media.get("realtime") or {}) if isinstance(media.get("realtime"), dict) else {}),
            "enabled": live["enabled"],
            "provider": provider,
            "model": live_model_str,
            "credential_ref": "",
            "base_url": "",
        }
        transcription_model = self.query_one("#media-transcription-model", Select).value
        media["transcription"] = {
            **(dict(media.get("transcription") or {}) if isinstance(media.get("transcription"), dict) else {}),
            "enabled": self.query_one("#media-transcription-enabled", Switch).value,
            "provider": provider,
            "model": "" if transcription_model == Select.BLANK else str(transcription_model or ""),
            "credential_ref": "",
            "base_url": "",
        }
        self.draft.values["media"] = media
        self.draft.set_secret(self._provider_secret_name(provider), self.query_one("#provider-api-key", Input).value)
        self.draft.set_secret("MANA_WEB_SEARCH_API_KEY", self.query_one("#search-api-key", Input).value)
        self.draft.set_secret("MANA_GITHUB_TOKEN", self.query_one("#github-token", Input).value)
        self.draft.set_secret("MANA_A2A_SERVER_TOKEN", self.query_one("#a2a-token", Input).value)
        memory_provider = self._memory_provider()
        memory_key = self.query_one("#memory-api-key", Input).value.strip()
        self.draft.values.pop("MEM0_API_KEY", None)
        self.draft.values.pop("SUPERMEMORY_API_KEY", None)
        if memory_key:
            self.draft.values["SUPERMEMORY_API_KEY" if memory_provider == "supermemory" else "MEM0_API_KEY"] = memory_key
        self.draft.set_models(
            provider=provider,
            high=self._select_value(self.query_one("#high-model", Select)),
            coding=self._select_value(self.query_one("#coding-model", Select)),
            fast=self._select_value(self.query_one("#fast-model", Select)),
        )

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id
        if button_id == "test-provider":
            self._collect()
            provider = str(self.draft.values["MANA_AI_PROVIDER"])
            api_key = self._provider_api_key(self.draft.values, provider)
            base_url = self._provider_base_url(self.draft.values, provider)
            status = self.query_one("#provider-status", Static)
            status.update("Testing…")

            def capture_catalog_error(operation: Any) -> Any:
                try:
                    return operation()
                except (
                    ProviderAuthenticationFailedError,
                    ProviderConnectionFailedError,
                    ModelListFetchFailedError,
                    ProviderValidationError,
                ) as exc:
                    return exc

            try:
                models = await self.run_worker(
                    lambda: capture_catalog_error(lambda: self.catalog_service.refresh(
                        provider=provider,
                        base_url=base_url,
                        api_key=api_key,
                        timeout_seconds=int(self.draft.values.get("MANA_SEARCH_TIMEOUT_SECONDS") or 15),
                    )),
                    thread=True,
                    exclusive=True,
                ).wait()
            except WorkerFailed as worker_exc:
                exc = worker_exc.error
                self._provider_validated = False
                if isinstance(exc, ProviderAuthenticationFailedError):
                    status.update(f"Authentication failed: {exc}")
                elif isinstance(exc, ProviderConnectionFailedError):
                    status.update(f"Provider connection failed: {exc}")
                elif isinstance(exc, ModelListFetchFailedError):
                    status.update(f"Model-list fetch failed: {exc}")
                elif isinstance(exc, ProviderValidationError):
                    status.update(f"Validation failed: {exc}")
                else:
                    raise
                return
            except ProviderAuthenticationFailedError as exc:
                self._provider_validated = False
                status.update(f"Authentication failed: {exc}")
                return
            except ProviderConnectionFailedError as exc:
                self._provider_validated = False
                status.update(f"Provider connection failed: {exc}")
                return
            except ModelListFetchFailedError as exc:
                self._provider_validated = False
                status.update(f"Model-list fetch failed: {exc}")
                return
            except ProviderValidationError as exc:
                self._provider_validated = False
                status.update(f"Validation failed: {exc}")
                return
            for error_type, label in (
                (ProviderAuthenticationFailedError, "Authentication failed"),
                (ProviderConnectionFailedError, "Provider connection failed"),
                (ModelListFetchFailedError, "Model-list fetch failed"),
                (ProviderValidationError, "Validation failed"),
            ):
                if isinstance(models, error_type):
                    self._provider_validated = False
                    status.update(f"{label}: {models}")
                    return

            self._models = models
            self._provider_validated = True
            self._tested_model_connection = (provider, api_key, base_url.rstrip("/"))
            self._force_model_refresh = True
            text_models = filter_models(models, ModelPurpose.AGENT)
            embedding_models = filter_models(models, ModelPurpose.EMBEDDING)
            media_models = {
                "#media-image-model": filter_models(models, ModelPurpose.IMAGE),
                "#media-voice-model": filter_models(models, ModelPurpose.VOICE),
                "#media-video-model": filter_models(models, ModelPurpose.VIDEO),
                "#live-model": filter_models(models, ModelPurpose.REALTIME),
                "#media-transcription-model": filter_models(models, ModelPurpose.TRANSCRIPTION),
            }
            for selector in ("#high-model", "#coding-model", "#fast-model"):
                widget = self.query_one(selector, Select)
                current = str(widget.value) if widget.value != Select.BLANK else ""
                options = self._inference_model_options(text_models, current=current)
                widget.set_options(options)
                widget.value = current
            for selector, compatible in media_models.items():
                widget = self.query_one(selector, Select)
                current = str(widget.value) if widget.value != Select.BLANK else ""
                options = [(self._model_label(item), item.id) for item in compatible]
                if not options:
                    options = [("No compatible models discovered", "")]
                elif current and current not in {value for _, value in options}:
                    options.append((f"{current} · manual", current))
                widget.set_options(options)
                widget.value = current if current in {value for _, value in options} else options[0][1]
            delegation_widget = self.query_one("#live-delegation-model", Select)
            current_del = str(delegation_widget.value) if delegation_widget.value not in (Select.BLANK, None) else ""
            del_options = [("(Default / Gateway model)", "")] + [(self._model_label(item), item.id) for item in text_models]
            if current_del and current_del not in {val for _, val in del_options}:
                del_options.append((f"{current_del} · manual", current_del))
            delegation_widget.set_options(del_options)
            delegation_widget.value = current_del if current_del in {val for _, val in del_options} else ""
            status.update(
                f"Connected · {len(text_models)} agent, {len(embedding_models)} embedding, "
                f"{len(media_models['#media-image-model'])} image, "
                f"{len(media_models['#media-voice-model'])} voice, "
                f"{len(media_models['#media-video-model'])} video, "
                f"{len(media_models['#live-model'])} live/realtime, "
                f"{len(media_models['#media-transcription-model'])} transcription model(s)"
            )
            return
        if button_id == "test-memory":
            self._collect()
            status = self.query_one("#memory-status", Static)
            if self.draft.values.get("MANA_MEMORY_MODE") == "internal":
                self._memory_validated = True
                status.update("Healthy · locally managed by Mana-Agent")
                return
            status.update("Testing…")
            try:
                await self.run_worker(lambda: validate_memory_connection(self.draft.values), thread=True, exclusive=True).wait()
            except Exception as exc:
                self._memory_validated = False
                status.update(f"Validation failed: {exc}")
                return
            self._memory_validated = True
            status.update(f"Connected to {self._memory_provider().capitalize()}")
            return
        if button_id in {"remove-provider-secret", "remove-search-secret", "remove-github-secret"}:
            key = {
                "remove-provider-secret": self._provider_secret_name(str(self.draft.values.get("MANA_AI_PROVIDER") or "openai")),
                "remove-search-secret": "MANA_WEB_SEARCH_API_KEY",
                "remove-github-secret": "MANA_GITHUB_TOKEN",
            }[button_id]
            self.draft.remove_secret(key)
            event.button.label = "Credential will be removed"
            if button_id == "remove-provider-secret":
                self.query_one("#provider-api-key", Input).value = ""
                self._schedule_selected_model_discovery()
            return
        if button_id == "test-search":
            self._collect()
            status = self.query_one("#search-status", Static)
            status.update("Testing…")
            try:
                await self.run_worker(lambda: validate_search_connection(self.draft.values), thread=True, exclusive=True).wait()
            except Exception as exc:
                status.update(f"Validation failed: {exc}")
                self._search_validated = False
                return
            self._search_validated = True
            status.update("Connected and ready to use")
            return
        if button_id == "test-github":
            self._collect()
            status = self.query_one("#github-status", Static)
            status.update("Testing…")
            try:
                username = await self.run_worker(lambda: validate_github_connection(self.draft.values), thread=True, exclusive=True).wait()
            except Exception as exc:
                status.update(f"Validation failed: {exc}")
                self._github_validated = False
                return
            self._github_validated = True
            status.update(f"Authenticated as {username}")
            return
        if button_id == "save":
            self.action_save()
        elif button_id == "cancel":
            self.action_cancel()
        elif button_id in {"continue", "back"}:
            tabs = self.query_one(TabbedContent)
            order = [
                "overview",
                "providers",
                "models",
                "media-image",
                "media-voice",
                "media-video",
                "live",
                "media-transcription",
                "coding-runtime",
                "memory",
                "search",
                "github",
                "protocols",
                "computer-control",
                "review",
            ]
            current = order.index(tabs.active)
            tabs.active = order[min(len(order) - 1, current + (1 if button_id == "continue" else -1))]

    @staticmethod
    def _model_label(model: Any) -> str:
        badges = ", ".join(sorted(capability.value.replace("_", " ").title() for capability in model.capabilities))
        return f"{model.id}  · {badges or 'Unknown'}"

    def action_save(self) -> None:
        try:
            self._collect()
            provider = str(self.draft.values.get("MANA_AI_PROVIDER") or "openai")
            api_key = self._provider_api_key(self.draft.values, provider)
            base_url = self._provider_base_url(self.draft.values, provider)
            chat_model = str(self.draft.values.get("OPENAI_CHAT_MODEL") or "").strip()
            if not chat_model:
                raise ValueError("Choose a Main model before saving inference settings.")
            if not self._provider_validated:
                if api_key and base_url and chat_model:
                    self._provider_validated = True
                else:
                    raise ValueError("Test the selected inference provider before saving.")
            if self.draft.values.get("MANA_SEARCH_ENABLE_WEB") and not self._search_validated:
                raise ValueError("Test the selected web search provider before saving.")
            if self.draft.values.get("MANA_SEARCH_ENABLE_GITHUB") and not self._github_validated:
                raise ValueError("Test the selected GitHub authentication before saving.")
            if not self._memory_validated:
                raise ValueError("Test the selected external memory provider before saving.")
            from mana_agent.protocols.common.config import validate_protocol_configuration
            from types import SimpleNamespace
            from mana_agent.coding.selection import resolve_coding_backend

            validate_protocol_configuration(self.draft.values)
            resolve_coding_backend(SimpleNamespace(
                mana_coding_backend=self.draft.values.get("MANA_CODING_BACKEND"),
                mana_codex_enabled=self.draft.values.get("MANA_CODEX_ENABLED"),
                mana_internal_coding_enabled=self.draft.values.get("MANA_INTERNAL_CODING_ENABLED", True),
            ))
            self.draft.save()
        except Exception as exc:
            self.notify(str(exc), title="Configuration not saved", severity="error")
            return
        self.saved = True
        self.exit(True)

    def action_cancel(self) -> None:
        if not self.draft.dirty:
            self.exit(False)
            return
        self.push_screen(DiscardChangesScreen(), self._finish_cancel)

    def _finish_cancel(self, discard: bool | None) -> None:
        if discard:
            self.exit(False)

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "provider-select":
            provider = str(event.value)
            if provider == getattr(self, "_current_provider", ""):
                return
            self._current_provider = provider
            self._provider_validated = False
            self._models = []
            self.draft.values["MANA_AI_PROVIDER"] = provider
            self.query_one("#provider-base-url", Input).value = self._provider_base_url(self.draft.values, provider)
            self.query_one("#provider-api-key", Input).placeholder = self._secret_placeholder(self._provider_secret_name(provider))
            status = self.query_one("#provider-status", Static)
            status.update("Provider changed · test connection to discover models")

            base_url = self._provider_base_url(self.draft.values, provider)
            empty_options = [("Test provider to discover models", "")]
            descriptors = self.catalog_service.cached_or_maintained(provider=provider, base_url=base_url)
            text_models = filter_models(descriptors, ModelPurpose.AGENT)
            text_options = empty_options + [(item.id, item.id) for item in text_models]
            self.query_one("#provider-api-key", Input).value = ""
            for selector in (
                "#high-model",
                "#coding-model",
                "#fast-model",
            ):
                try:
                    w = self.query_one(selector, Select)
                    w.set_options(text_options)
                    w.value = ""
                except Exception:
                    pass

            for selector in (
                "#media-image-model",
                "#media-voice-model",
                "#media-video-model",
                "#live-model",
                "#live-delegation-model",
                "#media-transcription-model",
            ):
                try:
                    w = self.query_one(selector, Select)
                    w.set_options(empty_options)
                    w.value = ""
                except Exception:
                    pass

            for key in (
                "OPENAI_CHAT_MODEL",
                "OPENAI_CODING_PLANNER_MODEL",
                "OPENAI_TOOL_WORKER_MODEL",
                "MODEL_LEVEL_3_HIGH_REASONING",
                "MODEL_LEVEL_2_CODING",
                "MODEL_LEVEL_1_FAST_TOOL",
                "LLM_MODEL",
                "MANA_PRIMARY_MODEL",
                "MANA_MODEL_MAIN",
                "MANA_MODEL_HEAD_DECISION",
                "MANA_MODEL_PLANNER",
                "MANA_MODEL_CODING",
                "MANA_MODEL_VERIFIER",
                "MANA_MODEL_REVIEWER",
                "MANA_MODEL_TOOL",
                "MANA_MODEL_SUMMARIZER",
            ):
                self.draft.values.pop(key, None)

            media = self.draft.values.get("media")
            if isinstance(media, dict):
                for modality in ("image", "voice", "video", "realtime", "transcription"):
                    if isinstance(media.get(modality), dict):
                        media[modality]["model"] = ""
                        media[modality]["provider"] = provider
            live = self.draft.values.get("live")
            if isinstance(live, dict):
                live["model"] = ""
                live["realtime_model"] = ""

            for sid in (
                "#media-image-active-provider",
                "#media-voice-active-provider",
                "#media-video-active-provider",
                "#live-active-provider",
                "#media-transcription-active-provider",
            ):
                try:
                    self.query_one(sid, Static).update(self._active_provider_text(provider))
                except Exception:
                    pass
        elif event.select.id in _MODEL_SETTINGS or event.select.id == "coding-backend":
            self._schedule_selected_model_discovery()
        elif event.select.id == "search-provider":
            self._search_validated = False
        elif event.select.id == "github-source":
            self._github_validated = False
        elif event.select.id in {"memory-mode", "memory-provider"}:
            self._memory_validated = str(self.query_one("#memory-mode", Select).value) == "internal"
            self._update_memory_fields()

    def on_switch_changed(self, event: Switch.Changed) -> None:
        if event.switch.id == f"{self.query_one(TabbedContent).active}-enabled":
            self._schedule_selected_model_discovery()

    def on_input_changed(self, event: Input.Changed) -> None:
        media_search = {
            "media-image-search": ("#media-image-model", ModelPurpose.IMAGE),
            "media-voice-search": ("#media-voice-model", ModelPurpose.VOICE),
            "media-video-search": ("#media-video-model", ModelPurpose.VIDEO),
            "live-model-search": ("#live-model", ModelPurpose.REALTIME),
            "live-delegation-model-search": ("#live-delegation-model", ModelPurpose.AGENT),
            "media-transcription-search": ("#media-transcription-model", ModelPurpose.TRANSCRIPTION),
        }.get(str(event.input.id or ""))
        if media_search and self._models:
            selector, purpose = media_search
            widget = self.query_one(selector, Select)
            current = str(widget.value) if widget.value != Select.BLANK else ""
            compatible = search_models(
                self._models, purpose=purpose, query=event.value
            )
            options = [(self._model_label(item), item.id) for item in compatible]
            if not options:
                options = [("No matching models", "")]
            elif current and current not in {value for _, value in options}:
                options.append((f"{current} · current", current))
            widget.set_options(options)
            widget.value = (
                current
                if current in {value for _, value in options}
                else options[0][1]
            )
            return
        if event.input.id in {"provider-api-key", "provider-base-url"}:
            if event.value:
                self._provider_validated = False
            self._schedule_selected_model_discovery()
        elif event.input.id in {"search-api-key", "search-engine-id", "search-endpoint"} and event.value:
            self._search_validated = False
        elif event.input.id in {"github-token", "github-secret-ref"} and event.value:
            self._github_validated = False
        elif event.input.id in {"memory-api-key", "mem0-org-id", "mem0-project-id", "mem0-base-url"} and event.value:
            self._memory_validated = False

    def _update_memory_fields(self) -> None:
        external = str(self.query_one("#memory-mode", Select).value) == "external"
        provider = str(self.query_one("#memory-provider", Select).value or "mem0")
        for selector in ("#memory-provider", "#memory-api-key", "#test-memory"):
            self.query_one(selector).display = external
        for selector in ("#mem0-org-id", "#mem0-project-id", "#mem0-base-url"):
            self.query_one(selector).display = external and provider == "mem0"
        self.query_one("#memory-api-key", Input).placeholder = (
            "Supermemory API key (stored securely)"
            if provider == "supermemory"
            else "Mem0 API key (stored securely)"
        ) if external else "External memory API key"
        self.query_one("#memory-hint", Static).update(
            (
                "Supermemory stores selected memory with an external provider. Review its privacy and retention policies before enabling."
                if provider == "supermemory"
                else "Mem0 stores selected memory with an external provider. Review its privacy policy before enabling."
            )
            if external
            else "Internal memory is locally managed by Mana-Agent and remains the default."
        )


def run_configuration_tui() -> bool:
    return bool(ManaConfigurationApp().run())
