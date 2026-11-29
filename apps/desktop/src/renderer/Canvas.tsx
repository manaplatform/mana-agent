import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import type { CanvasComponent, CanvasSurface, SessionScope } from '../contracts'

type Node = Record<string, unknown>

function object(value: unknown): Node | undefined {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Node : undefined
}

function resolve(value: unknown, model: Node, edits: Node): unknown {
  const path = object(value)?.path
  if (typeof path !== 'string' || !path.startsWith('/')) return value
  if (Object.hasOwn(edits, path)) return edits[path]
  let current: unknown = model
  for (const part of path.slice(1).split('/')) {
    const key = part.replaceAll('~1', '/').replaceAll('~0', '~')
    if (['__proto__', 'prototype', 'constructor'].includes(key) || current == null ||
        typeof current !== 'object' || !Object.hasOwn(current, key)) return undefined
    current = (current as Node)[key]
  }
  return current
}

function label(value: unknown): string {
  if (typeof value === 'string') return value
  if (typeof value === 'number' || typeof value === 'boolean') return String(value)
  return ''
}

function list(value: unknown): unknown[] {
  return Array.isArray(value) ? value.slice(0, 250) : []
}

function Surface({ surface, scope, refresh }: { surface: CanvasSurface; scope: SessionScope; refresh: () => void }) {
  const [edits, setEdits] = useState<Node>({})
  const [tabs, setTabs] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState<string>()
  const [status, setStatus] = useState('')
  const nodes = new Map(surface.components.map((component) => [component.id, component]))

  const dispatch = async (component: CanvasComponent, family: string, draft = edits) => {
    const declaration = component.actions.find((item) => item.name === family || item.name.endsWith('.' + family))
    if (!declaration || busy) return
    setBusy(component.id)
    setStatus('')
    try {
      const context = Object.fromEntries(Object.entries(declaration.context).map(([name, value]) =>
        [name, resolve(value, surface.data_model, draft)]))
      const result = await window.mana.canvasAction({
        ...scope, surface: surface.surface_id, component: component.id, name: declaration.name,
        action: crypto.randomUUID(), context,
      })
      if (result.status === 'permission_required') setStatus('This action is awaiting approval.')
      refresh()
    } catch (error) {
      setStatus(error instanceof Error ? error.message : String(error))
    } finally { setBusy(undefined) }
  }

  const renderNode = (id: string, parents: ReadonlySet<string>): ReactNode => {
    if (parents.has(id) || parents.size > 24) return <p key={id}>This component cannot be displayed.</p>
    const component = nodes.get(id)
    if (!component) return null
    const read = (name: string) => resolve(component[name], surface.data_model, edits)
    const text = (name: string) => label(read(name))
    const children = (ids: unknown[]) => ids.map((child) => renderNode(label(child), new Set([...parents, id])))
    const binding = object(component.value)?.path
    const apply = (value: string | boolean, notify = false) => {
      const draft = typeof binding === 'string' && binding.startsWith('/') ? { ...edits, [binding]: value } : edits
      setEdits(draft)
      if (notify) void dispatch(component, 'change', draft)
    }
    const options = list(read('options')).map((option) => ({
      value: label(object(option)?.value ?? option), title: label(object(option)?.label ?? option),
    }))
    const field = (input: ReactNode) => <label key={id} className="canvas-field">{text('label')}{input}</label>
    switch (component.component) {
      case 'Text': return <p key={id}>{text('text')}</p>
      case 'Heading': return <h3 key={id}>{text('text')}</h3>
      case 'Markdown': return <p className="plan" key={id}>{text('text')}</p>
      case 'Badge': return <span className="canvas-badge" key={id}>{text('text')}</span>
      case 'Divider': return <hr key={id} />
      case 'Column':
      case 'Row': return <div className={component.component === 'Row' ? 'canvas-row' : 'canvas-column'} key={id}>{children(list(read('children')))}</div>
      case 'Card': return <section className="activity-group" key={id}>{text('title') && <h3>{text('title')}</h3>}
        {children(component.child ? [component.child] : list(read('children')))}</section>
      case 'Button': {
        const hasPress = component.actions.some((item) => item.name === 'press' || item.name.endsWith('.press'))
        return <button key={id} type={hasPress ? 'button' : 'submit'}
          disabled={!!read('disabled') || !!busy} onClick={() => hasPress && void dispatch(component, 'press')}>{text('label')}</button>
      }
      case 'Checkbox': return field(<input type="checkbox" checked={Boolean(read('value'))} onChange={(event) => apply(event.target.checked, true)} />)
      case 'TextField': return field(<input type={read('inputType') === 'password' ? 'password' : 'text'} value={text('value')}
        placeholder={text('placeholder')} onChange={(event) => apply(event.target.value)} onBlur={() => void dispatch(component, 'change')}/>)
      case 'TextArea': return field(<textarea value={text('value')} placeholder={text('placeholder')}
        onChange={(event) => apply(event.target.value)} onBlur={() => void dispatch(component, 'change')}/>)
      case 'Select':
      case 'RadioGroup': return field(<select value={text('value')} onChange={(event) => apply(event.target.value, true)}>
        {options.map((item) => <option key={item.value} value={item.value}>{item.title || item.value}</option>)}
      </select>)
      case 'Progress': return <progress key={id} max={Number(read('max')) || 100} value={Number(read('value')) || 0} aria-label={text('label') || 'Progress'}/>
      case 'Form': return <form key={id} className="canvas-column" onSubmit={(event) => {
        event.preventDefault()
        void dispatch(component, 'submit')
      }}>{children(list(read('children')))}</form>
      case 'Tabs': {
        const entries = list(read('tabs')).map(object).filter((item): item is Node => !!item)
        const active = tabs[id] ?? label(entries[0]?.child)
        return <div key={id}><div className="canvas-row">{entries.map((entry) =>
          <button key={label(entry.child)} type="button" aria-pressed={active === entry.child} onClick={() => {
            setTabs({ ...tabs, [id]: label(entry.child) })
            void dispatch(component, 'change')
          }}>{label(entry.label)}</button>)}</div>{children([active])}</div>
      }
      case 'List': return <ul key={id}>{list(read('items')).map((value, index) =>
        <li key={index}>{label(object(value)?.label ?? object(value)?.text ?? value)}</li>)}</ul>
      case 'Table': {
        const columns = list(read('columns'))
        const rows = list(read('rows'))
        return <div className="canvas-table" key={id}><table><caption>{text('caption')}</caption>
          <thead><tr>{columns.map((column, index) => <th key={index}>{label(object(column)?.label ?? column)}</th>)}</tr></thead>
          <tbody>{rows.map((row, index) => <tr key={index}>{columns.map((column, offset) =>
            <td key={offset}>{label(object(row)?.[label(object(column)?.key ?? column)] ?? row)}</td>)}</tr>)}</tbody>
        </table></div>
      }
      case 'Image': {
        const uri = text('url')
        return /^data:image\/(?:png|jpeg|webp|gif);base64,/.test(uri)
          ? <img key={id} src={uri} alt={text('description')} className="canvas-image"/>
          : <p key={id}>{text('description')}</p>
      }
      case 'Artifact': return <button key={id} type="button" disabled={!component.actions.length || !!busy}
        onClick={() => void dispatch(component, component.actions.some((item) => item.name.endsWith('download')) ? 'download' : 'open')}>{text('label')}</button>
      case 'ErrorState': return <p key={id} role="alert">{text('message')}</p>
      case 'EmptyState': return <p key={id} className="empty">{text('message')}</p>
      default: return <p key={id}>Unsupported component {component.component}</p>
    }
  }

  return <div className="canvas-column">{renderNode('root', new Set())}{status && <p role="status">{status}</p>}</div>
}

export default function LiveCanvas({ scope }: { scope: SessionScope }) {
  const [surfaces, setSurfaces] = useState<CanvasSurface[]>([])
  const [id, setId] = useState('')
  const [error, setError] = useState('')
  const [tick, setTick] = useState(0)
  useEffect(() => {
    let stop = false
    let timer: ReturnType<typeof setTimeout>
    const refresh = async () => {
      try {
        const items = await window.mana.canvasSurfaces(scope)
        if (!stop) { setSurfaces(items); setError('') }
      } catch (error) {
        if (!stop) setError(String(error))
      } finally { if (!stop) timer = setTimeout(() => void refresh(), 1000) }
    }
    void refresh()
    return () => { stop = true; clearTimeout(timer) }
  }, [scope.project, scope.session, tick])
  const current = surfaces.find((row) => row.surface_id === id) ?? surfaces[0]
  return <section className="page">
    <div className="page-title"><h2>Live Canvas</h2>{current && <select aria-label="Canvas surface" value={current.surface_id}
      onChange={(event) => setId(event.target.value)}>
      {surfaces.map((row) => <option key={row.surface_id} value={row.surface_id}>{row.surface_id}</option>)}
    </select>}</div>
    {error && <p role="alert">{error}</p>}
    {!current && !error && <p className="empty">No active surfaces in this session.</p>}
    {current && <><Surface key={current.surface_id} surface={current} scope={scope} refresh={() => setTick(tick + 1)}/>
      <button type="button" onClick={() => void window.mana.canvasClose({
        ...scope, surface: current.surface_id, request: crypto.randomUUID(),
      }).then(() => setTick(tick + 1)).catch((error) => setError(String(error)))}>Close surface</button></>}
  </section>
}
