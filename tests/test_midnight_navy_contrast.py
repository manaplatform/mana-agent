"""WCAG 2.2 contrast checks for the palette consumed by Electron and Textual."""

import asyncio
from itertools import product

import pytest
from rich.syntax import Syntax
from textual.color import Color
from textual.widgets import Button, Static

from mana_agent.chat.history import ChatHistory
from mana_agent.config.session import ConfigurationDraft
from mana_agent.tui.app import ManaChatApp
from mana_agent.tui.configuration_app import ManaConfigurationApp
from mana_agent.tui.mode_prompt import ModePrompt
from mana_agent.ui.palette import PALETTES


def _luminance(hex_color):
    channels = [int(hex_color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in channels]
    return sum(weight * value for weight, value in zip((0.2126, 0.7152, 0.0722), linear))


def _contrast(first, second):
    low, high = sorted((_luminance(first), _luminance(second)))
    return (high + 0.05) / (low + 0.05)


SURFACES = ("background", "surface", "panel", "input", "hover")
TEXT_PAIRS = [
    *product(("text", "muted", "accent-text", "warning", "error", "success"), SURFACES),
    *product(("on-brand",), ("brand", "brand-hover")),
    *product(("text", "muted"), ("selection", "diff-added", "diff-removed", "diff-added-text", "diff-removed-text")),
    ("terminal-alt", "input"),
]
CONTROL_PAIRS = [
    *product(("focus", "control-border", "brand-edge", "progress"), SURFACES),
]


@pytest.mark.parametrize("scheme", ["dark", "light"])
def test_midnight_navy_wcag_contrast(scheme):
    colors = PALETTES[scheme]
    for pairs, minimum in ((TEXT_PAIRS, 4.5), (CONTROL_PAIRS, 3)):
        for first, second in pairs:
            ratio = _contrast(colors[first], colors[second])
            assert ratio >= minimum, f"{scheme} {first} against {second}: {ratio:.3f} < {minimum}"


@pytest.mark.parametrize(("preference", "terminal_background", "scheme"), [
    ("dark", "0;15", "dark"),
    ("light", "15;0", "light"),
    ("system", "0;15", "light"),
    ("system", "15;0", "dark"),
    ("system", "", "dark"),
])
def test_midnight_navy_chat_contrast_uses_resolved_theme(monkeypatch, tmp_path, preference, terminal_background, scheme):
    monkeypatch.setenv("MANA_TUI_THEME", preference)
    monkeypatch.setenv("COLORFGBG", terminal_background)
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.setenv("MANA_HOME", str(tmp_path))

    async def check():
        app = ManaChatApp(history=ChatHistory(), model="gpt-test", repo_root=tmp_path)
        async with app.run_test() as pilot:
            await pilot.pause()
            assert app.theme == f"mana-midnight-navy-{preference}"
            assert app.screen.styles.background == Color.parse(PALETTES[scheme]["background"])
            assert app.query_one("#prompt-indicator").styles.color == Color.parse(PALETTES[scheme]["accent-text"])
            composer = app.query_one("#chat-input")
            assert composer.has_focus
            assert composer.get_component_styles("text-area--cursor").background == Color.parse(PALETTES[scheme]["focus"])

            await app.push_screen(ModePrompt({
                "kind": "mode.approval", "revision": 1, "preview": "```python\nreturn 1\n```",
            }))
            await pilot.pause()
            colors = PALETTES[scheme]
            assert app.screen.query_one("#mode-dialog").styles.background == Color.parse(colors["surface"])
            assert app.screen.query_one("#approve").styles.background == Color.parse(colors["brand"])
            code = app.screen.query_one("MarkdownFence Static", Static).renderable
            assert isinstance(code, Syntax)
            keyword = code.highlight("return").spans[0].style
            assert Color.parse(keyword.color.name) == Color.parse(colors["accent-text"])

    asyncio.run(check())


@pytest.mark.parametrize("scheme", ["dark", "light"])
def test_midnight_navy_settings_contrast_uses_brand_and_focus(monkeypatch, tmp_path, scheme):
    monkeypatch.setenv("MANA_TUI_THEME", scheme)
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.setenv("MANA_HOME", str(tmp_path))

    async def check():
        colors = PALETTES[scheme]
        app = ManaConfigurationApp(draft=ConfigurationDraft(original={}, values={}))
        async with app.run_test(size=(120, 42)) as pilot:
            save = app.query_one("#save", Button)
            save.focus()
            await pilot.pause()
            assert save.styles.background == Color.parse(colors["brand"])
            assert save.styles.color == Color.parse(colors["on-brand"])
            assert save.styles.border_top[1] == Color.parse(colors["focus"])

    asyncio.run(check())
