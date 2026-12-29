from __future__ import annotations

import hashlib
import json
import os
import stat
import tempfile
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from pathlib import Path
from time import sleep
from typing import Any

from mana_agent.compat import tomllib
from mana_agent.config.file_lock import config_lock
from mana_agent.workspaces.paths import mana_home


def config_dir() -> Path:
    """Resolve the user configuration directory at use time.

    Resolving this dynamically is important for managed runtimes and test
    processes, which set ``MANA_HOME`` before invoking Mana-Agent.
    """

    return mana_home()


def config_file() -> Path:
    return config_dir() / "config.toml"


def secrets_file() -> Path:
    return config_dir() / "secrets.toml"


def identity_file() -> Path:
    return config_dir() / "identity.json"


def model_cache_file() -> Path:
    return config_dir() / "model_cache.json"


SECRET_KEYS = {
    "OPENAI_API_KEY",
    "CUSTOM_API_KEY",
    "OPENROUTER_API_KEY",
    "NVIDIA_API_KEY",
    "ANTHROPIC_API_KEY",
    "XAI_API_KEY",
    "MANA_GITHUB_TOKEN",
    "MANA_WEB_SEARCH_API_KEY",
    "MANA_API_TOKEN",
    "MANA_MCP_SERVER_TOKEN",
    "MANA_A2A_SERVER_TOKEN",
    "MANA_GITHUB_WEBHOOK_SECRET",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_WEBHOOK_SECRET",
}
NON_PERSISTED_SECRET_KEYS = {"MEM0_API_KEY", "SUPERMEMORY_API_KEY"}
MANAGED_SECRET_KEYS = frozenset(NON_PERSISTED_SECRET_KEYS)
_LEGACY_CUSTOM_CONFIG_KEYS = frozenset({"MANA_AI_PROVIDER", "OPENAI_BASE_URL", "CUSTOM_BASE_URL"})

DEFAULT_CODING_BACKEND = "internal"
DEFAULT_TEAM_RUNTIME = {
    "MANA_ADAPTIVE_MULTI_AGENT_ENABLED": True,
    "MANA_AGENT_CONSULTATION_ENABLED": True,
    "MANA_AGENT_BROADCAST_ENABLED": True,
    "MANA_CODING_SLOTS": 4,
    "MANA_TOOLS_MODEL_SLOTS": 8,
    "MANA_AGENT_MAX_CONCURRENT_MODEL_CALLS": 13,
    "MANA_AGENT_MAX_CONCURRENT_TOOLS": 8,
}


DEFAULT_USER_CONFIG: dict[str, Any] = {
    "MANA_CONFIG_SCHEMA_VERSION": 3,
    "MANA_EXECUTION_TRACE_MAX_BYTES": 104_857_600,
    "MANA_ACTIVITY_VISIBILITY": "normal",
    "MANA_USER_ID": "",
    "MANA_AI_PROVIDER": "openai",
    "MANA_PRIMARY_MODEL": "",
    "MANA_CONFIGURED_PROVIDERS": ["openai"],
    "OPENAI_BASE_URL": "https://api.openai.com/v1",
    "CUSTOM_BASE_URL": "",
    "OPENROUTER_BASE_URL": "https://openrouter.ai/api/v1",
    "OPENROUTER_HTTP_REFERER": "https://github.com/manaplatform/mana-agent",
    "OPENROUTER_TITLE": "Mana-Agent",
    "OPENROUTER_PROVIDER_PREFERENCES": {},
    "NVIDIA_BASE_URL": "https://integrate.api.nvidia.com/v1",
    "ANTHROPIC_BASE_URL": "https://api.anthropic.com",
    "XAI_BASE_URL": "https://api.x.ai/v1",
    "ANTHROPIC_CHAT_MODEL": "",
    "OPENAI_CHAT_MODEL": "",
    "OPENAI_TOOL_WORKER_MODEL": "",
    "OPENAI_CODING_PLANNER_MODEL": "",
    "OPENAI_BATCH_ENABLED": True,
    "OPENAI_BATCH_MODE": "auto",
    "OPENAI_BATCH_ENDPOINT": "/v1/responses",
    "OPENAI_BATCH_COMPLETION_WINDOW": "24h",
    "OPENAI_BATCH_MIN_REQUESTS": 1,
    "OPENAI_BATCH_ALWAYS_ENABLE_IF_SUPPORTED": True,
    "OPENAI_BATCH_MAX_REQUESTS_PER_BATCH": 50000,
    "OPENAI_BATCH_MAX_FILE_SIZE_MB": 200,
    "OPENAI_BATCH_AUTO_RESUME": True,
    "OPENAI_BATCH_RETRY_FAILED_REQUESTS": True,
    "OPENAI_BATCH_COST_OPTIMIZATION": True,
    "MANA_ADAPTIVE_ROUTING_ENABLED": True,
    **DEFAULT_TEAM_RUNTIME,
    "MANA_CONSULTATION_MAX_ROUNDS": 1,
    "MANA_CONSULTATION_MAX_PEERS": 2,
    "MANA_CONSULTATION_DEADLINE_SECONDS": 60,
    "MANA_AGENT_SLOT_OVERRIDES": {},
    "MANA_MODEL_PROFILES": [],
    "MANA_MODEL_CAPABILITY_OVERRIDES": [],
    "MANA_CAPABILITY_PROBE_PERMISSIONS": {},
    "MANA_ROUTING_COMPLEXITY_THRESHOLD": "high",
    "MANA_ROUTING_RISK_THRESHOLD": "high",
    "MANA_ROUTING_MAX_CANDIDATES": 2,
    "MANA_ROUTING_MIN_CONFIDENCE": 0.55,
    "MANA_ROUTING_TASK_TOKEN_BUDGET": 1000000,
    "MANA_ROUTING_TASK_COST_BUDGET": "",
    "MANA_ROUTING_SESSION_COST_BUDGET": "",
    "MANA_ROUTING_COMPETITION_COST_BUDGET": "",
    "MANA_ROUTING_VERIFICATION_COST_BUDGET": "",
    "MANA_ROUTING_RETRY_COST_BUDGET": "",
    "MANA_ROUTING_VERIFICATION_RESERVE_RATIO": 0.15,
    "MANA_CONTEXT_GOVERNOR_ENABLED": True,
    "MANA_CONTEXT_GOVERNOR_MODE": "observe",
    "MANA_CONTEXT_WARNING_RATIO": 0.70,
    "MANA_CONTEXT_COMPACT_RATIO": 0.80,
    "MANA_CONTEXT_MAX_UTILIZATION": 0.85,
    "MANA_CONTEXT_HARD_LIMIT_RATIO": 0.95,
    "MANA_CONTEXT_RESPONSE_RESERVE_RATIO": 0.12,
    "MANA_CONTEXT_RESPONSE_RESERVE_TOKENS": 0,
    "MANA_CONTEXT_TOOL_RESULT_MAX_TOKENS": 2000,
    "MANA_CONTEXT_HISTORY_MAX_TOKENS": 8000,
    "MANA_CONTEXT_RETRIEVAL_MAX_TOKENS": 12000,
    "MANA_CONTEXT_LAZY_CAPABILITIES": True,
    "MANA_CONTEXT_CAPABILITY_IDLE_STEPS": 3,
    "MANA_CONTEXT_ARTIFACT_RETENTION_DAYS": 30,
    "MANA_CONTEXT_COST_LOG_ENABLED": True,
    "MANA_CONTEXT_COST_LOG_RETENTION_DAYS": 30,
    "MANA_CONTEXT_ESTIMATION_SAFETY_MARGIN_RATIO": 0.05,
    "MANA_CONTEXT_DEFAULT_OUTPUT_RATIO": 0.20,
    "MANA_CONTEXT_HISTORICAL_PREDICTION_ENABLED": True,
    "MANA_CONTEXT_UNKNOWN_MODEL_POLICY": "require_metadata",
    "MANA_CONTEXT_UNKNOWN_MODEL_CONTEXT_WINDOW": 16384,
    "MANA_CONTEXT_UNKNOWN_MODEL_MAX_OUTPUT_TOKENS": 4096,
    "MANA_ROUTING_BENCHMARK_WEIGHTS": {},
    "MANA_ROUTING_LANGUAGE_PREFERENCES": {},
    "MANA_ROUTING_LEARNING": "mana_routing_learning",
    "MANA_ROUTING_EVIDENCE_RETENTION_DAYS": 90,
    "MANA_ROUTING_CIRCUIT_BREAKER_FAILURES": 3,
    "MANA_ROUTING_CIRCUIT_BREAKER_WINDOW_SECONDS": 900,
    "MANA_ROUTING_RELIABILITY_DECAY_SECONDS": 3600,
    "MANA_ROUTING_MODEL_FAILURE_PENALTY_WEIGHT": 0.08,
    "MANA_ROUTING_PROVIDER_FAILURE_PENALTY_WEIGHT": 0.04,
    "MODEL_LEVEL_1_FAST_TOOL": "",
    "MODEL_LEVEL_2_CODING": "",
    "MODEL_LEVEL_3_HIGH_REASONING": "",
    "DEFAULT_TOP_K": 8,
    "MANA_LLM_LOG_FILE": "",
    "LLM_MODEL": "",
    "MANA_LLM_API_MODE": "auto",
    "MANA_LLM_REASONING_EFFORT": "",
    "MANA_LLM_SUPPORTS_RESPONSES_API": "",
    "MANA_LLM_SUPPORTS_DECISIONS_API": "",
    "MANA_LLM_SUPPORTS_CHAT_COMPLETIONS": "",
    "MANA_DECISIONS_ENABLED": True,
    "MANA_DECISIONS_MODEL": "",
    "MANA_DECISIONS_BASE_URL": "",
    "MANA_LLM_SUPPORTS_TOOLS": "",
    "MANA_LLM_SUPPORTS_REASONING": "",
    "MANA_LLM_SUPPORTS_TOOLS_WITH_CHAT_REASONING": "",
    "MANA_MODEL_MAIN": "MODEL_LEVEL_3_HIGH_REASONING",
    "MANA_MODEL_HEAD_DECISION": "MODEL_LEVEL_3_HIGH_REASONING",
    "MANA_MODEL_PLANNER": "MODEL_LEVEL_3_HIGH_REASONING",
    "MANA_MODEL_CODING": "MODEL_LEVEL_2_CODING",
    "MANA_MODEL_VERIFIER": "MODEL_LEVEL_2_CODING",
    "MANA_MODEL_REVIEWER": "MODEL_LEVEL_3_HIGH_REASONING",
    "MANA_MODEL_TOOL": "MODEL_LEVEL_1_FAST_TOOL",
    "MANA_MODEL_TOOL_WORKER": "MODEL_LEVEL_1_FAST_TOOL",
    "MANA_MODEL_SUMMARIZER": "MODEL_LEVEL_1_FAST_TOOL",
    "MANA_GITHUB_TOKEN": "",
    "MANA_GITHUB_CREDENTIAL_SOURCE": "disabled",
    "MANA_GITHUB_SECRET_REF": "",
    "MANA_GITHUB_METADATA_ENABLED": False,
    "MANA_SEARCH_ENABLE_WEB": True,
    "MANA_CODING_RESEARCH_ENABLED": True,
    "MANA_CODING_RESEARCH_MAX_SEARCHES": 12,
    "MANA_CODING_RESEARCH_MAX_ROUNDS": 4,
    "MANA_SEARCH_ENABLE_GITHUB": True,
    "MANA_SEARCH_MAX_RESULTS": 8,
    "MANA_SEARCH_TIMEOUT_SECONDS": 15,
    "MANA_SEARCH_MEMORY_TTL_DAYS": 14,
    "MANA_MEMORY_MODE": "internal",
    "MANA_MEMORY_PROVIDER": "mana",
    "MANA_MEMORY_FALLBACK_TO_INTERNAL": False,
    "MANA_MEMORY_SECRET_REF": "",
    "MEM0_ORG_ID": "",
    "MEM0_PROJECT_ID": "",
    "MEM0_BASE_URL": "",
    "SUPERMEMORY_BASE_URL": "",
    "MANA_MEMORY_TIMEOUT_SECONDS": 15,
    "MANA_WEB_SEARCH_PROVIDER": "",
    "MANA_WEB_SEARCH_API_KEY": "",
    "MANA_WEB_SEARCH_MAX_RESULTS": 8,
    "MANA_WEB_SEARCH_ENGINE_ID": "",
    "MANA_WEB_SEARCH_BASE_URL": "",
    "MANA_WEB_SEARCH_ENDPOINT": "",
    "MANA_WEB_SEARCH_QUERY_PARAM": "q",
    "MANA_SEARCH_MAX_INJECTED_RESULTS": 5,
    "MANA_SEARCH_MAX_SUMMARY_WORDS": 80,
    "MANA_SEARCH_ENABLE_ASK_AGENT": True,
    "MANA_WORKSPACE_ALLOWED_ROOTS": "",
    "MANA_API_TOKEN": "",
    "MANA_API_MANAGER_ALLOWED_HOSTS": "",
    "MANA_API_MANAGER_TRUSTED_INTERNAL_HOSTS": "",
    "MANA_API_MANAGER_TRUSTED_INTERNAL_NETWORKS": "",
    "MANA_API_MANAGER_ALLOW_HTTP": False,
    "MANA_API_MANAGER_MAX_REDIRECTS": 3,
    "MANA_API_MANAGER_MAX_RESPONSE_BYTES": 10485760,
    "MANA_MCP_SERVER_TOKEN": "",
    "MANA_WORKER_GATEWAY_ENABLED": False,
    "MANA_WORKER_GATEWAY_PUBLIC_URL": "",
    "MANA_WORKER_GATEWAY_ALLOW_INSECURE_HTTP": False,
    "MANA_WORKER_GATEWAY_LOCAL_DEV": False,
    "MANA_ACP_ENABLED": True,
    "MANA_ACP_ALLOWED_ROOTS": "",
    "MANA_ACP_MCP_FORWARDING": True,
    "MANA_ACP_SESSION_LOAD": True,
    "MANA_ACP_SESSION_RETENTION_DAYS": 30,
    "MANA_A2A_SERVER_ENABLED": False,
    "MANA_A2A_HOST": "127.0.0.1",
    "MANA_A2A_PORT": 8766,
    "MANA_A2A_PUBLIC_BASE_URL": "",
    "MANA_A2A_SERVER_TOKEN": "",
    "MANA_A2A_ENABLED_SKILLS": "",
    "MANA_A2A_STREAMING": True,
    "MANA_A2A_PUSH_NOTIFICATIONS": False,
    "MANA_A2A_TASK_RETENTION_DAYS": 30,
    "MANA_A2A_MAX_REQUEST_BYTES": 1048576,
    "MANA_A2A_MAX_ARTIFACT_BYTES": 10485760,
    "MANA_A2A_MAX_CONCURRENT_TASKS": 4,
    "MANA_A2A_DELEGATION_ENABLED": False,
    "MANA_A2A_MAX_DELEGATION_DEPTH": 3,
    "MANA_CANVAS_ENABLED": True,
    "MANA_CANVAS_PROTOCOL_VERSIONS": "v0.9",
    "MANA_CANVAS_DEFAULT_PROTOCOL_VERSION": "v0.9",
    "MANA_CANVAS_ALLOWED_CATALOGS": "https://mana-agent.dev/a2ui/catalogs/core/v1/catalog.json",
    "MANA_CANVAS_ACCEPT_INLINE_CATALOGS": False,
    "MANA_CANVAS_ALLOW_LOCALHOST": True,
    "MANA_CANVAS_MAX_ACTIVE_SURFACES": 16,
    "MANA_CANVAS_MAX_COMPONENTS": 250,
    "MANA_CANVAS_MAX_EVENT_BYTES": 262144,
    "MANA_CANVAS_MAX_DEPTH": 24,
    "MANA_CANVAS_SNAPSHOT_INTERVAL": 20,
    "MANA_CANVAS_GENERATION_TIMEOUT_SECONDS": 30,
    "MANA_CANVAS_SURFACE_EXPIRY_SECONDS": 86400,
    "MANA_CANVAS_ACTION_TIMEOUT_SECONDS": 900,
    "MANA_CANVAS_VALIDATION_RETRY_LIMIT": 1,
    "MANA_CANVAS_MAX_UPDATES_PER_SECOND": 20,
    "MANA_CANVAS_WEBSOCKET_QUEUE_SIZE": 256,
    "MANA_CANVAS_ALLOWED_IMAGE_SCHEMES": "https",
    "MANA_CANVAS_ALLOWED_ARTIFACT_SCHEMES": "https,artifact",
    "MANA_CANVAS_DEVELOPER_DIAGNOSTICS": False,
    "MANA_BROWSER_ENABLED": True,
    "MANA_BROWSER_HEADLESS": True,
    "MANA_BROWSER_TIMEOUT_SECONDS": 30,
    "MANA_BROWSER_PERSIST_AUTH": False,
    "MANA_BROWSER_DOWNLOAD_MAX_MB": 100,
    "MANA_BROWSER_UPLOAD_ROOTS": "",
    "MANA_BROWSER_ARTIFACT_DIR": "",
    "MANA_BROWSER_PROFILE_MAX_AGE_DAYS": 30,
    "media": {
        "image": {
            "enabled": False,
            "provider": "",
            "model": "",
            "credential_ref": "",
            "base_url": "",
            "timeout_seconds": 120,
            "max_output_bytes": 52428800,
            "defaults": {"size": "1024x1024", "quality": "auto", "output_format": "png"},
        },
        "voice": {
            "enabled": False,
            "provider": "",
            "model": "",
            "credential_ref": "",
            "base_url": "",
            "timeout_seconds": 120,
            "max_output_bytes": 52428800,
            "defaults": {"voice": "alloy", "output_format": "mp3", "speed": 1.0},
        },
        "video": {
            "enabled": False,
            "provider": "",
            "model": "",
            "credential_ref": "",
            "base_url": "",
            "timeout_seconds": 600,
            "max_output_bytes": 524288000,
            "max_duration_seconds": 120,
            "defaults": {"duration_seconds": 4, "resolution": "720x1280"},
        },
        "permissions": {
            "media.image.generate": "allow",
            "media.voice.generate": "allow",
            "media.video.generate": "allow",
            "media.artifact.write": "allow",
            "media.status.read": "allow",
            "media.generation.cancel": "allow",
        },
        "artifact_retention_days": 30,
    },
    "live": {
        "enabled": False,
        "realtime_model": "gpt-4o-realtime-preview",
        "voice": "alloy",
        "vad_mode": "server",
        "turn_detection_silence_ms": 500,
    },
    "MANA_COMPUTER_CONTROL_ENABLED": False,
    # When true, multi-agent coding/tool routes allocate an isolated Git worktree
    # under ~/.mana/repositories/<id>/worktrees/ instead of editing the primary
    # checkout. SWE-bench isolation forces this false so patches land in the
    # evaluated worktree.
    "MANA_MANAGED_WORKTREES_ENABLED": True,
    "MANA_TRANSACTIONAL_ALWAYS_APPROVE": False,
    "computer_control": {
        "enabled": False,
        "provider": "auto",
        "allowed_clients": ["local_cli", "tui", "desktop", "local_api"],
        "allow_remote_control": False,
        "remote_sensitive_scopes": [],
        "require_local_confirmation_for_high_risk": True,
        "require_confirmation": True,
        "audit_enabled": True,
        "audit_retention_days": 30,
        "timeout_seconds": 30,
        "allowed_paths": [],
        "permissions": {
            "computer.apps.read": "ask",
            "computer.apps.control": "ask",
            "computer.calendar.read": "ask",
            "computer.calendar.write": "ask",
            "computer.media.read": "ask",
            "computer.media.control": "ask",
            "computer.notes.read": "ask",
            "computer.notes.write": "ask",
            "computer.browser.tabs.read": "ask",
            "computer.browser.page.read": "ask",
            "computer.browser.control": "ask",
            "computer.clipboard.read": "ask",
            "computer.clipboard.write": "ask",
            "computer.files.read": "ask",
            "computer.files.write": "ask",
            "computer.screenshot.capture": "ask",
            "computer.notifications.send": "ask",
            "computer.system.read": "ask",
            "computer.system.control": "ask",
        },
        "defaults": {
            "browser": "auto",
            "calendar": "auto",
            "music": "auto",
            "notes": "auto",
        },
    },
    "teach": {
        "enabled": True,
        "event_sources": [
            "browser",
            "accessibility",
            "application",
            "filesystem",
            "keyboard",
            "pointer",
        ],
        "desktop_capture": False,
        "retention_days": 30,
        "screenshot_policy": "never",
        "coordinate_fallback": True,
        "voice_enabled": False,
        "browser_capture": True,
        "excluded_applications": [],
        "allowed_applications": [],
        "excluded_domains": [],
        "recording_allowed_paths": [],
        "sensitive_detection": True,
        "automatic_verification": True,
        "replay_retry_limit": 1,
        "correction_checkpoints": True,
        "flow_cards": True,
        "experimental_sharing": False,
    },
    # Authoritative coding runtime: 'external' (OpenAI Codex) or 'internal' (Mana-Agent Native / Programmatic Tool Calling).
    "MANA_CODING_BACKEND": DEFAULT_CODING_BACKEND,
    "MANA_CODEX_ENABLED": True,
    "MANA_CODEX_MAX_WORKERS": 2,
    "MANA_CODEX_STREAM_EVENTS": True,
    "MANA_CODEX_WORKTREE_ISOLATION": False,
    "MANA_CODEX_TASK_TIMEOUT_SECONDS": 1800,
    "MANA_CODEX_ALLOW_NETWORK": False,
    "MANA_CODEX_MODEL": "",
    "MANA_CODEX_BIN": "codex",
    "MANA_INTERNAL_CODING_ENABLED": True,
    "MANA_INTERNAL_PROGRAMMATIC_TOOL_CALLING": True,
    "MANA_INTERNAL_USE_REGISTERED_TOOLS": True,
    "MANA_INTERNAL_MAX_TOOL_CALLS": 50,
    "MANA_TOOL_UTILITY_MODE": "shadow",
    "coding_engine": {
        "mode": DEFAULT_CODING_BACKEND,
        "internal": {
            "enabled": True,
            "programmatic_tool_calling": True,
            "use_registered_tools": True,
            "max_tool_calls": 50,
            "tool_utility_mode": "shadow",
        },
        "external": {
            "provider": "codex",
            "enabled": True,
        },
    },
    "MANA_AUTO_CHAT_TOOL_SURFACE": "full",
    "MANA_LANE_CONTRACTS": {},
    "MANA_LANE_GLOBAL_WORKER_LIMIT": 8,
    "MANA_LANE_PROVIDER_LIMITS": {},
    "MANA_LANE_SESSION_TOKEN_BUDGET": 0,
    "MANA_LANE_GLOBAL_TOKEN_BUDGET": 0,
    "MANA_EXECUTION_DEFAULT_PROVIDER": "local-process",
    "MANA_EXECUTION_ALLOWED_PROVIDERS": [
        "local-process",
        "local-docker",
        "remote-ssh",
        "kubernetes",
        "modal",
        "custom-http-runtime",
    ],
    "MANA_EXECUTION_CLEANUP_ON_EXIT": True,
    "MANA_EXECUTION_IDLE_TIMEOUT_SECONDS": 900,
    "MANA_EXECUTION_MAX_LIFETIME_SECONDS": 7200,
    "MANA_EXECUTION_GLOBAL_CONCURRENCY": 16,
    "MANA_EXECUTION_ROUTING": {},
    "MANA_EXECUTION_PROVIDERS": {},
    "MANA_EXECUTION_SUPERVISOR_ENABLED": True,
    "MANA_EXECUTION_SUPERVISOR_LEASE_SECONDS": 60,
    "MANA_EXECUTION_SUPERVISOR_HEARTBEAT_SECONDS": 15,
    "MANA_EXECUTION_SUPERVISOR_CHECKPOINT_SECONDS": 60,
    "MANA_EXECUTION_SUPERVISOR_RETRY_BUDGET": 3,
    "MANA_EXECUTION_SUPERVISOR_MAX_REPLANS": 2,
    "MANA_EXECUTION_SUPERVISOR_MAX_CHILD_DEPTH": 5,
    "MANA_EXECUTION_SUPERVISOR_MAX_CHILDREN": 20,
    "MANA_EXECUTION_SUPERVISOR_MAX_TOTAL_SUBTASKS": 100,
    "MANA_EXECUTION_SUPERVISOR_MAX_CONCURRENT_CHILDREN": 4,
    "MANA_EXECUTION_SUPERVISOR_STARTUP_RECOVERY": True,
    "MANA_EXECUTION_SUPERVISOR_VERIFY_ARTIFACTS": True,
    "MANA_EXECUTION_SUPERVISOR_ALLOW_UNKNOWN_RETRY": False,
    "experience_to_skill": {
        "enabled": True,
        "auto_propose": True,
        "minimum_confidence": 0.80,
        "needs_attention_confidence": 0.60,
        "minimum_successful_runs": 1,
        "require_verification": True,
        "require_user_acceptance": False,
        "semantic_duplicate_threshold": 0.88,
        "retain_rejected_days": 90,
        "quarantine_on_validation_failure": True,
    },
}


FIELD_NAME_BY_ENV: dict[str, str] = {
    "MANA_LANGUAGE_SERVERS": "mana_language_servers",
    "MANA_STRUCTURAL_CACHE_FILES": "mana_structural_cache_files",
    "media": "media",
    "spirit": "spirit",
    "live": "live",
    "MANA_USER_ID": "mana_user_id",
    "MANA_AI_PROVIDER": "mana_ai_provider",
    "MANA_PRIMARY_MODEL": "",
    "OPENAI_API_KEY": "openai_api_key",
    "OPENAI_BASE_URL": "openai_base_url",
    "CUSTOM_API_KEY": "custom_api_key",
    "CUSTOM_BASE_URL": "custom_base_url",
    "OPENROUTER_API_KEY": "openrouter_api_key",
    "OPENROUTER_BASE_URL": "openrouter_base_url",
    "OPENROUTER_HTTP_REFERER": "openrouter_http_referer",
    "OPENROUTER_TITLE": "openrouter_title",
    "OPENROUTER_PROVIDER_PREFERENCES": "openrouter_provider_preferences",
    "NVIDIA_API_KEY": "nvidia_api_key",
    "NVIDIA_BASE_URL": "nvidia_base_url",
    "ANTHROPIC_API_KEY": "anthropic_api_key",
    "ANTHROPIC_BASE_URL": "anthropic_base_url",
    "XAI_API_KEY": "xai_api_key",
    "XAI_BASE_URL": "xai_base_url",
    "ANTHROPIC_CHAT_MODEL": "",
    "OPENAI_CHAT_MODEL": "",
    "OPENAI_TOOL_WORKER_MODEL": "",
    "OPENAI_CODING_PLANNER_MODEL": "",
    "OPENAI_BATCH_ENABLED": "openai_batch_enabled",
    "OPENAI_BATCH_MODE": "openai_batch_mode",
    "OPENAI_BATCH_ENDPOINT": "openai_batch_endpoint",
    "OPENAI_BATCH_COMPLETION_WINDOW": "openai_batch_completion_window",
    "OPENAI_BATCH_MIN_REQUESTS": "openai_batch_min_requests",
    "OPENAI_BATCH_ALWAYS_ENABLE_IF_SUPPORTED": "openai_batch_always_enable_if_supported",
    "OPENAI_BATCH_MAX_REQUESTS_PER_BATCH": "openai_batch_max_requests_per_batch",
    "OPENAI_BATCH_MAX_FILE_SIZE_MB": "openai_batch_max_file_size_mb",
    "OPENAI_BATCH_AUTO_RESUME": "openai_batch_auto_resume",
    "OPENAI_BATCH_RETRY_FAILED_REQUESTS": "openai_batch_retry_failed_requests",
    "OPENAI_BATCH_COST_OPTIMIZATION": "openai_batch_cost_optimization",
    "MANA_ADAPTIVE_ROUTING_ENABLED": "mana_adaptive_routing_enabled",
    "MANA_ADAPTIVE_MULTI_AGENT_ENABLED": "mana_adaptive_multi_agent_enabled",
    "MANA_AGENT_CONSULTATION_ENABLED": "mana_agent_consultation_enabled",
    "MANA_AGENT_BROADCAST_ENABLED": "mana_agent_broadcast_enabled",
    "MANA_CODING_SLOTS": "mana_coding_slots",
    "MANA_TOOLS_MODEL_SLOTS": "mana_tools_model_slots",
    "MANA_AGENT_MAX_CONCURRENT_MODEL_CALLS": "mana_agent_max_concurrent_model_calls",
    "MANA_AGENT_MAX_CONCURRENT_TOOLS": "mana_agent_max_concurrent_tools",
    "MANA_CONSULTATION_MAX_ROUNDS": "mana_consultation_max_rounds",
    "MANA_CONSULTATION_MAX_PEERS": "mana_consultation_max_peers",
    "MANA_CONSULTATION_DEADLINE_SECONDS": "mana_consultation_deadline_seconds",
    "MANA_AGENT_SLOT_OVERRIDES": "mana_agent_slot_overrides",
    "MANA_MODEL_PROFILES": "mana_model_profiles",
    "MANA_MODEL_CAPABILITY_OVERRIDES": "mana_model_capability_overrides",
    "MANA_CAPABILITY_PROBE_PERMISSIONS": "mana_capability_probe_permissions",
    "MANA_ROUTING_COMPLEXITY_THRESHOLD": "mana_routing_complexity_threshold",
    "MANA_ROUTING_RISK_THRESHOLD": "mana_routing_risk_threshold",
    "MANA_ROUTING_MAX_CANDIDATES": "mana_routing_max_candidates",
    "MANA_ROUTING_MIN_CONFIDENCE": "mana_routing_min_confidence",
    "MANA_ROUTING_TASK_TOKEN_BUDGET": "mana_routing_task_token_budget",
    "MANA_ROUTING_TASK_COST_BUDGET": "mana_routing_task_cost_budget",
    "MANA_ROUTING_SESSION_COST_BUDGET": "mana_routing_session_cost_budget",
    "MANA_ROUTING_COMPETITION_COST_BUDGET": "mana_routing_competition_cost_budget",
    "MANA_ROUTING_VERIFICATION_COST_BUDGET": "mana_routing_verification_cost_budget",
    "MANA_ROUTING_RETRY_COST_BUDGET": "mana_routing_retry_cost_budget",
    "MANA_ROUTING_VERIFICATION_RESERVE_RATIO": "mana_routing_verification_reserve_ratio",
    "MANA_ROUTING_BENCHMARK_WEIGHTS": "mana_routing_benchmark_weights",
    "MANA_ROUTING_LANGUAGE_PREFERENCES": "mana_routing_language_preferences",
    "MANA_ROUTING_EVIDENCE_RETENTION_DAYS": "mana_routing_evidence_retention_days",
    "MANA_ROUTING_CIRCUIT_BREAKER_FAILURES": "mana_routing_circuit_breaker_failures",
    "MANA_ROUTING_CIRCUIT_BREAKER_WINDOW_SECONDS": "mana_routing_circuit_breaker_window_seconds",
    "MANA_ROUTING_RELIABILITY_DECAY_SECONDS": "mana_routing_reliability_decay_seconds",
    "MANA_ROUTING_MODEL_FAILURE_PENALTY_WEIGHT": "mana_routing_model_failure_penalty_weight",
    "MANA_ROUTING_PROVIDER_FAILURE_PENALTY_WEIGHT": "mana_routing_provider_failure_penalty_weight",
    "MANA_EXECUTION_TRACE_MAX_BYTES": "mana_execution_trace_max_bytes",
    "MANA_ACTIVITY_VISIBILITY": "mana_activity_visibility",
    "DEFAULT_TOP_K": "default_top_k",
    "LLM_MODEL": "llm_model",
    "MANA_LLM_LOG_FILE": "mana_llm_log_file",
    "MANA_GITHUB_TOKEN": "mana_github_token",
    "MANA_GITHUB_CREDENTIAL_SOURCE": "mana_github_credential_source",
    "MANA_GITHUB_SECRET_REF": "mana_github_secret_ref",
    "MANA_GITHUB_METADATA_ENABLED": "mana_github_metadata_enabled",
    "MANA_SEARCH_ENABLE_WEB": "mana_search_enable_web",
    "MANA_CODING_RESEARCH_ENABLED": "mana_coding_research_enabled",
    "MANA_CODING_RESEARCH_MAX_SEARCHES": "mana_coding_research_max_searches",
    "MANA_CODING_RESEARCH_MAX_ROUNDS": "mana_coding_research_max_rounds",
    "MANA_SEARCH_ENABLE_GITHUB": "mana_search_enable_github",
    "MANA_SEARCH_MAX_RESULTS": "mana_search_max_results",
    "MANA_SEARCH_TIMEOUT_SECONDS": "mana_search_timeout_seconds",
    "MANA_SEARCH_MEMORY_TTL_DAYS": "mana_search_memory_ttl_days",
    "MANA_MEMORY_MODE": "mana_memory_mode",
    "MANA_MEMORY_PROVIDER": "mana_memory_provider",
    "MANA_MEMORY_FALLBACK_TO_INTERNAL": "mana_memory_fallback_to_internal",
    "MANA_MEMORY_SECRET_REF": "mana_memory_secret_ref",
    "MEM0_ORG_ID": "mem0_org_id",
    "MEM0_PROJECT_ID": "mem0_project_id",
    "MEM0_BASE_URL": "mem0_base_url",
    "SUPERMEMORY_BASE_URL": "supermemory_base_url",
    "MANA_MEMORY_TIMEOUT_SECONDS": "mana_memory_timeout_seconds",
    "MANA_WEB_SEARCH_PROVIDER": "mana_web_search_provider",
    "MANA_WEB_SEARCH_API_KEY": "mana_web_search_api_key",
    "MANA_WEB_SEARCH_MAX_RESULTS": "mana_web_search_max_results",
    "MANA_WEB_SEARCH_ENGINE_ID": "mana_web_search_engine_id",
    "MANA_WEB_SEARCH_BASE_URL": "mana_web_search_base_url",
    "MANA_WEB_SEARCH_ENDPOINT": "mana_web_search_endpoint",
    "MANA_CONTEXT_GOVERNOR_ENABLED": "mana_context_governor_enabled",
    "MANA_CONTEXT_GOVERNOR_MODE": "mana_context_governor_mode",
    "MANA_CONTEXT_WARNING_RATIO": "mana_context_warning_ratio",
    "MANA_CONTEXT_COMPACT_RATIO": "mana_context_compact_ratio",
    "MANA_CONTEXT_MAX_UTILIZATION": "mana_context_max_utilization",
    "MANA_CONTEXT_HARD_LIMIT_RATIO": "mana_context_hard_limit_ratio",
    "MANA_CONTEXT_RESPONSE_RESERVE_RATIO": "mana_context_response_reserve_ratio",
    "MANA_CONTEXT_RESPONSE_RESERVE_TOKENS": "mana_context_response_reserve_tokens",
    "MANA_CONTEXT_TOOL_RESULT_MAX_TOKENS": "mana_context_tool_result_max_tokens",
    "MANA_CONTEXT_HISTORY_MAX_TOKENS": "mana_context_history_max_tokens",
    "MANA_CONTEXT_RETRIEVAL_MAX_TOKENS": "mana_context_retrieval_max_tokens",
    "MANA_CONTEXT_LAZY_CAPABILITIES": "mana_context_lazy_capabilities",
    "MANA_CONTEXT_CAPABILITY_IDLE_STEPS": "mana_context_capability_idle_steps",
    "MANA_CONTEXT_ARTIFACT_RETENTION_DAYS": "mana_context_artifact_retention_days",
    "MANA_CONTEXT_COST_LOG_ENABLED": "mana_context_cost_log_enabled",
    "MANA_CONTEXT_COST_LOG_RETENTION_DAYS": "mana_context_cost_log_retention_days",
    "MANA_CONTEXT_ESTIMATION_SAFETY_MARGIN_RATIO": "mana_context_estimation_safety_margin_ratio",
    "MANA_CONTEXT_DEFAULT_OUTPUT_RATIO": "mana_context_default_output_ratio",
    "MANA_CONTEXT_HISTORICAL_PREDICTION_ENABLED": "mana_context_historical_prediction_enabled",
    "MANA_CONTEXT_UNKNOWN_MODEL_POLICY": "mana_context_unknown_model_policy",
    "MANA_CONTEXT_UNKNOWN_MODEL_CONTEXT_WINDOW": "mana_context_unknown_model_context_window",
    "MANA_CONTEXT_UNKNOWN_MODEL_MAX_OUTPUT_TOKENS": "mana_context_unknown_model_max_output_tokens",
    "MANA_SEARCH_MAX_INJECTED_RESULTS": "mana_search_max_injected_results",
    "MANA_SEARCH_MAX_SUMMARY_WORDS": "mana_search_max_summary_words",
    "MANA_SEARCH_ENABLE_ASK_AGENT": "mana_search_enable_ask_agent",
    "MANA_MODEL_TOOL_WORKER": "mana_model_tool_worker",
    "MANA_WORKSPACE_ALLOWED_ROOTS": "mana_workspace_allowed_roots",
    "MANA_API_TOKEN": "mana_api_token",
    "MANA_MCP_SERVER_TOKEN": "mana_mcp_server_token",
    "MANA_WORKER_GATEWAY_ENABLED": "mana_worker_gateway_enabled",
    "MANA_WORKER_GATEWAY_PUBLIC_URL": "mana_worker_gateway_public_url",
    "MANA_WORKER_GATEWAY_ALLOW_INSECURE_HTTP": "mana_worker_gateway_allow_insecure_http",
    "MANA_WORKER_GATEWAY_LOCAL_DEV": "mana_worker_gateway_local_dev",
    "MANA_ACP_ENABLED": "mana_acp_enabled",
    "MANA_ACP_ALLOWED_ROOTS": "mana_acp_allowed_roots",
    "MANA_ACP_MCP_FORWARDING": "mana_acp_mcp_forwarding",
    "MANA_ACP_SESSION_LOAD": "mana_acp_session_load",
    "MANA_ACP_SESSION_RETENTION_DAYS": "mana_acp_session_retention_days",
    "MANA_A2A_SERVER_ENABLED": "mana_a2a_server_enabled",
    "MANA_A2A_HOST": "mana_a2a_host",
    "MANA_A2A_PORT": "mana_a2a_port",
    "MANA_A2A_PUBLIC_BASE_URL": "mana_a2a_public_base_url",
    "MANA_A2A_SERVER_TOKEN": "mana_a2a_server_token",
    "MANA_A2A_ENABLED_SKILLS": "mana_a2a_enabled_skills",
    "MANA_A2A_STREAMING": "mana_a2a_streaming",
    "MANA_A2A_PUSH_NOTIFICATIONS": "mana_a2a_push_notifications",
    "MANA_A2A_TASK_RETENTION_DAYS": "mana_a2a_task_retention_days",
    "MANA_A2A_MAX_REQUEST_BYTES": "mana_a2a_max_request_bytes",
    "MANA_A2A_MAX_ARTIFACT_BYTES": "mana_a2a_max_artifact_bytes",
    "MANA_A2A_MAX_CONCURRENT_TASKS": "mana_a2a_max_concurrent_tasks",
    "MANA_A2A_DELEGATION_ENABLED": "mana_a2a_delegation_enabled",
    "MANA_A2A_MAX_DELEGATION_DEPTH": "mana_a2a_max_delegation_depth",
    "MANA_CANVAS_ENABLED": "mana_canvas_enabled",
    "MANA_CANVAS_PROTOCOL_VERSIONS": "mana_canvas_protocol_versions",
    "MANA_CANVAS_DEFAULT_PROTOCOL_VERSION": "mana_canvas_default_protocol_version",
    "MANA_CANVAS_ALLOWED_CATALOGS": "mana_canvas_allowed_catalogs",
    "MANA_CANVAS_ACCEPT_INLINE_CATALOGS": "mana_canvas_accept_inline_catalogs",
    "MANA_CANVAS_ALLOW_LOCALHOST": "mana_canvas_allow_localhost",
    "MANA_CANVAS_MAX_ACTIVE_SURFACES": "mana_canvas_max_active_surfaces",
    "MANA_CANVAS_MAX_COMPONENTS": "mana_canvas_max_components",
    "MANA_CANVAS_MAX_EVENT_BYTES": "mana_canvas_max_event_bytes",
    "MANA_CANVAS_MAX_DEPTH": "mana_canvas_max_depth",
    "MANA_CANVAS_SNAPSHOT_INTERVAL": "mana_canvas_snapshot_interval",
    "MANA_CANVAS_GENERATION_TIMEOUT_SECONDS": "mana_canvas_generation_timeout_seconds",
    "MANA_CANVAS_SURFACE_EXPIRY_SECONDS": "mana_canvas_surface_expiry_seconds",
    "MANA_CANVAS_ACTION_TIMEOUT_SECONDS": "mana_canvas_action_timeout_seconds",
    "MANA_CANVAS_VALIDATION_RETRY_LIMIT": "mana_canvas_validation_retry_limit",
    "MANA_CANVAS_MAX_UPDATES_PER_SECOND": "mana_canvas_max_updates_per_second",
    "MANA_CANVAS_WEBSOCKET_QUEUE_SIZE": "mana_canvas_websocket_queue_size",
    "MANA_CANVAS_ALLOWED_IMAGE_SCHEMES": "mana_canvas_allowed_image_schemes",
    "MANA_CANVAS_ALLOWED_ARTIFACT_SCHEMES": "mana_canvas_allowed_artifact_schemes",
    "MANA_CANVAS_DEVELOPER_DIAGNOSTICS": "mana_canvas_developer_diagnostics",
    "MANA_BROWSER_ENABLED": "mana_browser_enabled",
    "MANA_BROWSER_HEADLESS": "mana_browser_headless",
    "MANA_BROWSER_TIMEOUT_SECONDS": "mana_browser_timeout_seconds",
    "MANA_BROWSER_PERSIST_AUTH": "mana_browser_persist_auth",
    "MANA_BROWSER_DOWNLOAD_MAX_MB": "mana_browser_download_max_mb",
    "MANA_BROWSER_UPLOAD_ROOTS": "mana_browser_upload_roots",
    "MANA_BROWSER_ARTIFACT_DIR": "mana_browser_artifact_dir",
    "MANA_BROWSER_PROFILE_MAX_AGE_DAYS": "mana_browser_profile_max_age_days",
    "MANA_COMPUTER_CONTROL_ENABLED": "mana_computer_control_enabled",
    "MANA_MANAGED_WORKTREES_ENABLED": "mana_managed_worktrees_enabled",
    "MANA_TRANSACTIONAL_ALWAYS_APPROVE": "mana_transactional_always_approve",
    "MANA_AGENT_APPROVAL_MODE": "mana_approval_mode",
    "MANA_CODING_BACKEND": "mana_coding_backend",
    "MANA_CODEX_ENABLED": "mana_codex_enabled",
    "MANA_CODEX_MAX_WORKERS": "mana_codex_max_workers",
    "MANA_CODEX_STREAM_EVENTS": "mana_codex_stream_events",
    "MANA_CODEX_WORKTREE_ISOLATION": "mana_codex_worktree_isolation",
    "MANA_CODEX_TASK_TIMEOUT_SECONDS": "mana_codex_task_timeout_seconds",
    "MANA_CODEX_ALLOW_NETWORK": "mana_codex_allow_network",
    "MANA_CODEX_MODEL": "mana_codex_model",
    "MANA_CODEX_BIN": "mana_codex_bin",
    "MANA_INTERNAL_CODING_ENABLED": "mana_internal_coding_enabled",
    "MANA_INTERNAL_PROGRAMMATIC_TOOL_CALLING": "mana_internal_programmatic_tool_calling",
    "MANA_INTERNAL_USE_REGISTERED_TOOLS": "mana_internal_use_registered_tools",
    "MANA_INTERNAL_MAX_TOOL_CALLS": "mana_internal_max_tool_calls",
    "MANA_TOOL_UTILITY_MODE": "mana_tool_utility_mode",
    "coding_engine": "coding_engine",
    "MANA_AUTO_CHAT_TOOL_SURFACE": "mana_auto_chat_tool_surface",
    "MANA_LANE_CONTRACTS": "mana_lane_contracts",
    "MANA_LANE_GLOBAL_WORKER_LIMIT": "mana_lane_global_worker_limit",
    "MANA_LANE_PROVIDER_LIMITS": "mana_lane_provider_limits",
    "MANA_LANE_SESSION_TOKEN_BUDGET": "mana_lane_session_token_budget",
    "MANA_LANE_GLOBAL_TOKEN_BUDGET": "mana_lane_global_token_budget",
    "MANA_EXECUTION_DEFAULT_PROVIDER": "mana_execution_default_provider",
    "MANA_EXECUTION_ALLOWED_PROVIDERS": "mana_execution_allowed_providers",
    "MANA_EXECUTION_CLEANUP_ON_EXIT": "mana_execution_cleanup_on_exit",
    "MANA_EXECUTION_IDLE_TIMEOUT_SECONDS": "mana_execution_idle_timeout_seconds",
    "MANA_EXECUTION_MAX_LIFETIME_SECONDS": "mana_execution_max_lifetime_seconds",
    "MANA_EXECUTION_GLOBAL_CONCURRENCY": "mana_execution_global_concurrency",
    "MANA_EXECUTION_ROUTING": "mana_execution_routing",
    "MANA_EXECUTION_PROVIDERS": "mana_execution_providers",
    "MANA_EXECUTION_SUPERVISOR_ENABLED": "mana_execution_supervisor_enabled",
    "MANA_EXECUTION_SUPERVISOR_LEASE_SECONDS": "mana_execution_supervisor_lease_seconds",
    "MANA_EXECUTION_SUPERVISOR_HEARTBEAT_SECONDS": "mana_execution_supervisor_heartbeat_seconds",
    "MANA_EXECUTION_SUPERVISOR_CHECKPOINT_SECONDS": "mana_execution_supervisor_checkpoint_seconds",
    "MANA_EXECUTION_SUPERVISOR_RETRY_BUDGET": "mana_execution_supervisor_retry_budget",
    "MANA_EXECUTION_SUPERVISOR_MAX_REPLANS": "mana_execution_supervisor_max_replans",
    "MANA_EXECUTION_SUPERVISOR_MAX_CHILD_DEPTH": "mana_execution_supervisor_max_child_depth",
    "MANA_EXECUTION_SUPERVISOR_MAX_CHILDREN": "mana_execution_supervisor_max_children",
    "MANA_EXECUTION_SUPERVISOR_MAX_TOTAL_SUBTASKS": "mana_execution_supervisor_max_total_subtasks",
    "MANA_EXECUTION_SUPERVISOR_MAX_CONCURRENT_CHILDREN": "mana_execution_supervisor_max_concurrent_children",
    "MANA_EXECUTION_SUPERVISOR_STARTUP_RECOVERY": "mana_execution_supervisor_startup_recovery",
    "MANA_EXECUTION_SUPERVISOR_VERIFY_ARTIFACTS": "mana_execution_supervisor_verify_artifacts",
    "MANA_EXECUTION_SUPERVISOR_ALLOW_UNKNOWN_RETRY": "mana_execution_supervisor_allow_unknown_retry",
}

CONFIG_WRITE_ORDER = [
    "MANA_CONFIG_SCHEMA_VERSION",
    "MANA_AI_PROVIDER",
    "MANA_PRIMARY_MODEL",
    "spirit",
    "MANA_CONFIGURED_PROVIDERS",
    "OPENAI_BASE_URL",
    "OPENAI_CHAT_MODEL",
    "LLM_MODEL",
    "OPENAI_TOOL_WORKER_MODEL",
    "OPENAI_CODING_PLANNER_MODEL",
    "MODEL_LEVEL_3_HIGH_REASONING",
    "MODEL_LEVEL_2_CODING",
    "MODEL_LEVEL_1_FAST_TOOL",
    "MANA_MODEL_MAIN",
    "MANA_MODEL_HEAD_DECISION",
    "MANA_MODEL_PLANNER",
    "MANA_MODEL_CODING",
    "MANA_MODEL_VERIFIER",
    "MANA_MODEL_REVIEWER",
    "MANA_MODEL_TOOL",
    "MANA_MODEL_TOOL_WORKER",
    "MANA_MODEL_SUMMARIZER",
    "DEFAULT_TOP_K",
    "MANA_LLM_LOG_FILE",
    "MANA_LLM_API_MODE",
    "MANA_LLM_REASONING_EFFORT",
    "MANA_LLM_SUPPORTS_RESPONSES_API",
    "MANA_LLM_SUPPORTS_DECISIONS_API",
    "MANA_LLM_SUPPORTS_CHAT_COMPLETIONS",
    "MANA_DECISIONS_ENABLED",
    "MANA_DECISIONS_MODEL",
    "MANA_DECISIONS_BASE_URL",
    "MANA_LLM_SUPPORTS_TOOLS",
    "MANA_LLM_SUPPORTS_REASONING",
    "MANA_LLM_SUPPORTS_TOOLS_WITH_CHAT_REASONING",
    "MANA_CONTEXT_GOVERNOR_ENABLED",
    "MANA_CONTEXT_GOVERNOR_MODE",
    "MANA_CONTEXT_WARNING_RATIO",
    "MANA_CONTEXT_COMPACT_RATIO",
    "MANA_CONTEXT_MAX_UTILIZATION",
    "MANA_CONTEXT_HARD_LIMIT_RATIO",
    "MANA_CONTEXT_RESPONSE_RESERVE_RATIO",
    "MANA_CONTEXT_RESPONSE_RESERVE_TOKENS",
    "MANA_CONTEXT_TOOL_RESULT_MAX_TOKENS",
    "MANA_CONTEXT_HISTORY_MAX_TOKENS",
    "MANA_CONTEXT_RETRIEVAL_MAX_TOKENS",
    "MANA_CONTEXT_LAZY_CAPABILITIES",
    "MANA_CONTEXT_CAPABILITY_IDLE_STEPS",
    "MANA_CONTEXT_ARTIFACT_RETENTION_DAYS",
    "MANA_CONTEXT_COST_LOG_ENABLED",
    "MANA_CONTEXT_COST_LOG_RETENTION_DAYS",
    "MANA_CONTEXT_ESTIMATION_SAFETY_MARGIN_RATIO",
    "MANA_CONTEXT_DEFAULT_OUTPUT_RATIO",
    "MANA_CONTEXT_HISTORICAL_PREDICTION_ENABLED",
    "MANA_CONTEXT_UNKNOWN_MODEL_POLICY",
    "MANA_CONTEXT_UNKNOWN_MODEL_CONTEXT_WINDOW",
    "MANA_CONTEXT_UNKNOWN_MODEL_MAX_OUTPUT_TOKENS",
    "MANA_SEARCH_ENABLE_WEB",
    "MANA_CODING_RESEARCH_ENABLED",
    "MANA_CODING_RESEARCH_MAX_SEARCHES",
    "MANA_CODING_RESEARCH_MAX_ROUNDS",
    "MANA_SEARCH_ENABLE_GITHUB",
    "MANA_GITHUB_CREDENTIAL_SOURCE",
    "MANA_GITHUB_SECRET_REF",
    "MANA_GITHUB_METADATA_ENABLED",
    "MANA_SEARCH_MAX_RESULTS",
    "MANA_SEARCH_TIMEOUT_SECONDS",
    "MANA_SEARCH_MEMORY_TTL_DAYS",
    "MANA_MEMORY_MODE",
    "MANA_MEMORY_PROVIDER",
    "MANA_MEMORY_FALLBACK_TO_INTERNAL",
    "MANA_MEMORY_SECRET_REF",
    "MEM0_ORG_ID",
    "MEM0_PROJECT_ID",
    "MEM0_BASE_URL",
    "MANA_MEMORY_TIMEOUT_SECONDS",
    "MANA_WEB_SEARCH_PROVIDER",
    "MANA_WEB_SEARCH_MAX_RESULTS",
    "MANA_WEB_SEARCH_ENGINE_ID",
    "MANA_WEB_SEARCH_BASE_URL",
    "MANA_WEB_SEARCH_ENDPOINT",
    "MANA_WEB_SEARCH_QUERY_PARAM",
    "MANA_SEARCH_MAX_INJECTED_RESULTS",
    "MANA_SEARCH_MAX_SUMMARY_WORDS",
    "MANA_SEARCH_ENABLE_ASK_AGENT",
    "MANA_BROWSER_ENABLED",
    "MANA_WORKER_GATEWAY_ENABLED",
    "MANA_WORKER_GATEWAY_PUBLIC_URL",
    "MANA_WORKER_GATEWAY_ALLOW_INSECURE_HTTP",
    "MANA_WORKER_GATEWAY_LOCAL_DEV",
    "MANA_ACP_ENABLED",
    "MANA_ACP_ALLOWED_ROOTS",
    "MANA_ACP_MCP_FORWARDING",
    "MANA_ACP_SESSION_LOAD",
    "MANA_ACP_SESSION_RETENTION_DAYS",
    "MANA_A2A_SERVER_ENABLED",
    "MANA_A2A_HOST",
    "MANA_A2A_PORT",
    "MANA_A2A_PUBLIC_BASE_URL",
    "MANA_A2A_ENABLED_SKILLS",
    "MANA_A2A_STREAMING",
    "MANA_A2A_PUSH_NOTIFICATIONS",
    "MANA_A2A_TASK_RETENTION_DAYS",
    "MANA_A2A_MAX_REQUEST_BYTES",
    "MANA_A2A_MAX_ARTIFACT_BYTES",
    "MANA_A2A_MAX_CONCURRENT_TASKS",
    "MANA_A2A_DELEGATION_ENABLED",
    "MANA_A2A_MAX_DELEGATION_DEPTH",
    "MANA_CANVAS_ENABLED",
    "MANA_CANVAS_PROTOCOL_VERSIONS",
    "MANA_CANVAS_DEFAULT_PROTOCOL_VERSION",
    "MANA_CANVAS_ALLOWED_CATALOGS",
    "MANA_CANVAS_ACCEPT_INLINE_CATALOGS",
    "MANA_CANVAS_ALLOW_LOCALHOST",
    "MANA_CANVAS_MAX_ACTIVE_SURFACES",
    "MANA_CANVAS_MAX_COMPONENTS",
    "MANA_CANVAS_MAX_EVENT_BYTES",
    "MANA_CANVAS_MAX_DEPTH",
    "MANA_CANVAS_SNAPSHOT_INTERVAL",
    "MANA_CANVAS_GENERATION_TIMEOUT_SECONDS",
    "MANA_CANVAS_SURFACE_EXPIRY_SECONDS",
    "MANA_CANVAS_ACTION_TIMEOUT_SECONDS",
    "MANA_CANVAS_VALIDATION_RETRY_LIMIT",
    "MANA_CANVAS_MAX_UPDATES_PER_SECOND",
    "MANA_CANVAS_WEBSOCKET_QUEUE_SIZE",
    "MANA_CANVAS_ALLOWED_IMAGE_SCHEMES",
    "MANA_CANVAS_ALLOWED_ARTIFACT_SCHEMES",
    "MANA_CANVAS_DEVELOPER_DIAGNOSTICS",
    "MANA_BROWSER_HEADLESS",
    "MANA_BROWSER_TIMEOUT_SECONDS",
    "MANA_BROWSER_PERSIST_AUTH",
    "MANA_BROWSER_DOWNLOAD_MAX_MB",
    "MANA_BROWSER_UPLOAD_ROOTS",
    "MANA_BROWSER_ARTIFACT_DIR",
    "MANA_BROWSER_PROFILE_MAX_AGE_DAYS",
    "media",
    "live",
    "MANA_COMPUTER_CONTROL_ENABLED",
    "MANA_MANAGED_WORKTREES_ENABLED",
    "MANA_TRANSACTIONAL_ALWAYS_APPROVE",
    "computer_control",
    "MANA_CODING_BACKEND",
    "MANA_CODEX_ENABLED",
    "MANA_CODEX_MAX_WORKERS",
    "MANA_CODEX_STREAM_EVENTS",
    "MANA_CODEX_WORKTREE_ISOLATION",
    "MANA_CODEX_TASK_TIMEOUT_SECONDS",
    "MANA_CODEX_ALLOW_NETWORK",
    "MANA_CODEX_MODEL",
    "MANA_CODEX_BIN",
    "MANA_INTERNAL_CODING_ENABLED",
    "MANA_INTERNAL_PROGRAMMATIC_TOOL_CALLING",
    "MANA_INTERNAL_USE_REGISTERED_TOOLS",
    "MANA_INTERNAL_MAX_TOOL_CALLS",
    "MANA_TOOL_UTILITY_MODE",
    "coding_engine",
    "MANA_AUTO_CHAT_TOOL_SURFACE",
    "MANA_LANE_CONTRACTS",
    "MANA_LANE_GLOBAL_WORKER_LIMIT",
    "MANA_LANE_PROVIDER_LIMITS",
    "MANA_LANE_SESSION_TOKEN_BUDGET",
    "MANA_LANE_GLOBAL_TOKEN_BUDGET",
    "MANA_ADAPTIVE_MULTI_AGENT_ENABLED",
    "MANA_AGENT_CONSULTATION_ENABLED",
    "MANA_AGENT_BROADCAST_ENABLED",
    "MANA_CODING_SLOTS",
    "MANA_TOOLS_MODEL_SLOTS",
    "MANA_AGENT_MAX_CONCURRENT_MODEL_CALLS",
    "MANA_AGENT_MAX_CONCURRENT_TOOLS",
    "MANA_CONSULTATION_MAX_ROUNDS",
    "MANA_CONSULTATION_MAX_PEERS",
    "MANA_CONSULTATION_DEADLINE_SECONDS",
    "MANA_AGENT_SLOT_OVERRIDES",
]


class UserConfigError(RuntimeError):
    pass


def ensure_user_config_dir() -> Path:
    directory = config_dir()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        directory.chmod(0o700)
    except OSError:
        pass
    return directory


def _read_toml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("rb") as handle:
        data = tomllib.load(handle)
    if not isinstance(data, dict):
        return {}
    return dict(data)


def load_user_config() -> dict[str, Any]:
    return _read_toml(config_file())


def load_user_secrets() -> dict[str, Any]:
    return _read_toml(secrets_file())


def _toml_scalar(value: Any) -> str:
    if value is None:
        raise UserConfigError("TOML configuration cannot serialize an unset value.")
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return str(value)
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, list):
        return "[" + ", ".join(_toml_scalar(item) for item in value) + "]"
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{_toml_key(str(key))} = {_toml_scalar(item)}"
            for key, item in value.items() if item is not None) + " }"
    text = str(value)
    return json.dumps(text, ensure_ascii=False)


def _toml_key(value: str) -> str:
    """Quote dotted/special keys so permission scopes remain literal TOML keys."""
    import re

    return value if re.fullmatch(r"[A-Za-z0-9_-]+", value) else json.dumps(value, ensure_ascii=False)


def _write_toml(path: Path, values: dict[str, Any], *, mode: int = 0o600) -> None:
    ensure_user_config_dir()
    ordered_keys = [key for key in CONFIG_WRITE_ORDER if key in values]
    ordered_keys.extend(sorted(key for key in values if key not in set(ordered_keys)))
    lines = [
        f"{_toml_key(key)} = {_toml_scalar(values[key])}"
        for key in ordered_keys
        if values[key] is not None and not isinstance(values[key], dict)
    ]

    def append_tables(prefix: str, table: dict[str, Any]) -> None:
        scalar_items = [
            (key, value)
            for key, value in table.items()
            if value is not None and not isinstance(value, dict)
        ]
        if scalar_items:
            if lines and lines[-1] != "":
                lines.append("")
            lines.append(f"[{prefix}]")
            lines.extend(
                f"{_toml_key(key)} = {_toml_scalar(value)}"
                for key, value in scalar_items
            )
        for key, value in table.items():
            if isinstance(value, dict):
                append_tables(f"{prefix}.{_toml_key(key)}", value)

    for key in ordered_keys:
        value = values[key]
        if isinstance(value, dict):
            append_tables(_toml_key(key), value)
    payload = "\n".join(lines).rstrip() + "\n"
    temp_path: Path | None = None
    try:
        fd, temp_name = tempfile.mkstemp(
            prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
        )
        temp_path = Path(temp_name)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        temp_path.chmod(mode)
        os.replace(temp_path, path)
    except OSError as exc:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
        raise UserConfigError(
            f"Could not save {path.name}; the previous configuration was preserved."
        ) from exc
    try:
        path.chmod(mode)
    except OSError:
        pass


def _save_user_config_locked(values: dict[str, Any], *, merge: bool) -> None:
    current = load_user_config() if merge else {}
    current.update(
        {key: value for key, value in values.items()
         if key not in SECRET_KEYS and key not in NON_PERSISTED_SECRET_KEYS}
    )
    _write_toml(config_file(), current, mode=0o600)


def save_user_config(
    values: dict[str, Any], *, merge: bool = True, expected: dict[str, Any] | None = None,
) -> None:
    with config_lock(config_file()):
        _check_config_expectations(expected)
        if merge and values.keys() & _LEGACY_CUSTOM_CONFIG_KEYS:
            with config_lock(secrets_file()):
                _save_legacy_custom_connection_locked()
        _save_user_config_locked(values, merge=merge)


def save_user_secrets(values: dict[str, Any], *, merge: bool = True) -> None:
    with config_lock(secrets_file()):
        _save_user_secrets_locked(values, merge=merge)


def _save_user_secrets_locked(values: dict[str, Any], *, merge: bool) -> None:
    from mana_agent.config.provider_credentials import managed_key_names, read_keys, remove_key, set_key

    managed = managed_key_names()
    supplied = {key: values[key] for key in managed if key in values}
    existing = load_user_secrets()
    current = existing if merge else {key: value for key, value in existing.items() if key in MANAGED_SECRET_KEYS}
    stored = read_keys() if supplied else {}
    for name, value in supplied.items():
        if value and str(value) != stored.get(name):
            set_key(name, str(value))
        current.pop(name, None)
    current.update({key: value for key, value in values.items() if key in SECRET_KEYS and key not in managed})
    _write_toml(secrets_file(), current, mode=0o600)
    for name, value in supplied.items():
        if not value:
            remove_key(name)


def change_integration_secret(name: str, value: str | None) -> None:
    """Migrate or remove a first-party key without reviving an old file value."""
    from mana_agent.config.provider_credentials import KEY_NAMES, set_key, remove_key

    if name not in KEY_NAMES | {"MANA_GITHUB_TOKEN", "MANA_WEB_SEARCH_API_KEY"}:
        raise ValueError("Unknown integration credential.")
    path = secrets_file()
    with config_lock(config_file()), config_lock(path):
        if name in {"OPENAI_API_KEY", "CUSTOM_API_KEY"}:
            _save_legacy_custom_connection_locked()
        # Unlike the deprecated discovery reader, a broken secret file must
        # stop an edit so a partial or malformed file is never overwritten.
        current = _read_toml(path)
        if value is not None:
            set_key(name, value)
        if name in current:
            del current[name]
            _write_toml(path, current)
        if value is None:
            remove_key(name)


def save_managed_user_secret(name: str, value: str) -> None:
    """Persist one allowlisted non-config secret in Mana's protected store."""
    if name not in MANAGED_SECRET_KEYS:
        raise UserConfigError(f"Secret {name!r} is not an allowlisted managed secret.")
    clean_value = str(value).strip()
    if not clean_value:
        raise UserConfigError(f"Secret {name!r} cannot be empty.")
    with config_lock(secrets_file()):
        current = load_user_secrets()
        current[name] = clean_value
        _write_toml(secrets_file(), current, mode=0o600)


def delete_managed_user_secret(name: str) -> None:
    """Remove one allowlisted managed secret without affecting other credentials."""
    if name not in MANAGED_SECRET_KEYS:
        raise UserConfigError(f"Secret {name!r} is not an allowlisted managed secret.")
    with config_lock(secrets_file()):
        current = load_user_secrets()
        current.pop(name, None)
        _write_toml(secrets_file(), current, mode=0o600)


def save_ssh_password(name: str, password: str) -> str:
    """Securely persist an SSH password in Mana's protected secrets store (0o600)."""
    clean_name = str(name).strip()
    if not clean_name:
        raise UserConfigError("SSH profile name cannot be empty.")
    if not password:
        raise UserConfigError("SSH password cannot be empty.")
    with config_lock(secrets_file()):
        current = load_user_secrets()
        ssh_passwords = current.get("ssh_passwords", {})
        if not isinstance(ssh_passwords, dict):
            ssh_passwords = {}
        ssh_passwords[clean_name] = password
        current["ssh_passwords"] = ssh_passwords
        _write_toml(secrets_file(), current, mode=0o600)
        return f"secret://ssh/{clean_name}"


def get_ssh_password(ref: str | None = None, *, profile_name: str | None = None) -> str | None:
    """Resolve an SSH password from environment variables or Mana's secure secrets store."""
    target_name = (profile_name or "").strip()
    normalized_ref = str(ref or "").strip()

    if normalized_ref:
        if normalized_ref.startswith("env://"):
            var_name = normalized_ref.removeprefix("env://")
            val = os.environ.get(var_name)
            return str(val) if val is not None else None
        if normalized_ref.startswith("mana-secret://"):
            sec_key = normalized_ref.removeprefix("mana-secret://")
            secrets = load_user_secrets()
            val = secrets.get(sec_key)
            return str(val) if val is not None else None
        if normalized_ref.startswith("secret://ssh/"):
            sec_name = normalized_ref.removeprefix("secret://ssh/")
            secrets = load_user_secrets()
            passwords = secrets.get("ssh_passwords", {})
            if isinstance(passwords, dict) and sec_name in passwords:
                return str(passwords[sec_name])
            val = secrets.get(f"SSH_PASSWORD_{sec_name.upper()}")
            if val is not None:
                return str(val)
            env_val = os.environ.get(f"SSH_PASSWORD_{sec_name.upper()}") or os.environ.get(f"MANA_SSH_PASSWORD_{sec_name.upper()}")
            if env_val is not None:
                return str(env_val)
            return None
        secrets = load_user_secrets()
        passwords = secrets.get("ssh_passwords", {})
        if isinstance(passwords, dict) and normalized_ref in passwords:
            return str(passwords[normalized_ref])
        if normalized_ref in secrets:
            return str(secrets[normalized_ref])
        env_val = os.environ.get(normalized_ref)
        if env_val is not None:
            return str(env_val)

    if target_name:
        secrets = load_user_secrets()
        passwords = secrets.get("ssh_passwords", {})
        if isinstance(passwords, dict) and target_name in passwords:
            return str(passwords[target_name])
        upper_key = f"SSH_PASSWORD_{target_name.upper()}"
        if upper_key in secrets:
            return str(secrets[upper_key])
        env_val = os.environ.get(upper_key) or os.environ.get(f"MANA_SSH_PASSWORD_{target_name.upper()}")
        if env_val is not None:
            return str(env_val)

    return None


def delete_ssh_password(name: str) -> None:
    """Remove a saved SSH password from Mana's protected store."""
    clean_name = str(name).strip()
    if not clean_name:
        return
    with config_lock(secrets_file()):
        current = load_user_secrets()
        passwords = current.get("ssh_passwords", {})
        if isinstance(passwords, dict) and clean_name in passwords:
            del passwords[clean_name]
            current["ssh_passwords"] = passwords
            _write_toml(secrets_file(), current, mode=0o600)


def _check_config_expectations(expected: dict[str, Any] | None) -> None:
    if expected is not None:
        current = load_effective_settings()
        if any(current.get(name) != previous for name, previous in expected.items()):
            raise UserConfigError("Shared settings changed. Reload configuration before saving.")


def save_effective_user_config(
    values: dict[str, Any], *, merge: bool = True, expected: dict[str, Any] | None = None
) -> None:
    with config_lock(config_file()), config_lock(secrets_file()):
        _check_config_expectations(expected)
        if merge and values.keys() & (_LEGACY_CUSTOM_CONFIG_KEYS | {"OPENAI_API_KEY", "CUSTOM_API_KEY"}):
            _save_legacy_custom_connection_locked()
        _save_user_secrets_locked(values, merge=merge)
        _save_user_config_locked(values, merge=merge)


def has_user_config() -> bool:
    return config_file().exists() or secrets_file().exists()


def load_user_identity() -> dict[str, Any]:
    path = identity_file()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return dict(data)
    except Exception:
        return {}
    return {}


def save_user_identity(values: dict[str, Any]) -> None:
    ensure_user_config_dir()
    path = identity_file()
    text = json.dumps(values, indent=2) + "\n"
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            delete=False,
        ) as handle:
            temp_path = Path(handle.name)
            handle.write(text)
        temp_path.replace(path)
    except OSError as exc:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
        raise UserConfigError(
            f"Could not save {path.name}; the previous identity was preserved."
        ) from exc
    try:
        path.chmod(0o600)
    except OSError:
        pass


def resolve_local_user_id(settings: Any | None = None) -> str:
    """Resolve a stable Mana application user identity.

    Local authentication resolves to a persistent application identity stored
    in ~/.mana/identity.json or user configuration. It deliberately avoids
    using root, $USER, UID, hostname, or process ownership.
    """
    import uuid

    if settings is not None:
        configured_id = str(
            getattr(settings, "mana_user_id", "")
            or getattr(settings, "memory_user_id", "")
            or ""
        ).strip()
        if configured_id:
            return configured_id

    user_cfg = load_user_config()
    cfg_user_id = str(
        user_cfg.get("MANA_USER_ID")
        or user_cfg.get("mana_user_id")
        or user_cfg.get("user_id")
        or ""
    ).strip()
    if cfg_user_id:
        return cfg_user_id

    identity = load_user_identity()
    identity_user_id = str(identity.get("user_id") or "").strip()
    if identity_user_id:
        return identity_user_id

    new_user_id = f"user_{uuid.uuid4().hex[:20]}"
    try:
        save_user_identity(
            {
                "user_id": new_user_id,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "schema_version": 1,
            }
        )
    except Exception:
        pass
    return new_user_id


def is_user_config_valid() -> bool:
    from mana_agent.config.inference_provider import credentials_from_mapping

    effective = load_effective_settings(include_env=False)
    try:
        api_key, base_url = credentials_from_mapping(effective)
    except KeyError:
        return False
    return bool(
        api_key.strip() and base_url
        and str(effective.get("OPENAI_CHAT_MODEL", "") or "").strip()
    )


def _legacy_custom_base_url(config: dict[str, Any]) -> str:
    if "CUSTOM_BASE_URL" in config:
        return ""
    base_url = str(config.get("OPENAI_BASE_URL") or "").strip().rstrip("/")
    if not base_url or str(config.get("MANA_AI_PROVIDER") or "").strip().lower() == "custom":
        return base_url
    from mana_agent.config.model_catalog import is_qwen_token_plan

    if is_qwen_token_plan("openai", base_url):
        return base_url
    return ""


def _save_legacy_custom_connection_locked() -> None:
    """Materialize a legacy pair before an edit can change its source."""
    from mana_agent.config.provider_credentials import key_state, read_key, set_key

    config = load_user_config()
    base_url = _legacy_custom_base_url(config)
    if not base_url:
        return
    secrets = load_user_secrets()
    if "CUSTOM_API_KEY" not in secrets and key_state("CUSTOM_API_KEY") == "absent":
        if key_state("OPENAI_API_KEY") != "absent":
            key = read_key("OPENAI_API_KEY")
            if key:
                set_key("CUSTOM_API_KEY", key)
        else:
            key = secrets.get("OPENAI_API_KEY", config.get("OPENAI_API_KEY"))
            if key:
                _save_user_secrets_locked({"CUSTOM_API_KEY": key}, merge=True)
    _save_user_config_locked({"CUSTOM_BASE_URL": base_url}, merge=True)


def load_effective_settings(*, include_env: bool = False) -> dict[str, Any]:
    """Load Mana-managed settings exclusively from the user configuration.

    All settings are loaded from ~/.mana/config.toml and ~/.mana/secrets.toml.
    Environment variables and .env files are deliberately not loaded by default,
    but may be explicitly requested by internal components (like the API or
    worker gateway) using include_env=True.
    """
    values = dict(DEFAULT_USER_CONFIG)
    user_values = load_user_config()
    legacy_coding = user_values.get("coding_engine")
    if isinstance(legacy_coding, dict) and "mode" in legacy_coding and "MANA_CODING_BACKEND" not in user_values:
        user_values = {**user_values, "MANA_CODING_BACKEND": legacy_coding["mode"]}
    values.update(user_values)
    from mana_agent.config.provider_credentials import read_keys

    secret_values = {**load_user_secrets(), **read_keys()}
    values.update(secret_values)
    if include_env:
        explicit = {**user_values, **secret_values}
        for key in set(DEFAULT_USER_CONFIG) | set(FIELD_NAME_BY_ENV) | SECRET_KEYS:
            if key not in explicit and key in os.environ:
                values[key] = os.environ[key]
    if not values.get("CUSTOM_BASE_URL"):
        legacy_custom_url = _legacy_custom_base_url(user_values)
        if legacy_custom_url:
            values["CUSTOM_BASE_URL"] = legacy_custom_url
            # Reuse the pair from the saved installation only. Keep unavailable
            # or revoked managed credentials from falling back to a legacy key.
            if "CUSTOM_API_KEY" not in values:
                values["CUSTOM_API_KEY"] = secret_values.get("OPENAI_API_KEY", user_values.get("OPENAI_API_KEY", ""))
    if user_values.get("LLM_MODEL") and not user_values.get("OPENAI_CHAT_MODEL"):
        values["OPENAI_CHAT_MODEL"] = user_values["LLM_MODEL"]
    if not values.get("LLM_MODEL") and values.get("OPENAI_CHAT_MODEL"):
        values["LLM_MODEL"] = values["OPENAI_CHAT_MODEL"]

    # Support nested YAML/TOML openai.batch configuration
    openai_cfg = user_values.get("openai") or values.get("openai")
    if isinstance(openai_cfg, dict):
        batch_cfg = openai_cfg.get("batch")
        if isinstance(batch_cfg, dict):
            if "enabled" in batch_cfg:
                values["OPENAI_BATCH_ENABLED"] = bool(batch_cfg["enabled"])
            if "mode" in batch_cfg:
                values["OPENAI_BATCH_MODE"] = str(batch_cfg["mode"]).lower()
            if "endpoint" in batch_cfg:
                values["OPENAI_BATCH_ENDPOINT"] = str(batch_cfg["endpoint"])
            if "completion_window" in batch_cfg:
                values["OPENAI_BATCH_COMPLETION_WINDOW"] = str(batch_cfg["completion_window"])
            if "min_requests" in batch_cfg:
                values["OPENAI_BATCH_MIN_REQUESTS"] = int(batch_cfg["min_requests"])
            if "always_enable_if_supported" in batch_cfg:
                values["OPENAI_BATCH_ALWAYS_ENABLE_IF_SUPPORTED"] = bool(batch_cfg["always_enable_if_supported"])
            if "max_requests_per_batch" in batch_cfg:
                values["OPENAI_BATCH_MAX_REQUESTS_PER_BATCH"] = int(batch_cfg["max_requests_per_batch"])
            if "max_file_size_mb" in batch_cfg:
                values["OPENAI_BATCH_MAX_FILE_SIZE_MB"] = int(batch_cfg["max_file_size_mb"])
            if "auto_resume" in batch_cfg:
                values["OPENAI_BATCH_AUTO_RESUME"] = bool(batch_cfg["auto_resume"])
            if "retry_failed_requests" in batch_cfg:
                values["OPENAI_BATCH_RETRY_FAILED_REQUESTS"] = bool(batch_cfg["retry_failed_requests"])
            if "cost_optimization" in batch_cfg:
                values["OPENAI_BATCH_COST_OPTIMIZATION"] = bool(batch_cfg["cost_optimization"])

    # Support execution.approval_mode configuration
    exec_cfg = user_values.get("execution") or values.get("execution")
    if isinstance(exec_cfg, dict) and "approval_mode" in exec_cfg:
        values["MANA_AGENT_APPROVAL_MODE"] = str(exec_cfg["approval_mode"]).strip()

    return values


def settings_source_for_pydantic() -> dict[str, Any]:
    effective = load_effective_settings(include_env=False)
    return {
        env_name: effective[env_name]
        for env_name in FIELD_NAME_BY_ENV
        if env_name in effective and effective[env_name] not in (None, "")
    }


def get_setting(name: str, default: Any = None) -> Any:
    return load_effective_settings(include_env=False).get(name, default)


def mask_secret(value: Any) -> str:
    text = str(value or "")
    if not text:
        return ""
    if len(text) <= 4:
        return "****"
    return "*" * max(8, min(12, len(text) - 4)) + text[-4:]


def masked_config_summary() -> dict[str, Any]:
    values = load_effective_settings(include_env=True)
    return {
        key: mask_secret(value) if key in SECRET_KEYS | MANAGED_SECRET_KEYS else value
        for key, value in sorted(values.items())
    }


def validate_base_url(value: str) -> str:
    text = str(value or "").strip()
    if not (text.startswith("http://") or text.startswith("https://")):
        raise UserConfigError("Base URL must begin with http:// or https://.")
    return text.rstrip("/")


def validate_positive_int(
    name: str, value: Any, *, minimum: int = 1, maximum: int = 1000
) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise UserConfigError(f"{name} must be an integer.") from exc
    if parsed < minimum or parsed > maximum:
        raise UserConfigError(f"{name} must be between {minimum} and {maximum}.")
    return parsed


def validate_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value or "").strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off", ""}:
        return False
    raise UserConfigError(f"Invalid boolean value: {value!r}.")


def validate_model_level(value: str) -> str:
    allowed = {
        "MODEL_LEVEL_1_FAST_TOOL",
        "MODEL_LEVEL_2_CODING",
        "MODEL_LEVEL_3_HIGH_REASONING",
    }
    text = str(value or "").strip()
    if not text:
        raise UserConfigError("Model assignment cannot be empty.")
    # Advanced role mapping may store a direct (preferably provider-qualified)
    # model ID. Symbolic level names remain strictly validated.
    if text.startswith("MODEL_LEVEL_") and text not in allowed:
        raise UserConfigError(
            f"Model level must be one of: {', '.join(sorted(allowed))}."
        )
    return text


def validate_config_values(values: dict[str, Any]) -> dict[str, Any]:
    cleaned = dict(values)
    if "MANA_ACTIVITY_VISIBILITY" in cleaned and cleaned["MANA_ACTIVITY_VISIBILITY"] not in {"minimal", "normal", "verbose"}:
        raise UserConfigError("MANA_ACTIVITY_VISIBILITY must be minimal, normal, or verbose.")
    if "spirit" in cleaned:
        from mana_agent.spirit.registry import resolve_spirit
        from mana_agent.spirit.schema import SpiritSettings

        raw_spirit = cleaned["spirit"]
        if not isinstance(raw_spirit, dict):
            raise UserConfigError("spirit must be a TOML table.")
        spirit_settings = SpiritSettings.model_validate(raw_spirit)
        resolve_spirit(spirit_id=spirit_settings.id, spirit_version=spirit_settings.version)
        cleaned["spirit"] = spirit_settings.model_dump(mode="json")
    if "media" in cleaned:
        from mana_agent.media.config import MediaConfig

        raw_media = cleaned["media"]
        if not isinstance(raw_media, dict):
            raise UserConfigError("media must be a TOML table.")
        cleaned["media"] = MediaConfig.model_validate(raw_media).model_dump(mode="json")
    if "computer_control" in cleaned:
        from mana_agent.integrations.computer_control.config import (
            ComputerControlSettings,
        )

        raw_computer = cleaned["computer_control"]
        if not isinstance(raw_computer, dict):
            raise UserConfigError("computer_control must be a TOML table.")
        cleaned["computer_control"] = ComputerControlSettings.model_validate(
            raw_computer
        ).model_dump(mode="json")
    if "teach" in cleaned:
        from mana_agent.teach.config import TeachSettings

        raw_teach = cleaned["teach"]
        if not isinstance(raw_teach, dict):
            raise UserConfigError("teach must be a TOML table.")
        cleaned["teach"] = TeachSettings.model_validate(raw_teach).model_dump(
            mode="json"
        )
    if "live" in cleaned:
        from mana_agent.live.config import LiveConfig

        raw_live = cleaned["live"]
        if not isinstance(raw_live, dict):
            raise UserConfigError("live must be a TOML table.")
        cleaned["live"] = LiveConfig.model_validate(raw_live).model_dump(
            mode="json"
        )
    from mana_agent.config.provider_registry import PROVIDERS, provider_credential_env_names

    for provider in PROVIDERS.all():
        _, base_key = provider_credential_env_names(provider.id)
        if cleaned.get(base_key):
            cleaned[base_key] = validate_base_url(str(cleaned[base_key]))
    if cleaned.get("MANA_AI_PROVIDER"):
        raw_p = str(cleaned["MANA_AI_PROVIDER"] or "").strip().lower()
        if raw_p in {"x-ai", "grok"}:
            cleaned["MANA_AI_PROVIDER"] = "xai"
    if cleaned.get("MANA_WORKER_GATEWAY_PUBLIC_URL"):
        cleaned["MANA_WORKER_GATEWAY_PUBLIC_URL"] = validate_base_url(
            str(cleaned["MANA_WORKER_GATEWAY_PUBLIC_URL"])
        )
    for name in (
        "DEFAULT_TOP_K",
        "MANA_SEARCH_MAX_RESULTS",
        "MANA_SEARCH_TIMEOUT_SECONDS",
        "MANA_SEARCH_MEMORY_TTL_DAYS",
        "MANA_MEMORY_TIMEOUT_SECONDS",
        "MANA_WEB_SEARCH_MAX_RESULTS",
        "MANA_LANE_GLOBAL_WORKER_LIMIT",
        "MANA_CODING_SLOTS",
        "MANA_AGENT_MAX_CONCURRENT_MODEL_CALLS",
        "MANA_AGENT_MAX_CONCURRENT_TOOLS",
        "MANA_CONSULTATION_MAX_ROUNDS",
        "MANA_CONSULTATION_MAX_PEERS",
        "MANA_CONSULTATION_DEADLINE_SECONDS",
    ):
        if name in cleaned:
            cleaned[name] = validate_positive_int(
                name, cleaned[name], minimum=1, maximum=1000
            )
    if "MANA_TOOLS_MODEL_SLOTS" in cleaned:
        cleaned["MANA_TOOLS_MODEL_SLOTS"] = validate_positive_int(
            "MANA_TOOLS_MODEL_SLOTS", cleaned["MANA_TOOLS_MODEL_SLOTS"], minimum=0, maximum=8
        )
    for name in ("MANA_LANE_SESSION_TOKEN_BUDGET", "MANA_LANE_GLOBAL_TOKEN_BUDGET"):
        if name in cleaned:
            value = int(cleaned[name] or 0)
            if value < 0:
                raise UserConfigError(
                    f"{name} must be zero (unlimited) or a positive integer."
                )
            cleaned[name] = value
    for name, maximum in (("MANA_CODING_RESEARCH_MAX_SEARCHES", 200), ("MANA_CODING_RESEARCH_MAX_ROUNDS", 40)):
        if name in cleaned:
            cleaned[name] = validate_positive_int(name, cleaned[name], minimum=0, maximum=maximum)
    for name in (
        "MANA_SEARCH_ENABLE_WEB",
        "MANA_CODING_RESEARCH_ENABLED",
        "MANA_SEARCH_ENABLE_GITHUB",
        "MANA_LLM_SUPPORTS_RESPONSES_API",
        "MANA_LLM_SUPPORTS_DECISIONS_API",
        "MANA_LLM_SUPPORTS_CHAT_COMPLETIONS",
        "MANA_DECISIONS_ENABLED",
        "MANA_LLM_SUPPORTS_TOOLS",
        "MANA_LLM_SUPPORTS_REASONING",
        "MANA_LLM_SUPPORTS_TOOLS_WITH_CHAT_REASONING",
        "MANA_MEMORY_FALLBACK_TO_INTERNAL",
        "MANA_WORKER_GATEWAY_ENABLED",
        "MANA_WORKER_GATEWAY_ALLOW_INSECURE_HTTP",
        "MANA_WORKER_GATEWAY_LOCAL_DEV",
        "MANA_ADAPTIVE_MULTI_AGENT_ENABLED",
        "MANA_AGENT_CONSULTATION_ENABLED",
        "MANA_AGENT_BROADCAST_ENABLED",
    ):
        if name in cleaned:
            if str(cleaned[name] or "").strip():
                cleaned[name] = validate_bool(cleaned[name])
    if "MANA_MEMORY_MODE" in cleaned or "MANA_MEMORY_PROVIDER" in cleaned:
        from mana_agent.memory.config import MemoryConfig

        MemoryConfig(
            mode=str(cleaned.get("MANA_MEMORY_MODE") or "internal").lower(),
            provider=str(cleaned.get("MANA_MEMORY_PROVIDER") or "mana").lower(),
            fallback_to_internal=bool(
                cleaned.get("MANA_MEMORY_FALLBACK_TO_INTERNAL", False)
            ),
            api_key=str(
                cleaned.get("SUPERMEMORY_API_KEY") or cleaned.get("MEM0_API_KEY") or ""
            ),
            secret_ref=str(cleaned.get("MANA_MEMORY_SECRET_REF") or ""),
            org_id=str(cleaned.get("MEM0_ORG_ID") or ""),
            project_id=str(cleaned.get("MEM0_PROJECT_ID") or ""),
            base_url=str(
                cleaned.get("SUPERMEMORY_BASE_URL")
                or cleaned.get("MEM0_BASE_URL")
                or ""
            ),
            timeout_seconds=float(cleaned.get("MANA_MEMORY_TIMEOUT_SECONDS") or 15),
        ).validate()
    if "coding_engine" in cleaned:
        raw_ce = cleaned["coding_engine"]
        if not isinstance(raw_ce, dict):
            raise UserConfigError("coding_engine must be a TOML table or dictionary.")
        from mana_agent.coding.models import CodingEngineSettings
        try:
            ce_settings = CodingEngineSettings.model_validate(raw_ce)
        except Exception as exc:
            raise UserConfigError(f"Invalid coding_engine configuration: {exc}") from exc
        cleaned["coding_engine"] = ce_settings.model_dump(mode="json")
        mode = ce_settings.mode.lower()
        if mode in {"internal", "external", "codex"}:
            cleaned.setdefault("MANA_CODING_BACKEND", mode)
        if ce_settings.internal:
            cleaned["MANA_INTERNAL_CODING_ENABLED"] = ce_settings.internal.enabled
            cleaned["MANA_INTERNAL_PROGRAMMATIC_TOOL_CALLING"] = ce_settings.internal.programmatic_tool_calling
            cleaned["MANA_INTERNAL_USE_REGISTERED_TOOLS"] = ce_settings.internal.use_registered_tools
            cleaned["MANA_INTERNAL_MAX_TOOL_CALLS"] = ce_settings.internal.max_tool_calls
            cleaned["MANA_TOOL_UTILITY_MODE"] = ce_settings.internal.tool_utility_mode
        if ce_settings.external:
            cleaned["MANA_CODEX_ENABLED"] = ce_settings.external.enabled
    if "MANA_CODING_BACKEND" in cleaned:
        backend_val = str(cleaned.get("MANA_CODING_BACKEND") or "").strip().lower()
        if backend_val and backend_val not in {"codex", "external", "internal"}:
            raise UserConfigError(
                f"MANA_CODING_BACKEND must be 'internal', 'external', or 'codex' (got '{backend_val}')."
            )
        cleaned["MANA_CODING_BACKEND"] = backend_val or DEFAULT_CODING_BACKEND
    for name in (
        "MANA_MODEL_MAIN",
        "MANA_MODEL_HEAD_DECISION",
        "MANA_MODEL_PLANNER",
        "MANA_MODEL_CODING",
        "MANA_MODEL_VERIFIER",
        "MANA_MODEL_REVIEWER",
        "MANA_MODEL_TOOL",
        "MANA_MODEL_TOOL_WORKER",
        "MANA_MODEL_SUMMARIZER",
    ):
        if name in cleaned:
            cleaned[name] = validate_model_level(str(cleaned[name]))
    for name in (
        "MODEL_LEVEL_1_FAST_TOOL",
        "MODEL_LEVEL_2_CODING",
        "MODEL_LEVEL_3_HIGH_REASONING",
    ):
        if name in cleaned:
            cleaned[name] = str(cleaned[name] or "").strip()
    return cleaned


@dataclass(frozen=True, slots=True)
class CachedModels:
    provider: str
    base_url: str
    created_at: str
    models: list[str | dict[str, Any]]


def provider_cache_key(provider: str, base_url: str) -> str:
    p = str(provider or "").strip().lower()
    if p in {"x-ai", "grok"}:
        p = "xai"
    seed = f"{p}|{base_url.rstrip('/')}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:24]


def load_model_cache(provider: str, base_url: str) -> CachedModels | None:
    cache_file = model_cache_file()
    if not cache_file.exists():
        return None
    try:
        data = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    key = provider_cache_key(provider, base_url)
    item = data.get(key)
    if not isinstance(item, dict):
        raw_p = str(provider or "").strip().lower()
        alt_p = "xai" if raw_p == "x-ai" else ("x-ai" if raw_p == "xai" else None)
        if alt_p:
            alt_key = hashlib.sha256(f"{alt_p}|{base_url.rstrip('/')}".encode("utf-8")).hexdigest()[:24]
            item = data.get(alt_key)
    if not isinstance(item, dict) and not str(base_url or "").strip():
        raw_p = str(provider or "").strip().lower()
        if raw_p in {"xai", "x-ai", "grok"}:
            item = data.get(provider_cache_key("xai", "https://api.x.ai/v1"))
    if not isinstance(item, dict):
        return None
    models = [
        model
        for model in item.get("models", [])
        if (isinstance(model, dict) and str(model.get("id") or "").strip())
        or (not isinstance(model, dict) and str(model).strip())
    ]
    return CachedModels(
        provider=str(item.get("provider") or provider),
        base_url=str(item.get("base_url") or base_url),
        created_at=str(item.get("created_at") or ""),
        models=models,
    )


def save_model_cache(
    provider: str, base_url: str, models: list[str | dict[str, Any]]
) -> None:
    ensure_user_config_dir()
    cache_file = model_cache_file()
    with config_lock(cache_file):
        _save_model_cache_locked(cache_file, provider, base_url, models)


def _save_model_cache_locked(
    cache_file: Path, provider: str, base_url: str, models: list[str | dict[str, Any]]
) -> None:
    data: dict[str, Any] = {}
    if cache_file.exists():
        try:
            loaded = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, json.JSONDecodeError):
            data = {}
    p_norm = str(provider or "").strip().lower()
    if p_norm in {"x-ai", "grok"}:
        p_norm = "xai"
    eff_base_url = str(base_url or "").rstrip("/")
    if not eff_base_url and p_norm == "xai":
        eff_base_url = "https://api.x.ai/v1"
    data[provider_cache_key(p_norm, eff_base_url)] = {
        "provider": p_norm,
        "base_url": eff_base_url,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "models": sorted(
            {
                str(item.get("id")) if isinstance(item, dict) else str(item): item
                for item in models
                if (isinstance(item, dict) and item.get("id"))
                or (not isinstance(item, dict) and str(item).strip())
            }.values(),
            key=lambda item: (
                str(item.get("id")) if isinstance(item, dict) else str(item)
            ),
        ),
    }
    payload = json.dumps(data, indent=2, sort_keys=True) + "\n"
    fd, temp_name = tempfile.mkstemp(
        prefix=".model_cache.", suffix=".tmp", dir=str(cache_file.parent)
    )
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        temp_path.chmod(stat.S_IRUSR | stat.S_IWUSR)
        # Windows can reject atomic replacement while another process holds the file open.
        for attempt in range(6):
            try:
                os.replace(temp_path, cache_file)
                break
            except PermissionError as exc:
                if getattr(exc, "winerror", None) not in {5, 32} or attempt == 5:
                    raise
                sleep(0.01 * (2**attempt))
    except OSError:
        temp_path.unlink(missing_ok=True)
        raise
    try:
        cache_file.chmod(stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass


def invalidate_model_cache() -> None:
    cache_file = model_cache_file()
    with config_lock(cache_file):
        cache_file.unlink(missing_ok=True)


def migrate_legacy_config() -> list[str]:
    """Migrate legacy flat settings without losing unknown keys.

    The migration is idempotent. A backup is created only when secrets must be
    removed from the normal configuration file, which is the sole destructive
    schema change.
    """
    current_config_file = config_file()
    current_secrets_file = secrets_file()
    if not current_config_file.exists():
        return []
    config = load_user_config()
    secrets = load_user_secrets()
    messages: list[str] = []
    destructive = False
    for key in SECRET_KEYS:
        value = config.pop(key, None)
        if value not in (None, ""):
            secrets.setdefault(key, value)
            destructive = True
    provider = str(config.get("MANA_AI_PROVIDER") or "").strip()
    if not provider:
        base_url = str(config.get("OPENAI_BASE_URL") or "").lower()
        provider = "nvidia" if "nvidia" in base_url else "openai"
        config["MANA_AI_PROVIDER"] = provider
    # Legacy installs often pointed OPENAI_BASE_URL at NVIDIA while still
    # storing the key as OPENAI_API_KEY. Promote isolated NVIDIA settings when
    # the provider is NVIDIA and dedicated keys are still empty.
    if provider == "nvidia":
        if not str(config.get("NVIDIA_BASE_URL") or "").strip():
            openai_base = str(config.get("OPENAI_BASE_URL") or "").strip()
            if openai_base and "nvidia" in openai_base.lower():
                config["NVIDIA_BASE_URL"] = openai_base
            else:
                config.setdefault(
                    "NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1"
                )
        nvidia_key = str(secrets.get("NVIDIA_API_KEY") or "").strip()
        openai_key = str(secrets.get("OPENAI_API_KEY") or config.get("OPENAI_API_KEY") or "").strip()
        if not nvidia_key and openai_key:
            secrets["NVIDIA_API_KEY"] = openai_key
            messages.append(
                "Copied legacy OPENAI_API_KEY into NVIDIA_API_KEY for the NVIDIA provider."
            )
    from mana_agent.config.provider_registry import qualify_model_id

    chat_model = str(
        config.get("OPENAI_CHAT_MODEL") or config.get("LLM_MODEL") or ""
    ).strip()
    if chat_model and not config.get("MANA_PRIMARY_MODEL"):
        config["MANA_PRIMARY_MODEL"] = qualify_model_id(provider, chat_model)
    config.setdefault("MANA_CONFIGURED_PROVIDERS", [provider])
    config.pop("MANA_EMBEDDING_MODEL", None)
    config.pop("OPENAI_EMBED_MODEL", None)
    config["MANA_CONFIG_SCHEMA_VERSION"] = 3
    if destructive:
        backup = current_config_file.with_suffix(".toml.bak")
        if not backup.exists():
            backup.write_bytes(current_config_file.read_bytes())
            try:
                backup.chmod(0o600)
            except OSError:
                pass
        messages.append(
            f"Moved legacy credentials to {current_secrets_file.name}; backup: {backup.name}."
        )
    save_user_config(config, merge=False)
    if secrets:
        save_user_secrets(secrets, merge=False)
    return messages
