from __future__ import annotations

from mana_agent.multi_agent.runtime.auto_chat import AutoChatMode


def select_mode(
    request: str,
    *,
    explicit_mode: str | None = None,
    candidate_files: tuple[str, ...] = (),
) -> AutoChatMode:
    """Render an explicitly selected mode for the prompt; do not route the request."""
    if explicit_mode:
        normalized = str(explicit_mode).strip().lower().replace("-", "_")
        for mode in AutoChatMode:
            if normalized in {mode.value, mode.name.lower()}:
                return mode
    if candidate_files:
        return AutoChatMode.EDIT
    return AutoChatMode.ANSWER_ONLY

