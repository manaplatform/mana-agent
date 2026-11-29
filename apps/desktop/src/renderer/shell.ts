import { Terminal } from '@xterm/xterm'
import '@xterm/xterm/css/xterm.css'
import './shell.css'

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
  fontSize: 13, scrollback: 5000, theme: { background: '#161815', foreground: '#e2e5dd' },
})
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
window.addEventListener('beforeunload', () => { resize.disconnect(); input.dispose(); receive(); terminal.dispose() })
terminal.focus()
bridge.ready()
