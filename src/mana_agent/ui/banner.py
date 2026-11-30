from __future__ import annotations

from pathlib import Path

from rich.align import Align
from rich.console import Console, Group
from rich.panel import Panel
from rich.text import Text

from mana_agent.ui.palette import terminal_palette


_BANNER = """███╗   ███╗ █████╗ ███╗   ██╗ █████╗
████╗ ████║██╔══██╗████╗  ██║██╔══██╗
██╔████╔██║███████║██╔██╗ ██║███████║
██║╚██╔╝██║██╔══██║██║╚██╗██║██╔══██║
██║ ╚═╝ ██║██║  ██║██║ ╚████║██║  ██║
╚═╝     ╚═╝╚═╝  ╚═╝╚═╝  ╚═══╝╚═╝  ╚═╝"""


def render_banner(console: Console | None = None) -> None:
    """Render the full Mana Agent banner."""
    target = console or Console()
    colors = terminal_palette()
    art = Text(_BANNER, style=f"bold {colors['accent-text']}")
    subtitle = Text("Mana Agent · Codebase AI Assistant", style=colors["muted"])
    target.print(Align.center(Group(art, subtitle)))


def render_small_banner(console: Console | None = None) -> None:
    """Render a compact banner for narrow mode screens."""
    target = console or Console()
    accent = terminal_palette()["accent-text"]
    target.print(
        Panel(
            Align.center(Text("Mana Agent\nAI Codebase Assistant", style=f"bold {accent}")),
            border_style=accent,
            padding=(1, 4),
        )
    )


def render_mode_header(mode: str, description: str = "", console: Console | None = None) -> None:
    """Render a compact Rich panel for a CLI mode."""
    target = console or Console()
    accent = terminal_palette()["accent-text"]
    target.print(Panel(Text(description or mode), title=Text(f"{mode} Mode", style=f"bold {accent}"), border_style=accent))


def render_repository(root: str | Path, console: Console | None = None) -> None:
    """Show the active repository path in a compact form."""
    target = console or Console()
    path = Path(root).expanduser().resolve()
    try:
        shown = "~/" + str(path.relative_to(Path.home()))
    except ValueError:
        shown = str(path)
    target.print(Text("Repository:", style=f"bold {terminal_palette()['accent-text']}"))
    target.print(Text(shown))

