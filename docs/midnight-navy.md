# Mana Midnight Navy

The dark theme uses a visual balance of approximately 70% dark neutral
backgrounds, 20% surfaces and borders, 7% navy accents, and 3% semantic color.
The light theme uses the same emphasis with light neutrals. `#1E3A5F` fills
primary actions and selected controls in both themes. Separate blues carry
accent text, progress, and keyboard focus. Green identifies successful
operations, passed verification, and Git additions. Status labels and diff
signs convey the same meaning in text.

The Electron workspace, xterm, Monaco diff, Textual theme, and first-run
terminal prompts consume the shared palette. The flat packaged application
icon uses the palette’s fixed brand and on-brand colors.
[Semantic design tokens](../src/mana_agent/ui/midnight-navy.json)

## Select a theme

- In Desktop, select **System**, **Light**, or **Dark** under
  **Settings → Appearance**. The workspace and both terminals follow the saved
  preference. System follows the operating system.
- In the TUI, run `MANA_TUI_THEME=light mana-agent` or
  `MANA_TUI_THEME=dark mana-agent`. System is the default and uses the
  terminal background reported in `COLORFGBG`, with Dark as the fallback.
  In a running Textual session, use **Ctrl+P → Change theme** to switch between
  the three `mana-midnight-navy` options. Limited ANSI terminals and
  `NO_COLOR` retain their terminal color behavior.

Source installs require Textual 0.86 or later in the 0.x series for theme
registration. The standalone TUI already ships a compatible version.
[Textual 0.86 release notes](https://github.com/Textualize/textual/releases/tag/v0.86.0)

## Preserve contrast

The previous Desktop workspace and shell stored separate color values. The
settings screen and several terminal dialogs also hardcoded dark colors, which
could survive a theme switch. Keep color values in the shared tokens and
configure the widgets that otherwise supply their own defaults.

**Do not reintroduce** fixed green for controls, fixed dark colors in modal or
terminal chrome, or a focus color tied to the navy button fill. The same
semantic roles must remain legible on both themes.

The palette checks apply a minimum of 4.5:1 to normal text and 3:1 to meaningful
control boundaries, progress fills, and focus indicators. The regression checks
also exercise the Textual composer and settings, and the Electron workspace and
live shell. Native OS dialog controls and a terminal emulator's custom ANSI
palette depend on their platform. [WCAG 2.2 text contrast](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html)
[WCAG 2.2 non-text contrast](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html)

```sh
python -m pytest -q tests/test_midnight_navy_contrast.py
npm --prefix apps/desktop run build
MANA_DESKTOP_PYTHON="$PWD/venv/bin/python" npm --prefix apps/desktop run test:e2e -- tests/theme.spec.ts
```
