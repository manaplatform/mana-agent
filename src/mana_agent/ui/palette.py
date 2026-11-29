"""The shared Mana Midnight Navy colors and terminal appearance preference."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from importlib.resources import files
from typing import Literal

ColorScheme = Literal["dark", "light"]
THEME_MODES = ("system", "dark", "light")
_TOKENS = json.loads(files("mana_agent.ui").joinpath("midnight-navy.json").read_text(encoding="utf-8"))
PALETTES: Mapping[ColorScheme, Mapping[str, str]] = {
    "dark": {**_TOKENS["shared"], **_TOKENS["dark"]},
    "light": {**_TOKENS["shared"], **_TOKENS["light"]},
}


def terminal_color_scheme(mode: str) -> ColorScheme:
    if mode == "light" or mode == "dark":
        return mode
    # Terminals that export COLORFGBG put the background palette index last.
    try:
        background = int(os.environ.get("COLORFGBG", "").rsplit(";", 1)[-1])
    except ValueError:
        return "dark"
    return "light" if background in {7, 15} else "dark"


def terminal_theme_preference() -> str:
    mode = os.environ.get("MANA_TUI_THEME", "system").lower()
    return mode if mode in THEME_MODES else "system"


def terminal_palette() -> Mapping[str, str]:
    return PALETTES[terminal_color_scheme(terminal_theme_preference())]
