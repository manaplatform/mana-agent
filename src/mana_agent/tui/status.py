from __future__ import annotations

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from mana_agent.ui.palette import terminal_palette


def success(message: str, *, console: Console | None = None) -> None:
    (console or Console()).print(Panel(message, title="Success", border_style=terminal_palette()["success"]))


def error(message: str, *, console: Console | None = None) -> None:
    (console or Console()).print(Panel(message, title="Error", border_style=terminal_palette()["error"]))


def info(message: str, *, console: Console | None = None) -> None:
    (console or Console()).print(Panel(message, title="Mana Agent", border_style=terminal_palette()["accent-text"]))


def config_table(values: dict[str, object], *, console: Console | None = None) -> None:
    accent = terminal_palette()["accent-text"]
    table = Table(title="Current Mana Config", show_header=True, header_style=f"bold {accent}")
    table.add_column("Name", style=accent, no_wrap=True)
    table.add_column("Value")
    for key, value in values.items():
        table.add_row(key, str(value))
    (console or Console()).print(table)
