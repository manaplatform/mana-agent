import type { ITheme } from '@xterm/xterm'
import type { Theme } from '../contracts'
import tokens from '../../../../src/mana_agent/ui/midnight-navy.json'

export type ColorScheme = Exclude<Theme, 'system'>
export const preferencesKey = 'mana-desktop-preferences'
export const appearanceQuery = matchMedia('(prefers-color-scheme: dark)')

export const palettes = {
  dark: { ...tokens.shared, ...tokens.dark },
  light: { ...tokens.shared, ...tokens.light },
}

export function normalizeTheme(value: unknown): Theme {
  return value === 'dark' || value === 'light' ? value : 'system'
}

export function savedTheme(): Theme {
  try {
    return normalizeTheme(JSON.parse(localStorage.getItem(preferencesKey) ?? 'null')?.state?.theme)
  } catch { return 'system' }
}

export function applyTheme(preference: Theme): ColorScheme {
  const scheme = preference === 'system' ? (appearanceQuery.matches ? 'dark' : 'light') : preference
  const root = document.documentElement
  root.dataset.theme = scheme
  for (const [name, value] of Object.entries(palettes[scheme])) root.style.setProperty('--' + name, value)
  return scheme
}

export function terminalTheme(scheme: ColorScheme): ITheme {
  const palette = palettes[scheme]
  return {
    background: palette.input, foreground: palette.text,
    cursor: palette.focus, cursorAccent: palette.input,
    selectionBackground: palette.brand, selectionForeground: palette['on-brand'],
    selectionInactiveBackground: palette['brand-hover'],
    black: palette['control-border'], brightBlack: palette.muted,
    red: palette.error, brightRed: palette.error,
    green: palette.success, brightGreen: palette.success,
    yellow: palette.warning, brightYellow: palette.warning,
    blue: palette['accent-text'], brightBlue: palette.progress,
    magenta: palette['terminal-alt'], brightMagenta: palette['terminal-alt'],
    cyan: palette.progress, brightCyan: palette.focus,
    white: palette.muted, brightWhite: palette.text,
  }
}
