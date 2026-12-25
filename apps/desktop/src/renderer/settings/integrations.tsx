import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Download, Ellipsis, Plug, Plus, RefreshCw, Upload } from 'lucide-react'
import type {
  CredentialRow, CredentialTarget, GitHubSource, IntegrationConnection, IntegrationMethods,
  McpDefinition, McpImportSource, McpServer, McpTransport, RegisteredTool,
} from '../../contracts'
import { Button } from '../components/ui/button'
import { errorMessage, Feedback, LoadError, Loading, NumberField, Row, Section, validRange } from './controls'
import type { FeedbackValue } from './controls'
import type { SectionId } from './navigation'

const request = <K extends keyof IntegrationMethods>(method: K, params: IntegrationMethods[K][0]) =>
  window.mana.integration(method, params)

function useRead<K extends 'mcpRead' | 'credentialsRead' | 'githubRead'>(method: K) {
  const [data, setData] = useState<IntegrationMethods[K][1]>()
  const [error, setError] = useState('')
  const reload = useCallback(async () => {
    try { setData(await request(method, undefined)); setError('') }
    catch (failure) { setError(errorMessage(failure)) }
  }, [method])
  useEffect(() => { void reload() }, [reload])
  return { data, reload, error }
}

function useDirty(active: boolean, onDirty: (dirty: boolean) => void) {
  useEffect(() => {
    onDirty(active)
    return () => onDirty(false)
  }, [active, onDirty])
}

function useConnection(initial?: IntegrationConnection) {
  const [job, setJob] = useState<string>()
  const [receipt, setReceipt] = useState<IntegrationConnection>()
  async function check(start: () => Promise<{ job: string }>) {
    setReceipt({ status: 'connecting' })
    try { setJob((await start()).job) }
    catch (error) { setReceipt({ status: 'failed', message: errorMessage(error) }) }
  }
  useEffect(() => {
    const id = job ?? initial?.job
    if (!id) return
    let disposed = false
    let timer: ReturnType<typeof setTimeout>
    async function poll() {
      try {
        const result = await request('integrationJob', { job: id! })
        if (disposed) return
        setReceipt(result)
        if (result.status !== 'connecting') { setJob(undefined); return }
        timer = setTimeout(poll, 350)
      } catch (error) {
        if (!disposed) setReceipt({ status: 'failed', message: errorMessage(error) })
      }
    }
    void poll()
    return () => { disposed = true; clearTimeout(timer) }
  }, [job, initial?.job])

  const cancel = async () => {
    const id = job ?? initial?.job
    try {
      if (id) await request('integrationCancel', { job: id })
    } catch (error) { setReceipt({ status: 'failed', message: errorMessage(error) }) }
  }
  return { connection: receipt ?? initial, check, cancel, canCancel: Boolean(job ?? initial?.job) }
}

const connectionLabels: Record<IntegrationConnection['status'], string> = {
  connected: 'Connected', connecting: 'Connecting', disconnected: 'Disconnected', disabled: 'Disabled',
  authentication_required: 'Authentication required', failed: 'Connection failed', timeout: 'Connection timed out',
  rate_limited: 'Rate limited', cancelled: 'Check canceled',
}
const transports: Record<McpTransport, string> = { stdio: 'Stdio', streamable_http: 'Streamable HTTP', sse: 'SSE' }

function Connection({ receipt }: { receipt?: IntegrationConnection }) {
  const status = receipt?.status ?? 'disconnected'
  return <div className="integration-state" role="status">
    <span className="integration-dot" data-state={status} aria-hidden="true" />
    {receipt?.message === 'Credential verified.' ? receipt.message : connectionLabels[status]}
  </div>
}

function when(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleString()
}

function McpCard({ server, edit, changed, report }: {
  server: McpServer; edit: () => void; changed: () => Promise<void>; report: (message: FeedbackValue) => void
}) {
  const [busy, setBusy] = useState(false)
  const { connection, check, cancel, canCancel } = useConnection(server.connection)
  async function update(action: 'enable' | 'disable' | 'remove') {
    setBusy(true)
    try {
      const reply = await request('mcpState', { server: server.id, version: server.version, action })
      if (reply.saved) await changed()
    } catch (error) { report({ tone: 'error', text: errorMessage(error) }) }
    finally { setBusy(false) }
  }
  const probe = () => check(() => request('mcpProbe', { server: server.id, version: server.version }))
  return <article className="integration-card">
    <div className="integration-card-top">
      <div className="integration-icon"><Plug size={19} aria-hidden="true" /></div>
      <div className="integration-card-title">
        <h3>{server.id}</h3>
        <p>{transports[server.transport]}{connection?.total !== undefined && ` · ${connection.total} tools`}</p>
      </div>
      <label className="integration-switch">
        <input type="checkbox" role="switch" aria-label={`Enable ${server.id}`} checked={server.enabled}
          onChange={() => { void update(server.enabled ? 'disable' : 'enable') }} disabled={busy} />
      </label>
      <details className="integration-menu">
        <summary aria-label={`Actions for ${server.id}`}><Ellipsis size={19} aria-hidden="true" /></summary>
        <div>
          <Button variant="ghost" className="integration-small-button" onClick={edit}>Edit</Button>
          <Button variant="ghost" className="integration-small-button" onClick={() => { void update('remove') }} disabled={busy}>Remove</Button>
        </div>
      </details>
    </div>
    <div className="integration-card-row">
      <Connection receipt={connection} />
      {connection?.status === 'connecting' ? canCancel &&
        <Button variant="ghost" className="integration-small-button" onClick={() => { void cancel() }}>Cancel check</Button>
        : server.enabled && <Button variant="outline" className="integration-small-button" onClick={() => { void probe() }}>
          <RefreshCw size={14} aria-hidden="true" />{connection?.status === 'connected' ? 'Reconnect' : 'Test connection'}
        </Button>}
    </div>
    {connection?.verified_at && <p className="integration-note">Last verified {when(connection.verified_at)}</p>}
    {connection?.message && <p className="integration-note">{connection.message}</p>}
    {server.hidden.arguments && <p className="integration-note">Review the legacy arguments in the editor before enabling this server.</p>}
    {connection?.status === 'connected' && <details className="integration-tools">
      <summary>Tools</summary>
      {connection.tools?.length ? <ul>{connection.tools.map(tool => <li key={tool.name}>
        <strong>{tool.name}</strong>{tool.description && <p>{tool.description}</p>}
        {tool.effect && <p>{tool.effect.replaceAll('_', ' ')}</p>}
      </li>)}</ul> : <p>This server reported no tools.</p>}
      {(connection.total ?? 0) > (connection.tools?.length ?? 0) && <p>Showing the first 200 tools.</p>}
      <Button variant="ghost" className="integration-small-button" onClick={() => { void probe() }}>Refresh tools</Button>
    </details>}
  </article>
}

type SecretRow = { name: string; value: string }
function SecretFields({ title, rows, change }: { title: string; rows: SecretRow[]; change: (rows: SecretRow[]) => void }) {
  function set(index: number, patch: Partial<SecretRow>) {
    change(rows.map((row, key) => key === index ? { ...row, ...patch } : row))
  }
  return <fieldset className="integration-secret-fields">
    <legend>{title}</legend>
    {rows.map((row, index) => <div className="integration-secret-row" key={index}>
      <input aria-label={`${title} name ${index + 1}`} placeholder="Name" value={row.name} required maxLength={128}
        onChange={event => set(index, { name: event.target.value })} />
      <input aria-label={`${title} value ${index + 1}`} placeholder="Value" type="password" value={row.value}
        required autoComplete="off" maxLength={4096} onChange={event => set(index, { value: event.target.value })} />
      <Button variant="ghost" className="integration-small-button" type="button"
        onClick={() => change(rows.filter((_, key) => key !== index))}>Remove field</Button>
    </div>)}
    <Button variant="outline" type="button" className="integration-small-button" disabled={rows.length >= 32}
      onClick={() => change([...rows, { name: '', value: '' }])}>Add value</Button>
  </fieldset>
}

const draftFor = (server?: McpServer): McpDefinition => {
  const base = { id: server?.id ?? '', transport: server?.transport ?? 'stdio',
    timeout_seconds: server?.timeout_seconds ?? 30 }
  return base.transport === 'stdio'
    ? { ...base, command: server?.command ?? '', args: server?.args ?? [], env_refs: server?.env_refs ?? {} }
    : { ...base, url: server?.url ?? '', token_env: server?.token_env ?? '', header_refs: server?.header_refs ?? {} }
}

function parseMap(value: string): Record<string, string> {
  const parsed: unknown = JSON.parse(value)
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed) ||
      Object.values(parsed).some(entry => typeof entry !== 'string')) {
    throw new Error('Enter an object with a string reference for each name.')
  }
  return parsed as Record<string, string>
}

function McpEditor({ server, close, saved }: {
  server?: McpServer; close: () => void; saved: () => Promise<void>
}) {
  const [draft, setDraft] = useState(() => draftFor(server))
  const [references, setReferences] = useState(() => JSON.stringify(draft.env_refs ?? draft.header_refs, null, 2))
  const [secrets, setSecrets] = useState<SecretRow[]>([])
  const [json, setJson] = useState<string>()
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState<FeedbackValue>()
  const local = draft.transport === 'stdio'
  const formDefinition = () => ({ ...draft, [local ? 'env_refs' : 'header_refs']: parseMap(references) })

  function toggleEditor() {
    try {
      if (json === undefined) setJson(JSON.stringify(formDefinition(), null, 2))
      else {
        const value = JSON.parse(json) as McpDefinition
        if (!value || typeof value.id !== 'string' || !Object.hasOwn(transports, value.transport)) {
          throw new Error('Select a valid server ID and transport in the JSON.')
        }
        const { env, headers, ...publicFields } = value
        if (env || headers) throw new Error('Enter new secret values in the form.')
        setDraft(publicFields)
        setReferences(JSON.stringify(publicFields.env_refs ?? publicFields.header_refs ?? {}, null, 2))
        setJson(undefined)
      }
      setFeedback(undefined)
    } catch (error) { setFeedback({ tone: 'error', text: errorMessage(error) }) }
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    try {
      const data: McpDefinition = json === undefined ? formDefinition() : JSON.parse(json)
      if (server && server.id !== data.id) throw new Error('An existing server ID cannot be changed.')
      if (data.env || data.headers) throw new Error('Use the secure value fields to enter credentials.')
      if (new Set(secrets.map(row => row.name)).size !== secrets.length) throw new Error('Each value must have a unique name.')
      const definition = { ...data }
      if (secrets.length) definition[data.transport === 'stdio' ? 'env' : 'headers'] =
        Object.fromEntries(secrets.map(row => [row.name, row.value]))
      const result = await request('mcpSave', { version: server?.version ?? '', definition })
      if (result.saved) await saved()
    } catch (error) { setFeedback({ tone: 'error', text: errorMessage(error) }) }
    finally { setBusy(false) }
  }

  return <Section title={server ? `Edit ${server.id}` : 'Add MCP server'}>
    <form className="integration-editor" onSubmit={event => { void submit(event) }}>
      <div className="integration-toolbar">
        <Button type="button" variant="outline" className="integration-small-button" onClick={toggleEditor}>
          {json === undefined ? 'Edit JSON' : 'Use form'}
        </Button>
      </div>
      {server?.hidden.arguments && <p className="integration-note">Re-enter the launch arguments. Legacy arguments are hidden.</p>}
      {json !== undefined
        ? <label className="integration-field">MCP definition JSON
          <textarea className="integration-code" value={json} onChange={event => setJson(event.target.value)} rows={10} required />
        </label>
        : <>
          <Row label="Server name" htmlFor="mcp-id">
            <input autoFocus id="mcp-id" required maxLength={100} pattern={String.raw`[A-Za-z0-9_\-]+`} disabled={!!server}
              value={draft.id} onChange={event => setDraft({ ...draft, id: event.target.value })} />
          </Row>
          <Row label="Transport" htmlFor="mcp-transport">
            <select id="mcp-transport" value={draft.transport} onChange={event => {
              setDraft(draftFor({ id: draft.id, transport: event.target.value } as McpServer))
              setReferences('{}'); setSecrets([])
            }}>
              {Object.entries(transports).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </Row>
          {local ? <>
            <Row label="Executable" htmlFor="mcp-command">
              <input id="mcp-command" value={draft.command ?? ''} maxLength={1024} required
                onChange={event => setDraft({ ...draft, command: event.target.value })} />
            </Row>
            <Row label="Arguments" htmlFor="mcp-args" description="One argument per line. Use secret environment references for credentials.">
              <textarea id="mcp-args" value={(draft.args ?? []).join('\n')} rows={3}
                onChange={event => setDraft({ ...draft, args: event.target.value === '' ? [] : event.target.value.split('\n') })} />
            </Row>
          </> : <>
            <Row label="Endpoint URL" htmlFor="mcp-url">
              <input type="url" id="mcp-url" value={draft.url ?? ''} required maxLength={2048}
                onChange={event => setDraft({ ...draft, url: event.target.value })} />
            </Row>
            <Row label="Bearer token environment variable" htmlFor="mcp-token-env" description="For a stored bearer token, use the server’s credential in API Tokens.">
              <input id="mcp-token-env" value={draft.token_env ?? ''} maxLength={128}
                onChange={event => setDraft({ ...draft, token_env: event.target.value })} />
            </Row>
          </>}
          <NumberField id="mcp-timeout" label="Connection timeout (seconds)" value={draft.timeout_seconds ?? 30}
            min={1} max={300} set={value => setDraft({ ...draft, timeout_seconds: value })} />
          <Row label={local ? 'Secret environment references' : 'Secret header references'} htmlFor="mcp-references"
            description={'Use a JSON object with env://NAME or mana-secret://external.NAME references.'}>
            <textarea id="mcp-references" className="integration-code" value={references} rows={3}
              onChange={event => setReferences(event.target.value)} />
          </Row>
          <SecretFields title={local ? 'Environment values' : 'Custom header values'} rows={secrets} change={setSecrets} />
          {!!(server?.hidden.legacy_headers.length || server?.hidden.legacy_environment.length) &&
            <p className="integration-note">Existing values stay hidden. To replace one, add a value with the same name.</p>}
        </>}
      <Feedback value={feedback} />
      <div className="settings-buttons">
        <Button type="button" onClick={close} disabled={busy}>Cancel</Button>
        <Button type="submit" variant="default" disabled={busy || (json === undefined && !validRange(draft.timeout_seconds ?? 30, 1, 300))}>
          {busy ? 'Saving…' : 'Save server'}
        </Button>
      </div>
    </form>
  </Section>
}

function RegisteredTools() {
  const [tools, setTools] = useState<RegisteredTool[]>()
  const [error, setError] = useState('')
  async function load() {
    setError('')
    try { setTools(await request('toolsCatalog', undefined)) }
    catch (failure) { setError(errorMessage(failure)) }
  }
  return <details className="integration-tools" onToggle={event => {
    if (event.currentTarget.open && !tools) void load()
  }}>
    <summary>Registered Tools</summary>
    {error ? <p role="alert">{error}</p> : tools ? <ul>{tools.map(tool =>
      <li key={tool.id}>
        <strong>{tool.name}</strong>
        <p>{tool.provider} · {tool.effect.replaceAll('_', ' ')} · {tool.available ? 'Available' : tool.unavailability_reason}</p>
        <p>{tool.description}</p>
      </li>
    )}</ul> : <p role="status">Loading tools…</p>}
  </details>
}

function McpSettings({ onDirty }: { onDirty: (dirty: boolean) => void }) {
  const { data, reload, error } = useRead('mcpRead')
  const [editor, setEditor] = useState<{ server?: McpServer }>()
  const [imported, setImported] = useState<{ job: string; servers: McpServer[] }>()
  const [source, setSource] = useState<McpImportSource>('mana')
  const [feedback, setFeedback] = useState<FeedbackValue>()
  const [transfer, setTransfer] = useState(false)
  useDirty(Boolean(editor || imported), onDirty)
  const importJob = imported?.job
  useEffect(() => () => {
    if (importJob) void request('integrationCancel', { job: importJob }).catch(() => undefined)
  }, [importJob])
  const run = async (operation: 'import' | 'export' | 'save') => {
    setTransfer(true)
    setFeedback(undefined)
    try {
      if (operation === 'import') {
        const result = await request('mcpImport', { source })
        if (result) setImported(result)
      } else if (operation === 'export') {
        if ((await request('mcpExport', undefined)).saved) {
          setFeedback({ tone: 'success', text: 'Configuration exported. Secret values were omitted.' })
        }
      } else if (imported && (await request('mcpImportCommit', { job: imported.job })).saved) {
        setImported(undefined)
        await reload()
      }
    } catch (error) { setFeedback({ tone: 'error', text: errorMessage(error) }) }
    finally { setTransfer(false) }
  }
  return <>
    <div className="integration-toolbar">
      <Button type="button" variant="default" onClick={() => setEditor({})} disabled={!!editor || !!imported}>
        <Plus size={16} aria-hidden="true" />Add server
      </Button>
      <label className="integration-select">Import format
        <select value={source} aria-label="Import format" onChange={event => setSource(event.target.value as McpImportSource)}>
          <option value="mana">Mana-Agent</option><option value="codex">Codex</option>
          <option value="claude">Claude Desktop</option><option value="cursor">Cursor</option>
        </select>
      </label>
      <Button type="button" variant="outline" onClick={() => { void run('import') }} disabled={transfer || !!editor || !!imported}>
        <Upload size={15} aria-hidden="true" />Import
      </Button>
      <Button type="button" variant="outline" onClick={() => { void run('export') }} disabled={transfer}>
        <Download size={15} aria-hidden="true" />Export
      </Button>
    </div>
    <RegisteredTools />
    <Feedback value={feedback} />
    {editor && <McpEditor server={editor.server} close={() => setEditor(undefined)}
      saved={async () => { setEditor(undefined); await reload() }} />}
    {imported && <Section title="Review imported servers">
      <p className="integration-note">These servers will be imported disabled. Review their permissions before enabling them.</p>
      <ul className="integration-review">{imported.servers.map(server => <li key={server.id}>
        <strong>{server.id}</strong>
        <p>{transports[server.transport]}</p>
        <code>{server.transport === 'stdio'
          ? [server.command, ...(server.args ?? [])].map(argument => JSON.stringify(argument)).join(' ')
          : server.url}</code>
      </li>)}</ul>
      <div className="settings-buttons">
        <Button type="button" onClick={() => setImported(undefined)} disabled={transfer}>Cancel</Button>
        <Button variant="default" type="button" onClick={() => { void run('save') }} disabled={transfer}>Import disabled servers</Button>
      </div>
    </Section>}
    {error && <LoadError message={error} retry={() => { void reload() }} />}
    {!error && !data && <Loading label="Loading MCP servers" />}
    {data?.length === 0 && <div className="integration-empty"><Plug size={23} aria-hidden="true" />
      <p>No MCP servers configured.</p></div>}
    <div className="integration-list">
      {data?.map(server => <McpCard server={server} key={server.id + server.version}
        edit={() => { if (!editor && !imported) setEditor({ server }) }} changed={reload} report={setFeedback} />)}
    </div>
  </>
}

const credentialSections = [
  { title: 'AI providers', kinds: ['provider'] },
  { title: 'External services', kinds: ['web', 'mcp', 'external'] },
]

function CredentialCard({ row, edit, remove }: {
  row: CredentialRow; edit: () => void; remove: () => void
}) {
  const { connection, check, cancel, canCancel } = useConnection()
  return <article className="integration-card integration-credential">
    <div className="integration-card-title">
      <h3>{row.label}</h3>
      <p>{row.status === 'configured' ? 'Configured' : row.status === 'unavailable' ? 'Credential unavailable' : 'No credential'}
        {row.source && ` · ${row.source}`}</p>
    </div>
    <div className="integration-card-row">
      {row.editable !== false && <Button type="button" className="integration-small-button" variant="outline" onClick={edit}>
        {row.status === 'unconfigured' ? 'Add credential' : 'Replace credential'}
      </Button>}
      {row.editable !== false && row.status !== 'unconfigured' &&
        <Button type="button" className="integration-small-button" variant="ghost" onClick={remove}>Remove</Button>}
      {row.testable && connection?.status !== 'connecting' &&
        <Button type="button" className="integration-small-button" variant="ghost" onClick={() => {
          void check(() => request('credentialProbe', { kind: row.kind, id: row.id }))
        }}>Test connection</Button>}
      {connection?.status === 'connecting' && canCancel &&
        <Button type="button" className="integration-small-button" variant="ghost" onClick={() => { void cancel() }}>Cancel check</Button>}
    </div>
    {connection && <Connection receipt={connection} />}
    {connection?.message && connection.status !== 'connected' && <p className="integration-note">{connection.message}</p>}
  </article>
}

function CredentialsSettings({ onDirty, refreshProviders }: {
  onDirty: (dirty: boolean) => void; refreshProviders: () => Promise<void>
}) {
  const { data, error, reload } = useRead('credentialsRead')
  const [draft, setDraft] = useState<CredentialTarget>()
  const [value, setValue] = useState('')
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState<FeedbackValue>()
  useDirty(Boolean(draft), onDirty)
  const close = () => { setDraft(undefined); setValue('') }
  async function save(target: CredentialTarget, secret: string | null) {
    setBusy(true); setFeedback(undefined)
    try {
      const reply = await request('credentialChange', { kind: target.kind, id: target.id, value: secret })
      if (!reply.saved) return
      close()
      await reload()
      if (target.kind === 'provider') await refreshProviders()
      setFeedback({ tone: 'success', text: secret === null ? 'Credential removed.' : 'Credential saved.' })
    } catch (error) { setFeedback({ tone: 'error', text: errorMessage(error) }) }
    finally { setBusy(false) }
  }

  async function api(action: 'generate' | 'rotate' | 'revoke') {
    setBusy(true); setFeedback(undefined)
    try {
      const reply = await request('apiCredential', { action })
      if (!reply.saved) return
      await reload()
      setFeedback({ tone: reply.copied === false ? 'error' : 'success',
        text: action === 'revoke' ? 'Managed API token revoked.' : reply.copied ?
          'New API token copied to the clipboard.' : 'The token was saved, but copying failed. Rotate it to copy a new token.' })
    } catch (error) {
      await reload()
      setFeedback({ tone: 'error', text: errorMessage(error) })
    } finally { setBusy(false) }
  }
  const apiState = data?.api
  return <>
    <Feedback value={feedback} />
    {error && <LoadError message={error} retry={() => { void reload() }} />}
    {!error && !data && <Loading label="Loading credential metadata" />}
    {apiState && <Section title="Mana-Agent API">
      <div className="integration-card">
        <h3>{apiState.environment ? 'Environment token' : {
          active: 'Managed token configured', revoked: 'Managed token revoked', absent: 'No managed token',
          unavailable: 'Managed token status unavailable',
        }[apiState.state]}</h3>
        <p className="integration-note">This token authenticates API clients. A separately hosted server can supply its own environment token.</p>
        {!apiState.environment && <div className="integration-card-row">
          {apiState.state === 'active'
            ? <Button className="integration-small-button" variant="outline" disabled={busy} onClick={() => { void api('rotate') }}>Rotate token</Button>
            : <Button className="integration-small-button" variant="outline" disabled={busy} onClick={() => { void api('generate') }}>Generate token</Button>}
          {apiState.state !== 'absent' && <Button className="integration-small-button" variant="ghost" disabled={busy}
            onClick={() => { void api('revoke') }}>{apiState.state === 'revoked' ? 'Retry secure removal' : 'Revoke token'}</Button>}
        </div>}
      </div>
    </Section>}
    {draft && <Section title={draft.id ? `Edit credential for ${draft.id}` : 'Add named credential'}>
      <form className="integration-editor" onSubmit={event => { event.preventDefault(); void save(draft, value) }}>
        {draft.kind === 'external' && <Row label="Reference name" htmlFor="integration-credential-id"
          description="Use letters, numbers, underscores, or hyphens. API Manager reads mana-secret://external.NAME.">
          <input id="integration-credential-id" required maxLength={64} pattern={String.raw`[A-Za-z0-9_\-]+`}
            value={draft.id} onChange={event => setDraft({ ...draft, id: event.target.value })} />
        </Row>}
        <Row label="Credential value" htmlFor="integration-credential-value">
          <input autoFocus id="integration-credential-value" type="password" required autoComplete="off"
            maxLength={4096} value={value} onChange={event => setValue(event.target.value)} />
        </Row>
        <div className="settings-buttons">
          <Button type="button" onClick={close} disabled={busy}>Cancel</Button>
          <Button type="submit" variant="default" disabled={busy || !value.trim() || !draft.id}>Save credential</Button>
        </div>
      </form>
    </Section>}
    {data && credentialSections.map(group => <Section title={group.title} key={group.title}>
      {group.title === 'External services' && <div className="integration-toolbar">
        <Button type="button" variant="outline" className="integration-small-button" disabled={busy || !!draft}
          onClick={() => { setValue(''); setDraft({ kind: 'external', id: '' }) }}>
          <Plus size={15} aria-hidden="true" />Add named credential
        </Button>
      </div>}
      <div className="integration-list">{data.rows.filter(row => group.kinds.includes(row.kind)).map(row =>
        <CredentialCard key={row.kind + ':' + row.id} row={row}
          edit={() => { if (!draft && !busy) { setValue(''); setDraft({ kind: row.kind, id: row.id }) } }}
          remove={() => { if (!busy && !draft) void save(row, null) }} />)}</div>
    </Section>)}
  </>
}

const authLabels: Record<GitHubSource | 'disabled', string> = {
  token: 'Personal access token', gh_cli: 'GitHub CLI', environment: 'Environment variable',
  reference: 'Stored credential reference', disabled: 'Disconnected',
}

function GitHubCard({ initial, source }: { initial: IntegrationConnection; source: GitHubSource | 'disabled' }) {
  const { connection, check, cancel, canCancel } = useConnection(initial)
  const account = connection?.account
  const reset = account?.reset_at ?? connection?.reset_at
  const remaining = account?.remaining ?? connection?.remaining
  return <div className="integration-card">
    <div className="integration-card-top">
      {account?.avatar && <img className="integration-avatar" src={account.avatar} alt="" referrerPolicy="no-referrer" />}
      <div className="integration-card-title">
        <h3>{account?.username ?? 'GitHub'}</h3>
        <p>{[account?.name, authLabels[source]].filter(Boolean).join(' · ')}</p>
      </div>
      <Connection receipt={connection} />
    </div>
    {connection?.message && <p className="integration-note">{connection.message}</p>}
    <dl className="settings-facts">
      {account && <div><dt>Last verified</dt><dd>{when(account.verified_at)}</dd></div>}
      {account?.scopes?.length ? <div><dt>Reported scopes</dt><dd>{account.scopes.join(', ')}</dd></div> : null}
      {remaining !== null && remaining !== undefined && <div><dt>Requests remaining</dt><dd>{remaining}</dd></div>}
      {reset ? <div><dt>Rate limit resets</dt><dd>{new Date(reset * 1000).toLocaleString()}</dd></div> : null}
      {!!connection?.retry_after && <div><dt>Retry after</dt><dd>{connection.retry_after} seconds</dd></div>}
    </dl>
    <div className="integration-card-row">
      {source !== 'disabled' && connection?.status !== 'connecting' &&
        <Button type="button" className="integration-small-button" variant="outline" onClick={() => {
          void check(() => request('githubProbe', undefined))
        }}>{account ? 'Refresh account' : 'Test connection'}</Button>}
      {connection?.status === 'connecting' && canCancel &&
        <Button type="button" className="integration-small-button" variant="ghost" onClick={() => { void cancel() }}>Cancel check</Button>}
    </div>
  </div>
}

function GitHubSettings({ onDirty }: { onDirty: (dirty: boolean) => void }) {
  const { data, error, reload } = useRead('githubRead')
  const [draft, setDraft] = useState<{ source: GitHubSource; reference: string; value: string }>()
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState<FeedbackValue>()
  useDirty(Boolean(draft), onDirty)
  async function save() {
    if (!draft) return
    setBusy(true); setFeedback(undefined)
    try {
      const reply = await request('githubConnect', draft)
      if (reply.saved) {
        setDraft(undefined)
        await reload()
      } else {
        const detail = reply.connection?.message
        const retry = reply.connection?.retry_after
        setFeedback({ tone: 'error', text: [detail ?? 'GitHub could not verify the account.',
          retry ? `Retry after ${retry} seconds.` : ''].filter(Boolean).join(' ') })
      }
    } catch (error) { setFeedback({ tone: 'error', text: errorMessage(error) }) }
    finally { setBusy(false) }
  }
  async function disconnect() {
    setBusy(true); setFeedback(undefined)
    try {
      if ((await request('githubDisconnect', undefined)).saved) { setDraft(undefined); await reload() }
    } catch (error) { setFeedback({ tone: 'error', text: errorMessage(error) }) }
    finally { setBusy(false) }
  }
  const source = data?.source ?? 'disabled'
  return <>
    {error && <LoadError message={error} retry={() => { void reload() }} />}
    {!error && !data && <Loading label="Loading GitHub settings" />}
    <Feedback value={feedback} />
    {data && <>
      <GitHubCard key={source + (data.connection.account?.verified_at ?? '')} initial={data.connection} source={source} />
      <div className="integration-toolbar">
        <Button type="button" variant="default" disabled={busy || !!draft} onClick={() =>
          setDraft({ source: source === 'disabled' ? 'token' : source, reference: data.reference, value: '' })}>
          {source === 'disabled' ? 'Connect GitHub' : source === 'token' ? 'Replace token or change source' : 'Change source'}
        </Button>
        {source !== 'disabled' && <Button type="button" variant="outline" disabled={busy}
          onClick={() => { void disconnect() }}>Disconnect</Button>}
      </div>
    </>}
    {draft && <Section title="Authentication">
      <form className="integration-editor" onSubmit={event => { event.preventDefault(); void save() }}>
        <Row htmlFor="github-auth-source" label="Authentication source">
          <select id="github-auth-source" value={draft.source} onChange={event =>
            setDraft({ source: event.target.value as GitHubSource,
              reference: event.target.value === 'environment' ? 'GH_TOKEN' : '', value: '' })}>
            {Object.entries(authLabels).filter(([key]) => key !== 'disabled').map(([key, label]) =>
              <option key={key} value={key}>{label}</option>)}
          </select>
        </Row>
        {draft.source === 'token' && <>
          <Row htmlFor="github-pat" label="Personal access token"
            description="Use a fine-grained token with only the repositories and permissions you need.">
            <input id="github-pat" type="password" maxLength={4096} autoComplete="off" value={draft.value}
              onChange={event => setDraft({ ...draft, value: event.target.value })} />
          </Row>
          <Button type="button" variant="ghost" className="integration-small-button" onClick={() => {
            void request('githubTokenHelp', undefined).catch(error => setFeedback({ tone: 'error', text: errorMessage(error) }))
          }}>Create a fine-grained token ↗</Button>
        </>}
        {draft.source === 'environment' && <Row htmlFor="github-env" label="Token environment variable">
          <select id="github-env" value={draft.reference}
            onChange={event => setDraft({ ...draft, reference: event.target.value })}>
            {[...new Set(['GH_TOKEN', 'GITHUB_TOKEN', 'MANA_GITHUB_TOKEN',
              ...(source === 'environment' && data?.reference ? [data.reference] : [])])].map(name =>
              <option value={name} key={name}>{name}</option>)}
          </select>
        </Row>}
        {draft.source === 'reference' && <Row htmlFor="github-ref" label="Credential reference"
          description="Use a named credential from API Tokens.">
          <input id="github-ref" placeholder="mana-secret://external.github" maxLength={128} required
            value={draft.reference} onChange={event => setDraft({ ...draft, reference: event.target.value })} />
        </Row>}
        <div className="settings-buttons">
          <Button type="button" disabled={busy} onClick={() => setDraft(undefined)}>Cancel</Button>
          <Button type="submit" variant="default" disabled={busy || (draft.source === 'token' && !draft.value.trim())}>
            {busy ? 'Verifying…' : 'Verify and save'}
          </Button>
        </div>
      </form>
    </Section>}
  </>
}

export function IntegrationSettings({ section, onDirty, refreshProviders }: {
  section: SectionId; onDirty: (dirty: boolean) => void; refreshProviders: () => Promise<void>
}) {
  if (section === 'mcp-servers') return <McpSettings onDirty={onDirty} />
  if (section === 'api-tokens') return <CredentialsSettings onDirty={onDirty} refreshProviders={refreshProviders} />
  if (section === 'github') return <GitHubSettings onDirty={onDirty} />
  return null
}
