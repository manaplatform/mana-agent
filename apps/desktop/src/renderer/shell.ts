import { Terminal } from '@xterm/xterm'
import '@xterm/xterm/css/xterm.css'
import './shell.css'
import { appearanceQuery, applyTheme, preferencesKey, savedTheme, terminalTheme } from './theme'

interface ProjectTerminal {
  ready(): void
  input(text: string): void
  resize(columns: number, rows: number): void
  close(): void
  onData(listener: (text: string) => void): () => void
}

const bridge = (window as typeof window & { projectTerminal: ProjectTerminal }).projectTerminal
const element = document.getElementById('terminal')!
const terminal = new Terminal({
  fontSize: 13, scrollback: 5000, minimumContrastRatio: 4.5,
  theme: terminalTheme(applyTheme(savedTheme())),
})
const refreshTheme = () => { terminal.options.theme = terminalTheme(applyTheme(savedTheme())) }
const storageChanged = (event: StorageEvent) => {
  if (event.key === preferencesKey || event.key === null) refreshTheme()
}
appearanceQuery.addEventListener('change', refreshTheme)
window.addEventListener('storage', storageChanged)
terminal.open(element)
const receive = bridge.onData((text) => terminal.write(text))
const input = terminal.onData((text) => bridge.input(text))
const resize = new ResizeObserver(() => {
  const cell = element.querySelector('.xterm-char-measure-element')?.getBoundingClientRect()
  if (!cell?.width || !cell.height) return
  const columns = Math.max(2, Math.floor((element.clientWidth - 16) / cell.width))
  const rows = Math.max(2, Math.floor(element.clientHeight / cell.height))
  terminal.resize(columns, rows)
  bridge.resize(columns, rows)
})
resize.observe(element)
document.getElementById('close-terminal')?.addEventListener('click', () => bridge.close())
window.addEventListener('beforeunload', () => {
  appearanceQuery.removeEventListener('change', refreshTheme)
  window.removeEventListener('storage', storageChanged)
  resize.disconnect(); input.dispose(); receive(); terminal.dispose()
})
terminal.focus()
bridge.ready()
