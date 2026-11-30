import { useEffect, useRef } from 'react'
import { Terminal as XTerm } from '@xterm/xterm'
import '@xterm/xterm/css/xterm.css'
import { terminalTheme, type ColorScheme } from './theme'

export default function Terminal({ text, scheme }: { text: string; scheme: ColorScheme }) {
  const target = useRef<HTMLDivElement>(null)
  const terminal = useRef<XTerm | null>(null)
  useEffect(() => {
    if (!target.current) return
    const view = new XTerm({ disableStdin: true, convertEol: true, scrollback: 2000,
      fontSize: 13, minimumContrastRatio: 4.5 })
    view.open(target.current)
    terminal.current = view
    return () => { terminal.current = null; view.dispose() }
  }, [])
  useEffect(() => {
    if (terminal.current) terminal.current.options.theme = terminalTheme(scheme)
  }, [scheme])
  useEffect(() => {
    terminal.current?.reset()
    // Render captured text without interpreting escape sequences or hyperlinks.
    terminal.current?.write(text.replace(/[\x00-\x08\x0b-\x1f\x7f-\x9f]/g, ''))
  }, [text])
  return <div className="terminal-output" ref={target} aria-label="Command output" />
}
