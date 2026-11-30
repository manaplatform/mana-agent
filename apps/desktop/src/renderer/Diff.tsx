import { useEffect, useRef } from 'react'
import { editor } from 'monaco-editor/editor/editor.api.js'
import EditorWorker from 'monaco-editor/editor/editor.worker.js?worker'
import '../../node_modules/monaco-editor/min/vs/editor/editor.main.css'
import { palettes, type ColorScheme } from './theme'

Object.assign(globalThis, { MonacoEnvironment: { getWorker: () => new EditorWorker() } })

export default function Diff({ patch, sideBySide, scheme }: { patch: string; sideBySide: boolean; scheme: ColorScheme }) {
  const host = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!host.current) return
    const palette = palettes[scheme]
    const theme = 'mana-midnight-navy-' + scheme
    editor.defineTheme(theme, {
      base: scheme === 'dark' ? 'vs-dark' : 'vs',
      inherit: true, rules: [],
      colors: {
        'editor.background': palette.input,
        'editor.foreground': palette.text,
        'editorGutter.background': palette.input,
        'editorLineNumber.foreground': palette.muted,
        'editorLineNumber.activeForeground': palette['accent-text'],
        'editorCursor.foreground': palette.focus,
        'editor.selectionBackground': palette.selection,
        'editor.inactiveSelectionBackground': palette.selection,
        'editor.lineHighlightBorder': palette['control-border'],
        'focusBorder': palette.focus,
        'scrollbarSlider.background': palette['control-border'],
        'scrollbarSlider.hoverBackground': palette.focus,
        'scrollbarSlider.activeBackground': palette.focus,
        'diffEditor.border': palette.border,
        'diffEditor.diagonalFill': palette.border,
        'diffEditor.insertedLineBackground': palette['diff-added'],
        'diffEditor.removedLineBackground': palette['diff-removed'],
        'diffEditor.insertedTextBackground': palette['diff-added-text'],
        'diffEditor.removedTextBackground': palette['diff-removed-text'],
        'diffEditorGutter.insertedLineBackground': palette['diff-added'],
        'diffEditorGutter.removedLineBackground': palette['diff-removed'],
      },
    })
    const diff = editor.createDiffEditor(host.current, {
      automaticLayout: true, readOnly: true, originalEditable: false,
      minimap: { enabled: false }, renderSideBySide: sideBySide, ignoreTrimWhitespace: false,
      theme, renderOverviewRuler: false,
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
  }, [patch, sideBySide, scheme])
  return <div className="diff-editor" ref={host} aria-label="Changes diff" />
}
