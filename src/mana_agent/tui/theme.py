"""Textual adapter for the shared Mana Midnight Navy palette."""

from __future__ import annotations

import os
from functools import cache
from threading import Lock
from typing import Any, TypeVar

from markdown_it import MarkdownIt
from pygments.style import Style as PygmentsStyle
from pygments.token import Comment, Generic, Keyword, Name, Number, String, Token
from rich.syntax import PygmentsSyntaxTheme
from textual.app import App
from textual.theme import Theme
from textual.widgets import Markdown

from mana_agent.startup_timing import mark_startup
from mana_agent.ui.palette import ColorScheme, PALETTES, THEME_MODES, terminal_color_scheme, terminal_theme_preference

_Return = TypeVar("_Return")
_PREFIX = "mana-midnight-navy-"
_MARKDOWN_URL_CACHE_LOCK = Lock()


def _mana_theme(mode: str) -> Theme:
    scheme = terminal_color_scheme(mode)
    colors = PALETTES[scheme]
    return Theme(
        name=_PREFIX + mode,
        dark=scheme == "dark",
        primary=colors["brand"],
        secondary=colors["accent-text"],
        accent=colors["accent-text"],
        warning=colors["warning"],
        error=colors["error"],
        success=colors["success"],
        foreground=colors["text"],
        background=colors["background"],
        surface=colors["surface"],
        panel=colors["panel"],
        boost=colors["hover"],
        variables={
            "text": colors["text"],
            "text-muted": colors["muted"],
            "foreground-muted": colors["muted"],
            "text-accent": colors["accent-text"],
            "text-success": colors["success"],
            "text-warning": colors["warning"],
            "text-error": colors["error"],
            "border": colors["focus"],
            "border-blurred": colors["control-border"],
            "block-cursor-background": colors["brand"],
            "block-cursor-foreground": colors["on-brand"],
            "block-cursor-blurred-background": colors["brand"],
            "block-cursor-blurred-foreground": colors["on-brand"],
            "block-hover-background": colors["hover"],
            "input-selection-background": colors["selection"],
            "input-selection-foreground": colors["text"],
            "input-cursor-background": colors["focus"],
            "input-cursor-foreground": colors["input"],
            "scrollbar": colors["control-border"],
            "scrollbar-hover": colors["focus"],
            "scrollbar-active": colors["focus"],
            "link-color": colors["accent-text"],
            "link-color-hover": colors["on-brand"],
            "markdown-h1-color": colors["accent-text"],
            "markdown-h2-color": colors["accent-text"],
            "markdown-h3-color": colors["accent-text"],
        },
    )


@cache
def _syntax_theme(scheme: ColorScheme) -> PygmentsSyntaxTheme:
    colors = PALETTES[scheme]

    class MidnightNavySyntax(PygmentsStyle):
        background_color = colors["input"]
        styles = {
            Token: colors["text"],
            Comment: colors["muted"],
            Keyword: f"bold {colors['accent-text']}",
            Name.Function: colors["accent-text"],
            Number: colors["accent-text"],
            String: colors["accent-text"],
            Generic.Inserted: colors["success"],
            Generic.Deleted: colors["error"],
            Generic.Error: colors["error"],
        }

    return PygmentsSyntaxTheme(MidnightNavySyntax)


@cache
def _initialize_markdown_url_caches() -> None:
    # mdurl exposes its lookup tables before filling them. Warm both before Textual parses on workers.
    parser = MarkdownIt()
    url = "https://example.invalid/%61"
    parser.normalizeLink(url)
    parser.normalizeLinkText(url)


class ManaMarkdown(Markdown):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        with _MARKDOWN_URL_CACHE_LOCK:
            _initialize_markdown_url_caches()
        super().__init__(*args, **kwargs)
        # Textual forwards these settings to Rich Syntax, which accepts theme objects.
        self.set_reactive(Markdown.code_dark_theme, _syntax_theme("dark"))  # type: ignore[arg-type]
        self.set_reactive(Markdown.code_light_theme, _syntax_theme("light"))  # type: ignore[arg-type]


class ManaThemeApp(App[_Return]):
    """Share appearance between chat and the full-screen settings editor."""

    CSS_PATH = "theme.tcss"
    _first_frame_stage: str | None = None

    def _display(self, screen, renderable) -> None:
        super()._display(screen, renderable)
        if renderable is not None and self._first_frame_stage is not None:
            mark_startup(self._first_frame_stage)
            self._first_frame_stage = None

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        for mode in THEME_MODES:
            self.register_theme(_mana_theme(mode))
        if not os.environ.get("COLORTERM") and os.environ.get("TERM") in {"linux", "vt100", "ansi", "xterm", "dumb"}:
            self.theme = "textual-ansi"
        else:
            self.theme = _PREFIX + terminal_theme_preference()

    def get_theme_variable_defaults(self) -> dict[str, str]:
        if self.current_theme.name == "textual-ansi":
            return {
                "mana-input": "ansi_default",
                "mana-muted": "ansi_default",
                "mana-hover": "ansi_default",
                "mana-brand": "ansi_blue",
                "mana-brand-hover": "ansi_blue",
                "mana-on-brand": "ansi_bright_white",
                "mana-brand-edge": "ansi_bright_blue",
                "mana-progress": "ansi_bright_blue",
                "mana-selection": "ansi_default",
                "mana-control-border": "ansi_bright_blue",
            }
        colors = PALETTES["dark" if self.current_theme.dark else "light"]
        return {f"mana-{name}": value for name, value in colors.items()}
