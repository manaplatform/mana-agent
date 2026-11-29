"""Mana colors for the first-run terminal dialogs."""

from prompt_toolkit.styles import Style

from mana_agent.ui.palette import terminal_palette


def dialog_style() -> Style:
    colors = terminal_palette()
    selected = f"fg:{colors['on-brand']} bg:{colors['brand']} bold"
    return Style.from_dict({
        "dialog": f"fg:{colors['text']} bg:{colors['background']}",
        "dialog.body": f"fg:{colors['text']} bg:{colors['surface']}",
        "dialog.body text-area": f"fg:{colors['text']} bg:{colors['input']}",
        "dialog frame.label": f"fg:{colors['accent-text']} bold",
        "dialog frame.border": f"fg:{colors['control-border']}",
        "dialog shadow": f"bg:{colors['background']}",
        "dialog.body shadow": f"bg:{colors['surface']}",
        "button.focused": f"{selected} underline",
        "button.focused button.arrow": f"fg:{colors['on-brand']}",
        "radio-selected": selected,
        "radio-checked": "bold",
    })
