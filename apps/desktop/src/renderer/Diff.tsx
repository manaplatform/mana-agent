import { useEffect, useRef } from 'react'
import { editor } from 'monaco-editor/editor/editor.api.js'
import EditorWorker from 'monaco-editor/editor/editor.worker.js?worker'
import '../../node_modules/monaco-editor/min/vs/editor/editor.main.css'

Object.assign(globalThis, { MonacoEnvironment: { getWorker: () => new EditorWorker() } })

export default function Diff({ patch, sideBySide, dark }: { patch: string; sideBySide: boolean; dark: boolean }) {
  const host = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!host.current) return
    const diff = editor.createDiffEditor(host.current, {
      automaticLayout: true, readOnly: true, originalEditable: false,
      minimap: { enabled: false }, renderSideBySide: sideBySide, ignoreTrimWhitespace: false,
      theme: dark ? 'vs-dark' : 'vs', renderOverviewRuler: false,
    })
    const oldLines: string[] = []
    const newLines: string[] = []
    let chunk = false
    for (const line of patch.split('\n')) {
      if (line.startsWith('@@ ')) {
        chunk = true
        oldLines.push(line)
        newLines.push(line)
      } else if (chunk) {
        if (line.startsWith('-')) oldLines.push(line.slice(1))
        if (line.startsWith('+')) newLines.push(line.slice(1))
        if (line.startsWith(' ')) {
          oldLines.push(line.slice(1))
          newLines.push(line.slice(1))
        }
      }
    }
    const original = editor.createModel(oldLines.join('\n') || (newLines.length ? '' : patch), 'plaintext')
    const modified = editor.createModel(newLines.join('\n') || (oldLines.length ? '' : patch), 'plaintext')
    diff.setModel({ original, modified })
    return () => { diff.dispose(); original.dispose(); modified.dispose() }
  }, [patch, sideBySide, dark])
  return <div className="diff-editor" ref={host} aria-label="Changes diff" />
}
