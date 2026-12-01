import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import {
  BookOpen, Inbox, PanelsTopLeft, Activity as ActivityIcon, ArrowRight, ArrowUp, CircleStop, Clock, FolderGit2, FolderOpen,
  GitBranch, ListChecks, MessageSquare, PanelLeft, PanelRight, Paperclip, Plus, Settings as SettingsIcon,
  Terminal as TerminalIcon, X,
} from 'lucide-react'
import type {
  Activity, Approval, Attachment, ComputerDecision, ComputerRead, ComputerSettings, DesktopAPI, Execution, InboxCard, InboxOperation, Message, Mode, ModePrompt, Permission, Project, ProjectOperation, ProjectView, ProjectViewRow, RuntimePreferences, Session, SessionScope, Settings, Task, Theme, Update, UpdateChannel,
} from '../contracts'
import welcomeLogo from '../../../../logo.png'
import './styles.css'
import { Button as ShadcnButton } from './components/ui/button'
import { ModelSelect, useModelCatalog } from './model-selector'
import { appearanceQuery, applyTheme, normalizeTheme, preferencesKey, type ColorScheme } from './theme'

declare global { interface Window { mana: DesktopAPI } }
const mana = window.mana
const appIcon = './mana-icon.png'
const Diff = lazy(() => import('./Diff'))
const Terminal = lazy(() => import('./Terminal'))
const LiveCanvas = lazy(() => import('./Canvas'))

type Page = 'chat' | 'tasks' | 'changes' | 'terminal' | 'canvas' | 'inbox' | 'project' | 'settings'
type Preferences = {
  theme: Theme; left: boolean; right: boolean; width: number; inspectorWidth: number
  set: (values: Partial<Omit<Preferences, 'set'>>) => void
}
const usePreferences = create<Preferences>()(persist((set) => ({
  theme: 'system', left: true, right: true, width: 242, inspectorWidth: 300,
  set: (values) => set(values),
}), { name: preferencesKey }))
const initialScheme = applyTheme(normalizeTheme(usePreferences.getState().theme))

function Button({ children, onClick, label, className = '', disabled = false, current }: {
  children: ReactNode; onClick?: () => void; label?: string; className?: string; disabled?: boolean; current?: boolean | 'page'
}) {
  return <ShadcnButton type="button" title={label} aria-label={label} aria-current={current} disabled={disabled}
    className={className} onClick={onClick}>{children}</ShadcnButton>
}

function Welcome({ projects, onOpen, onCreate, onClone, onRecent }: {
  projects: Project[]; onOpen: () => void; onCreate: () => void;
  onClone: (url: string) => void; onRecent: (id: string) => void
}) {
  const [cloning, setCloning] = useState(false)
  const [url, setUrl] = useState('')
  return <main className="welcome">
    <div className="welcome-inner">
      <h1><img className="welcome-logo" src={welcomeLogo} alt="Mana-Agent" /></h1>
      <p>Open a project to start working with your agent.</p>
      <div className="quick-actions">
        <Button className="primary" onClick={onOpen}><FolderOpen size={18} /> Open project</Button>
        <Button onClick={() => setCloning(!cloning)}><FolderGit2 size={18} /> Clone repository</Button>
        <Button onClick={onCreate}><Plus size={18} /> Create project</Button>
      </div>
      {cloning && <form className="clone-form" onSubmit={(event) => { event.preventDefault(); onClone(url) }}>
        <input value={url} onChange={(event) => setUrl(event.target.value)} type="url" required
          placeholder="https://github.com/owner/repository.git" aria-label="Repository URL" />
        <button type="submit" className="primary">Clone</button>
      </form>}
      {projects.length > 0 && <section className="recent">
        <h2>Recent projects</h2>
        {projects.map((project) => <Button key={project.id} className="recent-row" onClick={() => onRecent(project.id)}>
          <FolderOpen size={16} /><span><strong>{project.name}</strong><small>{project.directory}</small></span>
          <ArrowRight size={15} />
        </Button>)}
      </section>}
    </div>
  </main>
}

function PlanPrompt({ prompt, respond }: {
  prompt: ModePrompt
  respond: (operation: 'approve' | 'deny' | 'answer', values?: Record<string, string>) => void
}) {
  return <section className="activity-group">
    <h3>{prompt.kind === 'mode.approval' ? 'Review plan' : 'Clarification'}</h3>
    {prompt.kind === 'mode.approval' ? <>
      <p className="plan">{prompt.preview}</p>
      <div className="approval-actions"><Button onClick={() => respond('deny')}>Reject plan</Button>
        <Button className="primary" onClick={() => respond('approve')}>Approve plan</Button></div>
    </> : <form className="plan-form" onSubmit={(event) => {
      event.preventDefault()
      respond('answer', Object.fromEntries([...new FormData(event.currentTarget)].map(([key, value]) => [key, String(value)])))
    }}>
      {prompt.questions?.map((question) => <label key={question.field_id}>{question.prompt}
        {!question.allow_free_form && Object.keys(question.choices).length > 0
          ? <select name={question.field_id} required defaultValue=""><option value="" disabled>Select an answer</option>
              {Object.entries(question.choices).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
            </select>
          : <input name={question.field_id} required />}
      </label>)}
      <button type="submit" className="primary">Submit answers</button>
    </form>}
  </section>
}

function CommandOutput({ event, scope, scheme }: { event: Activity; scope: SessionScope; scheme: ColorScheme }) {
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  const read = async () => {
    if (!event.operation_id || !event.attempt_id) return
    const source = { ...scope, turn: event.execution_id, operation: event.operation_id,
      attempt: event.attempt_id, operation_attempt: event.operation_attempt_id || '' }
    try {
      const [stdout, stderr] = await Promise.all([
        mana.output({ ...source, channel: 'stdout' }), mana.output({ ...source, channel: 'stderr' }),
      ])
      setText([stdout.content && 'stdout\n' + stdout.content,
        stderr.content && 'stderr\n' + stderr.content].filter(Boolean).join('\n\n') || 'No captured output.')
    } catch (error) { setError(String(error)) }
  }
  return <div>{text ? <Suspense fallback={<p>Opening output…</p>}><Terminal text={text} scheme={scheme} /></Suspense>
    : <Button onClick={() => void read()}>Read stdout and stderr</Button>}{error && <p role="alert">{error}</p>}</div>
}

function ActivityPanel({ title, events, approve }: {
  title: string; events: Activity[]; approve: (event: Activity, approved: boolean) => void
}) {
  if (!events.length) return null
  return <section className="activity-group">
    <h3><ActivityIcon size={16} />{title}</h3>
    {events.slice(-35).map((event) => {
      const pending = approvalKind(event)
      return <details key={event.event_id}>
        <summary><span>{event.title || event.type}</span><small data-tone={statusTone(event.status)}>{event.status ?? ''}</small></summary>
        {event.summary || event.message ? <p>{event.summary || event.message}</p> : null}
        {pending && <div className="approval-actions">
          <Button onClick={() => approve(event, false)}>Deny</Button>
          <Button className="primary" onClick={() => approve(event, true)}>Approve</Button>
        </div>}
      </details>
    })}
  </section>
}

function approvalKind(event: Activity): Approval['kind'] | undefined {
  if (event.metadata?.transactional_action_approval || event.type === 'action.approval.required') return 'transactional'
  if (event.type === 'server.waiting_approval') return 'server'
  if (event.type === 'api.waiting_approval') return 'api'
}

function statusTone(status?: string) {
  switch (status) {
    case 'success': case 'passed': case 'verified': case 'succeeded': return 'success'
    case 'failed': case 'error': case 'budget_exhausted': return 'error'
    case 'blocked': case 'waiting': case 'waiting_for_approval': case 'needs_review':
    case 'recovery_review_required': return 'warning'
    case 'in_progress': case 'running': case 'verifying': case 'completed_pending_verification': return 'progress'
  }
}

function TaskList({ tasks, executions, compact = false, onPause, onResume }: {
  tasks: Task[]; executions: Map<string, Execution>; compact?: boolean;
  onPause?: (task: string) => void; onResume?: (task: string) => void
}) {
  return <div className="task-list">
    {tasks.length === 0 && <p className="empty">No tasks recorded for this project.</p>}
    {tasks.map((task) => <article key={task.task_id} className={task.parent_task_id ? 'nested-task' : ''}>
      <div className="task-title"><strong>{task.title}</strong><span data-tone={statusTone(task.status)}>{task.status.replaceAll('_', ' ')}</span></div>
      {task.aggregate_progress && <p data-tone="progress">{task.aggregate_progress}</p>}
      {task.blockers?.length > 0 && <p data-tone="warning">{task.blockers.join(' · ')}</p>}
      {!compact && <>
        {task.owner_agent_id && <small>{task.owner_agent_id}</small>}
        {task.depends_on?.length > 0 && <p>Depends on {task.depends_on.join(', ')}</p>}
        {task.verification_status && <p data-tone={statusTone(task.verification_status)}>Verification {task.verification_status}</p>}
        {executions.get(task.task_id)?.attempts.map((attempt) => <p key={attempt.id} data-tone={statusTone(attempt.state)}>
          Attempt {attempt.number} · {attempt.state.replaceAll('_', ' ')}</p>)}
        {task.status === 'in_progress' && onPause && <Button onClick={() => onPause(task.task_id)}>Pause</Button>}
        {['blocked', 'failed'].includes(task.status) && onResume &&
          <Button onClick={() => onResume(task.task_id)}>Resume</Button>}
      </>}
    </article>)}
  </div>
}

function ExecutionSummary({ executions, events, tasks, onActivity, onInbox }: {
  executions: Execution[]; events: Activity[]; tasks: Task[]; onActivity: () => void; onInbox: () => void
}) {
  const tools = [...new Map(events.filter((event) => event.operation_id || event.type.startsWith('tool.'))
    .map((event) => [event.operation_id || event.event_id, event])).values()].slice(-5).reverse()
  const taskFiles = new Map(tasks.map((task) => [task.task_id, task.files_touched ?? []]))
  const currency = new Intl.NumberFormat(undefined, { style: 'currency', currency: 'USD', maximumFractionDigits: 6 })
  return <div className="execution-summary">
    {executions.map((run) => {
      const files = [...new Set([...run.files, ...(taskFiles.get(run.id) ?? [])])].slice(0, 40)
      return <details key={run.id}>
        <summary>{run.agent || 'Execution'} · <span data-tone={statusTone(run.state)}>{run.state.replaceAll('_', ' ')}</span></summary>
        <p data-tone={statusTone(run.verification)}>Verification {run.verification.replaceAll('_', ' ')}</p>
        <p>{run.tokens.toLocaleString()} recorded tokens
          {run.duration_ms !== null && ` · ${(run.duration_ms / 1000).toLocaleString(undefined, { maximumFractionDigits: 1 })} s`}</p>
        {run.estimated_cost !== null && <p>Estimated {currency.format(run.estimated_cost)}</p>}
        {run.actual_cost !== null && <p>Recorded cost {currency.format(run.actual_cost)}</p>}
        {run.waiting && <p data-tone="warning">{run.waiting.replaceAll('_', ' ')}</p>}
        {run.waiting === 'waiting_for_approval' && <Button onClick={onInbox}>Review pending approval</Button>}
        {run.blocker && <p data-tone="warning">{run.blocker}</p>}
        {run.attempts.map((attempt) => <p key={attempt.id} data-tone={statusTone(attempt.state)}>Attempt {attempt.number} · {attempt.state.replaceAll('_', ' ')}</p>)}
        {files.length > 0 && <><h3>Modified files</h3><ul>{files.map((file) => <li key={file}>{file}</li>)}</ul></>}
      </details>
    })}
    {tools.length > 0 && <details><summary>Recent tool calls</summary>
      <ul>{tools.map((tool) => <li key={tool.event_id}>{tool.title || tool.type} {tool.status && `· ${tool.status}`}</li>)}</ul>
      <Button onClick={onActivity}>Open activity</Button>
    </details>}
  </div>
}

type ChangedFile = { key: string; path: string; state: string; staged: boolean }
function ChangedFiles({ project, scheme }: { project: Project; scheme: ColorScheme }) {
  const [files, setFiles] = useState<ChangedFile[]>([])
  const [history, setHistory] = useState<string[]>([])
  const [branches, setBranches] = useState<string[]>([])
  const [ref, setRef] = useState('')
  const [commitMessage, setCommitMessage] = useState('')
  const [patch, setPatch] = useState('')
  const [current, setCurrent] = useState('')
  const [sideBySide, setSideBySide] = useState(false)
  const [error, setError] = useState('')
  const refresh = useCallback(async () => {
    if (!project.git) return
    try {
      const state = await mana.gitStatus(project.id)
      const rows = state.status.split('\0')
      const changed: ChangedFile[] = []
      for (let index = 1; index < rows.length; index += 1) {
        if (!rows[index]) continue
        const code = rows[index].slice(0, 2)
        const path = rows[index].slice(3)
        if (code.includes('R') || code.includes('C')) index += 1
        if (![' ', '?'].includes(code[0])) changed.push({ key: path + ':staged', path, state: code[0], staged: true })
        if (code[1] !== ' ') changed.push({ key: path + ':working', path, state: code[1], staged: false })
      }
      setFiles(changed)
      setHistory(state.history)
      setBranches(state.branches)
      setError('')
    } catch (err) { setError(String(err)) }
  }, [project])
  useEffect(() => { void refresh() }, [refresh])
  const mutate = async (operation: 'create_branch' | 'switch_branch' | 'commit', value: string) => {
    setError('')
    try {
      const result = await mana.gitAction({ project: project.id, operation, value })
      if (result.ok) {
        setCurrent('')
        setPatch('')
        setRef('')
        setCommitMessage('')
        await refresh()
      }
    } catch (error) { setError(String(error)) }
  }
  const load = async (file: ChangedFile) => {
    setCurrent(file.key)
    setError('')
    try { setPatch((await mana.gitDiff({ project: project.id, path: file.path, staged: file.staged })).diff) }
    catch (err) { setError(String(err)) }
  }
  return <section className="page">
    <div className="page-title"><h2>Changes</h2><Button onClick={() => void refresh()}>Refresh</Button></div>
    {!project.git ? <p className="empty">This project has no Git repository.</p> : <>
      <div className="change-actions">
        <input aria-label="New branch name" placeholder="New branch" value={ref} onChange={(e) => setRef(e.target.value)} />
        <Button disabled={!ref.trim()} onClick={() => void mutate('create_branch', ref.trim())}>Create branch</Button>
        <select aria-label="Switch local branch" value="" onChange={(e) => void mutate('switch_branch', e.target.value)}>
          <option value="">Switch branch</option>
          {branches.map((item) => <option key={item} value={item}>{item}</option>)}
        </select>
      </div>
      {files.some((file) => file.staged) && <div className="change-actions">
        <input aria-label="Commit message" placeholder="Commit message" value={commitMessage} onChange={(e) => setCommitMessage(e.target.value)} />
        <Button disabled={!commitMessage.trim()} onClick={() => void mutate('commit', commitMessage)}>Review commit</Button>
      </div>}
      <div className="change-layout">
        <div className="change-files">
          {files.length === 0 && <p className="empty">Working tree is clean.</p>}
          {files.map((file) => <Button className={file.key === current ? 'selected' : ''} key={file.key}
            onClick={() => void load(file)}><span>{file.state}</span>{file.path}</Button>)}
        </div>
        <div className="patch">
          {error && <p role="alert">{error}</p>}
          {current && <><Button onClick={() => setSideBySide(!sideBySide)}>{sideBySide ? 'Inline' : 'Side by side'}</Button>
            <span className="diff-count">
              <span className="diff-added">+{patch.split('\n').filter((line) => line.startsWith('+') && !line.startsWith('+++ ')).length}</span>
              {' '}<span className="diff-removed">−{patch.split('\n').filter((line) => line.startsWith('-') && !line.startsWith('--- ')).length}</span>
            </span>
            <Suspense fallback={<p>Loading diff…</p>}><Diff patch={patch} sideBySide={sideBySide} scheme={scheme} /></Suspense></>}
        </div>
      </div>
      <h3>Commit history</h3>
      <ul className="history">{history.map((row) => <li key={row}>{row.split('\t').join('  ')}</li>)}</ul>
    </>}
  </section>
}

function ComputerControls({ scope }: { scope: SessionScope }) {
  const [state, setState] = useState<ComputerRead>()
  const [settings, setSettings] = useState<ComputerSettings>()
  const [message, setMessage] = useState('')
  const refresh = useCallback(async () => {
    try {
      const value = await mana.computer({ project: scope.project, session: scope.session })
      setState(value)
      setSettings(value.settings)
    } catch (error) { setMessage(String(error)) }
  }, [scope.project, scope.session])
  useEffect(() => { void refresh() }, [refresh])

  const approve = async (request: string, decision: ComputerDecision) => {
    try {
      const result = await mana.approveComputer({ ...scope, request, decision })
      if (result.message) setMessage(result.message)
      await refresh()
    } catch (error) { setMessage(String(error)) }
  }
  return <section className="settings-section">
    <h3>Computer Control</h3>
    {settings && <form className="plan-form" onSubmit={(event) => {
      event.preventDefault()
      void mana.configureComputer(settings).then((result) => {
        if (result.saved) { setMessage('Computer-control policy saved.'); void refresh() }
      }).catch((error) => setMessage(String(error)))
    }}>
      <label><input type="checkbox" checked={settings.enabled}
        onChange={(event) => setSettings({ ...settings, enabled: event.target.checked })}/> Enable computer control</label>
      <label><input type="checkbox" checked={settings.allow_remote_control}
        onChange={(event) => setSettings({ ...settings, allow_remote_control: event.target.checked })}/> Allow configured remote clients</label>
      <label><input type="checkbox" checked={settings.require_local_confirmation_for_high_risk}
        onChange={(event) => setSettings({ ...settings, require_local_confirmation_for_high_risk: event.target.checked })}/> Require local confirmation for high-risk remote actions</label>
      <label><input type="checkbox" checked={settings.audit_enabled}
        onChange={(event) => setSettings({ ...settings, audit_enabled: event.target.checked })}/> Record sanitized audit log</label>
      <label>Audit retention in days <input type="number" min={1} max={3650} value={settings.audit_retention_days}
        onChange={(event) => setSettings({ ...settings, audit_retention_days: Number(event.target.value) })}/></label>
      <label>Allowed filesystem paths<textarea value={settings.allowed_paths.join('\n')}
        onChange={(event) => setSettings({ ...settings, allowed_paths: event.target.value.split('\n') })}/></label>
      <details><summary>Permission scopes</summary>{Object.entries(settings.permissions).map(([name, value]) =>
        <label key={name}>{name}<select value={value} onChange={(event) => setSettings({
          ...settings, permissions: { ...settings.permissions, [name]: event.target.value as 'denied' | 'ask' | 'always' },
        })}><option value="denied">Deny</option><option value="ask">Ask</option><option value="always">Always allow</option>
        </select></label>)}</details>
      <button type="submit" className="primary">Save computer-control policy</button>
    </form>}
    <Button onClick={() => void refresh()}>Refresh pending requests</Button>
    {state?.capabilities && <details><summary>Capability matrix</summary><pre className="project-details">{JSON.stringify(state.capabilities, null, 2)}</pre></details>}
    {state?.permissions.map((item) => <article className="activity-group" key={item.permission_request_id}>
      <p>{item.preview}</p><small>{item.permission_scope}</small>
      <div className="approval-actions">
        <Button onClick={() => void approve(item.permission_request_id, 'deny')}>Deny</Button>
        <Button className="primary" onClick={() => void approve(item.permission_request_id, 'allow_once')}>Allow once</Button>
        <Button onClick={() => void approve(item.permission_request_id, 'allow_session')}>Allow for session</Button>
        <Button onClick={() => void approve(item.permission_request_id, 'always_allow')}>Always allow</Button>
      </div>
    </article>)}
    {state?.confirmations.map((item) => <article className="activity-group" key={item.confirmation_request_id}>
      <p>{item.preview}</p>
      <Button className="primary" onClick={() => void approve(item.confirmation_request_id, 'confirm')}>Approve exact action</Button>
    </article>)}
    {message && <p role="status">{message}</p>}
  </section>
}

const modelRoles = [['model', 'Main model'], ['coding_model', 'Coding model'], ['fast_model', 'Fast/Tool model']] as const

function RuntimeSettings({ providers, refresh }: { providers: Settings['providers']; refresh: () => Promise<void> }) {
  const [draft, setDraft] = useState<RuntimePreferences>()
  const [saved, setSaved] = useState<RuntimePreferences>()
  const [status, setStatus] = useState('')
  const [editingKey, setEditingKey] = useState(false)
  const [saving, setSaving] = useState(false)
  const keyInput = useRef<HTMLInputElement>(null)
  const catalog = useModelCatalog(draft?.provider ?? '')
  const loadPreferences = async () => {
    const values = await mana.preferences()
    setDraft(values)
    setSaved(values)
  }
  useEffect(() => {
    void loadPreferences().catch((error) => setStatus(String(error)))
  }, [])
  if (!draft) return status ? <p role="alert">{status}</p> : null
  const set = <K extends keyof RuntimePreferences>(key: K, value: RuntimePreferences[K]) => setDraft({ ...draft, [key]: value })
  const credential = providers.find((item) => item.id === draft.provider)
  const savedModels = saved?.provider === draft.provider ? saved : undefined
  const modelsChanged = !savedModels || modelRoles.some(([role]) => draft[role] !== savedModels[role])
  const validModels = !!draft.model && modelRoles.every(([role]) =>
    !draft[role] || draft[role] === savedModels?.[role] || catalog.models.some((item) => item.id === draft[role]))
  const storeCredential = async () => {
    const input = keyInput.current
    const key = input?.value.trim()
    if (!input || !key || saving) return
    input.value = ''
    setSaving(true)
    setStatus('')
    try {
      const result = await mana.saveCredential(draft.provider, key)
      if (result.saved) {
        setEditingKey(false)
        setStatus('Credential saved.')
        await refresh()
        catalog.refresh()
      }
    } catch (error) { setStatus(String(error)) }
    finally { setSaving(false) }
  }
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (saving || (modelsChanged && !validModels)) return
    setSaving(true)
    setStatus('')
    try {
      if ((await mana.configureRuntime(draft)).saved) {
        await Promise.all([refresh(), loadPreferences()])
        setStatus('Shared settings saved.')
      }
    } catch (error) { setStatus(String(error)) }
    finally { setSaving(false) }
  }
  return <form className="plan-form" onSubmit={(event) => void submit(event)}>
    <section className="settings-section"><h3>General</h3>
      <label>Activity detail <select value={draft.activity} onChange={(e) => set('activity', e.target.value as RuntimePreferences['activity'])}>
        <option value="minimal">Minimal</option><option value="normal">Normal</option><option value="verbose">Verbose</option>
      </select></label>
    </section>
    <section className="settings-section"><h3>Models</h3>
      <label>Inference provider <select aria-label="Inference provider" value={draft.provider} disabled={saving} onChange={(event) => {
        const provider = event.target.value
        const previous = saved?.provider === provider ? saved : undefined
        setDraft({ ...draft, provider, model: previous?.model ?? '',
          coding_model: previous?.coding_model ?? '', fast_model: previous?.fast_model ?? '' })
        setEditingKey(false)
        setStatus('')
        catalog.refresh()
      }}>
        {providers.map((provider) => <option key={provider.id} value={provider.id}>{provider.label}</option>)}
      </select></label>
      <div className="change-actions">
        {credential?.configured && <span>Provider key saved</span>}
        {credential?.configured && !editingKey &&
          <Button disabled={saving} onClick={() => setEditingKey(true)}>Replace key</Button>}
        <Button disabled={saving || catalog.loading} onClick={catalog.refresh}>Refresh models</Button>
      </div>
      {credential && (!credential.configured || editingKey) && <div className="change-actions">
        <input key={draft.provider} ref={keyInput} type="password" autoComplete="off" disabled={saving}
          aria-label="Provider key" placeholder="Provider key" onKeyDown={(event) => {
            if (event.key === 'Enter') { event.preventDefault(); void storeCredential() }
          }} />
        <Button disabled={saving} onClick={() => void storeCredential()}>Save credential</Button>
      </div>}
      <p className="catalog-status" role="status">{catalog.loading ? 'Fetching models…' : catalog.error ||
        (catalog.models.length ? '' : 'No compatible models discovered.')}</p>
      {modelRoles.map(([role, label]) => <label key={role}>{label}
        <ModelSelect label={label} value={draft[role]} select={(value) => set(role, value)} models={catalog.models}
          savedValue={savedModels?.[role]} placeholder={role === 'model' ? 'Select a model' : 'Use Main model'}
          disabled={saving} />
      </label>)}
    </section>
    <section className="settings-section"><h3>Model routing</h3>
      <label><input type="checkbox" checked={draft.adaptive_routing} onChange={(e) => set('adaptive_routing', e.target.checked)}/> Adaptive routing</label>
    </section>
    <section className="settings-section"><h3>Agents</h3>
      <label>Concurrent worker limit <input type="number" min={1} max={50} value={draft.lane_workers}
        onChange={(e) => set('lane_workers', Number(e.target.value))}/></label>
    </section>
    <section className="settings-section"><h3>Coding engine</h3>
      <label>Backend <select value={draft.engine} onChange={(e) => set('engine', e.target.value as RuntimePreferences['engine'])}>
        <option value="internal">Mana-Agent native</option><option value="external">Codex</option>
      </select></label>
    </section>
    <section className="settings-section"><h3>Tools</h3>
      <label>Internal tool call limit <input type="number" min={1} max={200} value={draft.tool_limit}
        onChange={(e) => set('tool_limit', Number(e.target.value))}/></label>
    </section>
    <section className="settings-section"><h3>Permissions</h3>
      <label>Shared approval policy <select value={draft.approval} onChange={(e) => set('approval', e.target.value as Permission)}>
        <option value="default">Ask for approval</option><option value="auto_approve_safe">Auto-approve safe actions</option>
        <option value="full_access">Full access</option>
      </select></label>
    </section>
    <section className="settings-section"><h3>Memory</h3>
      <label>Memory request timeout in seconds <input type="number" min={1} max={300} value={draft.memory_timeout}
        onChange={(e) => set('memory_timeout', Number(e.target.value))}/></label>
    </section>
    <section className="settings-section"><h3>Logging</h3>
      <label>Context cost log retention in days <input type="number" min={1} max={3650} value={draft.log_retention}
        onChange={(e) => set('log_retention', Number(e.target.value))}/></label>
    </section>
    <button type="submit" className="primary" disabled={saving || (modelsChanged && !validModels)}>Save shared settings</button>
    {status && <p role="status">{status}</p>}
  </form>
}

function SettingsPage({ settings, theme, setTheme, refresh, scope }: {
  settings?: Settings; theme: Theme; setTheme: (theme: Theme) => void; refresh: () => Promise<void>; scope?: SessionScope
}) {
  const [version, setVersion] = useState('')
  const [coreVersion, setCoreVersion] = useState('')
  const [channel, setChannel] = useState<UpdateChannel>(
    localStorage.getItem('mana-desktop-update-channel') === 'prerelease' ? 'prerelease' : 'stable')
  const [update, setUpdate] = useState<Update | null>(null)
  const [status, setStatus] = useState('')
  const [working, setWorking] = useState(false)
  useEffect(() => {
    void mana.version().then(setVersion)
    void mana.health().then((health) => setCoreVersion(health.coreVersion), () => setCoreVersion('Unavailable'))
  }, [])
  const check = async () => {
    setWorking(true)
    setStatus('')
    setUpdate(null)
    try {
      const candidate = await mana.checkUpdate(channel)
      setUpdate(candidate)
      if (!candidate) setStatus('No newer version is available on this channel.')
    } catch (error) { setStatus(String(error)) }
    finally { setWorking(false) }
  }
  const download = async (name: string) => {
    if (!update) return
    setWorking(true)
    try {
      const saved = await mana.downloadUpdate(update.id, name)
      if (saved) setStatus(`Verified installer saved to ${saved}`)
    } catch (error) { setStatus(String(error)) }
    finally { setWorking(false) }
  }
  return <section className="page">
    <div className="page-title"><h2>Settings</h2></div>
    <div className="settings-section"><h3>Appearance</h3>
      <label htmlFor="appearance-theme">Theme</label>{' '}
      <select id="appearance-theme" value={theme} onChange={(event) => setTheme(event.target.value as Theme)}>
        <option value="system">System</option><option value="light">Light</option><option value="dark">Dark</option>
      </select>
    </div>
    <div className="settings-section"><h3>Runtime</h3>
      <dl><dt>Model</dt><dd>{settings?.model || 'Configured by runtime'}</dd>
        <dt>Coding engine</dt><dd>{settings?.coding_engine || 'Loading'}</dd>
        <dt>Approval policy</dt><dd>{settings?.approval || 'Loading'}</dd></dl>
    </div>
    <RuntimeSettings providers={settings?.providers || []} refresh={refresh} />
    <div className="settings-section"><h3>Keyboard shortcuts</h3>
      <dl><dt>Ctrl or ⌘ + O</dt><dd>Open project</dd><dt>Ctrl or ⌘ + N</dt><dd>New session</dd>
        <dt>Ctrl or ⌘ + Shift + I</dt><dd>Toggle execution inspector</dd>
        <dt>Ctrl or ⌘ + Enter</dt><dd>Send message or steering</dd></dl>
    </div>
    <div className="settings-section"><h3>Updates</h3>
      <label>Channel <select value={channel} disabled={working} onChange={(event) => {
        const selected = event.target.value as UpdateChannel
        localStorage.setItem('mana-desktop-update-channel', selected)
        setChannel(selected)
        setUpdate(null)
        setStatus('')
      }}><option value="stable">Stable</option><option value="prerelease">Prerelease</option></select></label>
      <Button disabled={working} onClick={() => void check()}>Check for updates</Button>
      {update && update.files.map((file) => <p key={file.name}><Button disabled={working}
        onClick={() => void download(file.name)}>Download {file.name}</Button></p>)}
      {status && <p role="status">{status}</p>}
    </div>
    {scope && <ComputerControls key={scope.session} scope={scope} />}
    <div className="settings-section"><h3>About</h3><p>Mana-Agent Desktop {version}</p><p>Mana-Agent Core {coreVersion}</p></div>
  </section>
}

const projectViews: Record<ProjectView, string> = {
  evidence: 'Repository evidence', memory: 'Memory', automations: 'Automations', observability: 'Observability',
  connectors: 'Connectors', fleet: 'Fleet', processes: 'Processes', reports: 'Reports', skills: 'Skill proposals',
}
function InboxPage({ scope }: { scope: SessionScope }) {
  const [items, setItems] = useState<InboxCard[]>([])
  const [status, setStatus] = useState('')
  const load = useCallback(async () => {
    try { setItems(await mana.inbox({ project: scope.project, session: scope.session })) }
    catch (error) { setStatus(String(error)) }
  }, [scope.project, scope.session])
  useEffect(() => { void load() }, [load])
  const respond = async (item: InboxCard, operation: InboxOperation, answers?: Record<string, string>) => {
    setStatus('')
    try {
      await mana.respondInbox({ ...scope, item: item.inbox_item_id, version: item.version, operation, answers })
      await load()
    } catch (error) { setStatus(String(error)) }
  }
  return <section className="page">
    <div className="page-title"><h2>Human Inbox</h2><Button onClick={() => void load()}>Refresh</Button></div>
    {status && <p role="status">{status}</p>}
    {!items.length && !status && <p className="empty">No review items are assigned to you in this session.</p>}
    {items.map((item) => <details key={item.inbox_item_id}>
      <summary>{item.title} <small>{item.status} · {item.risk_level}</small></summary>
      <p className="plan">{item.summary}</p>
      {['delivered', 'pending', 'recorded'].includes(item.status) && <>
        <div className="approval-actions">
          {item.allowed_responses.filter((operation) => ['approve', 'deny', 'cancel'].includes(operation)).map((operation) =>
            <Button key={operation} className={operation === 'approve' ? 'primary' : ''} onClick={() => void respond(item, operation)}>{operation}</Button>)}
        </div>
        {item.allowed_responses.includes('answer') && <form className="plan-form" onSubmit={(event) => {
          event.preventDefault()
          void respond(item, 'answer', Object.fromEntries([...new FormData(event.currentTarget)].map(([key, value]) => [key, String(value)])))
        }}>
          {item.requested_fields.map((field) => <label key={field.field_id}>{field.prompt}
            {field.choices.length > 0 && !field.allow_free_form
              ? <select name={field.field_id} required defaultValue=""><option disabled value="">Choose</option>
                  {field.choices.map((choice) => <option key={choice} value={choice}>{choice}</option>)}</select>
              : <input name={field.field_id} required />}
          </label>)}
          <button type="submit" className="primary">Submit answers</button>
        </form>}
      </>}
    </details>)}
  </section>
}
function ProjectData({ project }: { project: Project }) {
  const [view, setView] = useState<ProjectView>('evidence')
  const [rows, setRows] = useState<ProjectViewRow[]>([])
  const [query, setQuery] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')
  const [generation, setGeneration] = useState(0)
  const [depth, setDepth] = useState('normal')
  const act = async (operation: ProjectOperation, target: string, digest?: string, text?: string) => {
    setStatus('')
    try {
      const result = await mana.projectAction({ project: project.id, operation, target, digest, text })
      if (result.message) setStatus(result.message)
      setGeneration((value) => value + 1)
    } catch (error) { setStatus(String(error)) }
  }
  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError('')
    void mana.projectView({ project: project.id, view, query }).then((items) => {
      if (!cancelled) setRows(items)
    }).catch((error: unknown) => {
      if (!cancelled) { setRows([]); setError(String(error)) }
    }).finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [project.id, view, query, generation])
  return <section className="page">
    <div className="page-title"><h2>Project data</h2>
      <select aria-label="Project data view" value={view} onChange={(event) => {
        setQuery('')
        setView(event.target.value as ProjectView)
      }}>
        {Object.entries(projectViews).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
      </select>
    </div>
    {['evidence', 'memory'].includes(view) && <form className="change-actions" onSubmit={(event) => {
      event.preventDefault()
      setQuery(String(new FormData(event.currentTarget).get('query') || ''))
    }}><input name="query" placeholder="Search project records" aria-label="Search project records"/>
      <button type="submit">Search</button></form>}
    {view === 'connectors' && <details><summary>Connect a Telegram bot</summary>
      <form className="plan-form" onSubmit={(event) => {
        event.preventDefault()
        const form = event.currentTarget
        const values = new FormData(form)
        const ids = (name: string) => String(values.get(name) || '').trim().split(/[\s,]+/).filter(Boolean).map(Number)
        const inputs = {
          project: project.id, token: String(values.get('token') || ''),
          transport: String(values.get('transport')) as 'auto' | 'polling' | 'webhook',
          users: ids('users'), chats: ids('chats'), webhook: String(values.get('webhook') || ''),
        }
        if (![...inputs.users, ...inputs.chats].every(Number.isSafeInteger)) {
          setStatus('Enter valid Telegram user and chat IDs.')
          return
        }
        form.reset()
        void mana.connectTelegram(inputs).then((result) => {
          if (result.message) setStatus(result.message)
          setGeneration((value) => value + 1)
        }).catch((error) => setStatus(String(error)))
      }}>
        <label>Bot token<input type="password" autoComplete="off" name="token" required /></label>
        <label>Allowed users<input name="users" /></label>
        <label>Allowed chats<input name="chats" /></label>
        <label>Transport<select name="transport"><option value="auto">Auto</option><option value="polling">Polling</option><option value="webhook">Webhook</option></select></label>
        <label>Webhook URL<input name="webhook" type="url" /></label>
        <button type="submit">Validate and connect</button>
      </form>
    </details>}
    {view === 'reports' && <div className="change-actions">
      <select aria-label="Analysis depth" value={depth} onChange={(event) => setDepth(event.target.value)}>
        <option value="quick">Quick</option><option value="normal">Normal</option><option value="full">Full</option>
      </select><Button onClick={() => void act('report.generate', depth)}>Generate analysis</Button>
    </div>}
    {status && <p role="status">{status}</p>}
    {error && <p role="alert">{error}</p>}
    {loading ? <p>Loading {projectViews[view].toLowerCase()}…</p>
      : !error && !rows.length ? <p className="empty">No records available.</p>
      : rows.map((row) => <details key={row.id}>
        <summary>{row.title}</summary>{row.summary && <p>{row.summary}</p>}
        <pre className="project-details">{typeof row.details.content === 'string'
          ? row.details.content : JSON.stringify(row.details, null, 2)}</pre>
        {view === 'automations' && <div className="approval-actions">
          <Button onClick={() => void act('automation.run', row.id)}>Run automation</Button>
          <Button onClick={() => void act('automation.delete', row.id)}>Delete automation</Button>
        </div>}
        {view === 'processes' && <div className="approval-actions">
          <Button onClick={() => void act('process.stop', row.id)}>Stop process</Button>
          <Button onClick={() => void act('process.restart', row.id)}>Restart process</Button>
        </div>}
        {view === 'skills' && typeof row.details.markdown === 'string' && typeof row.details.digest === 'string' &&
          <form className="plan-form" onSubmit={(event) => {
            event.preventDefault()
            void act('skill.install', row.id, String(row.details.digest), String(new FormData(event.currentTarget).get('draft')))
          }}>
            <label>Review proposed skill<textarea name="draft" rows={8} defaultValue={row.details.markdown}/></label>
            <button type="submit">Install reviewed skill</button>
          </form>}
      </details>)}
  </section>
}
const navigation = [
  ['chat', 'Workspace', MessageSquare], ['tasks', 'Task Board', ListChecks],
  ['changes', 'Changes', GitBranch], ['terminal', 'Terminal', TerminalIcon], ['canvas', 'Live Canvas', PanelsTopLeft], ['inbox', 'Human Inbox', Inbox], ['project', 'Project data', BookOpen], ['settings', 'Settings', SettingsIcon],
] as const

function App() {
  const prefs = usePreferences()
  const theme = normalizeTheme(prefs.theme)
  const [scheme, setScheme] = useState(initialScheme)
  const [projects, setProjects] = useState<Project[]>([])
  const [project, setProject] = useState<Project>()
  const [sessions, setSessions] = useState<Session[]>([])
  const [session, setSession] = useState<Session>()
  const [messages, setMessages] = useState<Message[]>([])
  const [events, setEvents] = useState<Activity[]>([])
  const [tasks, setTasks] = useState<Task[]>([])
  const [executions, setExecutions] = useState<Execution[]>([])
  const [settings, setSettings] = useState<Settings>()
  const [page, setPage] = useState<Page>('chat')
  const [text, setText] = useState('')
  const [mode, setMode] = useState<Mode>('auto')
  const [model, setModel] = useState('')
  const [provider, setProvider] = useState('')
  const [permission, setPermission] = useState<Permission>('default')
  const [prompt, setPrompt] = useState<ModePrompt>()
  const [files, setFiles] = useState<Attachment[]>([])
  const [running, setRunning] = useState<string>()
  const [preview, setPreview] = useState('')
  const [notice, setNotice] = useState('')
  const cursor = useRef(0)
  const timeline = useRef<HTMLDivElement>(null)
  const scope = project && session ? { project: project.id, session: session.session_id } : undefined
  const catalog = useModelCatalog(page === 'chat' && project ? provider : '')
  const modelReady = !provider || catalog.models.some((item) => item.id === model)
  const configuredProvider = settings?.providers.find((item) => item.id === settings.provider)?.label

  const report = useCallback((err: unknown) => setNotice(err instanceof Error ? err.message : String(err)), [])
  const refreshSettings = useCallback(async () => setSettings(await mana.settings()), [])
  const selectSession = useCallback((candidate: Session) => {
    cursor.current = 0
    setEvents([])
    setExecutions([])
    setMessages([])
    setFiles([])
    setPrompt(undefined)
    setSession(candidate)
    setPage('chat')
  }, [])
  const chooseProject = useCallback(async (operation: Promise<Project | null>) => {
    try {
      const candidate = await operation
      if (!candidate) return
      const rows = await mana.sessions(candidate.id)
      const current = rows.find((row) => row.status !== 'archived') ?? await mana.createSession(candidate.id)
      setProject(candidate)
      setTasks([])
      setSessions(rows.some((row) => row.session_id === current.session_id) ? rows : [current, ...rows])
      selectSession(current)
      setNotice('')
    } catch (error) { report(error) }
  }, [report, selectSession])
  const newSession = useCallback(async () => {
    if (!project || running) return
    try {
      const candidate = await mana.createSession(project.id)
      setSessions((old) => [candidate, ...old])
      selectSession(candidate)
    } catch (error) { report(error) }
  }, [project, report, running, selectSession])
  useEffect(() => {
    void mana.projects().then(setProjects).catch(report)
  }, [report])
  useEffect(() => {
    if (page !== 'chat' && page !== 'settings') return
    const reload = () => void refreshSettings().catch(report)
    reload()
    window.addEventListener('focus', reload)
    return () => window.removeEventListener('focus', reload)
  }, [page, refreshSettings, report])
  useEffect(() => {
    const apply = () => setScheme(applyTheme(theme))
    apply()
    void mana.setTheme(theme).catch(report)
    appearanceQuery.addEventListener('change', apply)
    return () => appearanceQuery.removeEventListener('change', apply)
  }, [theme, report])
  useEffect(() => mana.menuEvent((action) => {
    if (action === 'open' && !running) void chooseProject(mana.openProject())
    if (action === 'session') void newSession()
    if (action === 'inspector') prefs.set({ right: !prefs.right })
  }), [chooseProject, newSession, prefs, running])

  useEffect(() => {
    if (!project || !session) return
    const current = { project: project.id, session: session.session_id }
    let stopped = false
    let timer: ReturnType<typeof setTimeout>
    let ticks = 0
    const refresh = async () => {
      try {
        const rows = await mana.events(current, cursor.current)
        if (stopped) return
        for (const row of rows) cursor.current = Math.max(cursor.current, row.sequence ?? 0)
        if (rows.length) {
          setEvents((state) => {
            const joined = new Map(state.map((row) => [row.event_id, row]))
            for (const row of rows) if (row.type !== 'activity.omitted') joined.set(row.event_id, row)
            return [...joined.values()].slice(-300)
          })
        }
        if (ticks++ % 5 === 0 || rows.some((row) => /message|completed|finished|cancelled/i.test(row.type))) {
          const [saved, board] = await Promise.all([mana.session(current), mana.tasks(current.project)])
          if (stopped) return
          setMessages(saved.messages)
          setTasks(board)
        }
      } catch (error) {
        if (!stopped) report(error)
      } finally {
        if (!stopped) timer = setTimeout(() => void refresh(), 550)
      }
    }
    void refresh()
    return () => { stopped = true; clearTimeout(timer) }
  }, [project, session, report])

  const showExecutionDetails = prefs.right || page === 'tasks'
  useEffect(() => {
    if (!project || !session || !showExecutionDetails) return
    const current = { project: project.id, session: session.session_id }
    let stopped = false
    let timer: ReturnType<typeof setTimeout>
    const refresh = async () => {
      try {
        const rows = await mana.executions(current)
        if (!stopped) setExecutions(rows)
      } catch (error) {
        if (!stopped) report(error)
      } finally {
        if (!stopped) timer = setTimeout(() => void refresh(), 2500)
      }
    }
    void refresh()
    return () => { stopped = true; clearTimeout(timer) }
  }, [project, session, showExecutionDetails, report])

  useEffect(() => {
    const target = timeline.current
    if (target && target.scrollHeight - target.clientHeight - target.scrollTop < 160) {
      target.scrollTop = target.scrollHeight
    }
  }, [messages, running])
  useEffect(() => {
    if (!project || !session || !running) return
    const target = { project: project.id, session: session.session_id, turn: running }
    let discarded = false
    let timer: ReturnType<typeof setTimeout>
    const refresh = async () => {
      try {
        const value = await mana.preview(target)
        if (!discarded) setPreview(value.text)
      } catch { /* The turn request reports transport failures. */ }
      finally { if (!discarded) timer = setTimeout(() => void refresh(), 350) }
    }
    void refresh()
    return () => { discarded = true; clearTimeout(timer); setPreview('') }
  }, [project, session, running])

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!scope || (!text.trim() && !files.length)) return
    if (running) {
      if (!text.trim()) return
      try {
        await mana.steer({ ...scope, turn: running, instruction: text, request_id: crypto.randomUUID() })
        setText('')
        setNotice('Steering instruction submitted.')
      } catch (error) { report(error) }
      return
    }
    if (!modelReady) return
    const turn = crypto.randomUUID()
    setRunning(turn)
    setNotice('')
    setText('')
    setFiles([])
    try {
      const result = await mana.start({ ...scope, turn, text, mode, model, provider, permission, attachments: files.map((file) => file.id) })
      if (result.next_prompt) setPrompt(result.next_prompt)
      if (result.error) setNotice(result.answer || result.error)
      const saved = await mana.session(scope)
      setMessages(saved.messages)
      if (result.answer && !saved.messages.some((item) => item.role === 'assistant' && item.turn_id === turn)) {
        setMessages((old) => [...old, { role: 'assistant', content: result.answer, turn_id: turn, message_id: turn }])
      }
    } catch (error) {
      report(error)
    } finally { setRunning(undefined) }
  }
  const respond = async (operation: 'approve' | 'deny' | 'answer', answers: Record<string, string> = {}) => {
    if (!prompt || !scope) return
    try {
      const result = await mana.respond({ ...scope, request: prompt.inbox_id, task: prompt.task_id,
        digest: prompt.digest, operation, answers })
      if (!result.dismissed) setPrompt(undefined)
    } catch (error) { report(error) }
  }
  const addAttachment = async () => {
    if (!scope) return
    try {
      const file = await mana.attach(scope)
      if (file) setFiles((old) => [...old, file].slice(0, 10))
    } catch (error) { report(error) }
  }
  const approve = (item: Activity, approved: boolean) => {
    const kind = approvalKind(item)
    const request = item.metadata?.inbox_item_id ?? item.metadata?.approval_request_id ?? item.metadata?.permission_request_id
    if (!scope || !kind || typeof request !== 'string') return
    void mana.approve({ ...scope, request, approve: approved, kind }).catch(report)
  }
  const resize = (side: 'width' | 'inspectorWidth', initial: number, start: number) => {
    const move = (event: PointerEvent) => {
      const width = initial + (event.clientX - start) * (side === 'width' ? 1 : -1)
      prefs.set({ [side]: Math.max(190, Math.min(460, width)) })
    }
    addEventListener('pointermove', move)
    addEventListener('pointerup', () => removeEventListener('pointermove', move), { once: true })
  }

  const logs = events.filter((event) => event.type.startsWith('command.') || event.metadata?.display_argv)
  const executionByTask = new Map(executions.map((execution) => [execution.id, execution]))
  return <div className="app">
    <header className="top">
      <div className="top-left">
        <Button label="Toggle project sidebar" className="icon" onClick={() => prefs.set({ left: !prefs.left })}><PanelLeft size={18} /></Button>
        <span className="brand"><img src={appIcon} alt="" />Mana-Agent</span>
        {project && <span className="project-crumb">{project.name}</span>}
      </div>
      <div className="top-right">
        <Button label="Open project" className="icon" disabled={!!running} onClick={() => void chooseProject(mana.openProject())}><FolderOpen size={18} /></Button>
        <Button label="Toggle execution inspector" className="icon" onClick={() => prefs.set({ right: !prefs.right })}><PanelRight size={18} /></Button>
      </div>
    </header>
    {notice && <div className="notice" role="status"><span>{notice}</span><Button className="icon" label="Dismiss status" onClick={() => setNotice('')}><X size={16} /></Button></div>}
    {!project ? <Welcome projects={projects} onOpen={() => void chooseProject(mana.openProject())}
      onCreate={() => void chooseProject(mana.newProject())} onClone={(url) => void chooseProject(mana.cloneProject(url))}
      onRecent={(id) => void chooseProject(mana.recentProject(id))} />
      : <div className="workspace">
        {prefs.left && <aside className="sidebar" style={{ width: prefs.width }}>
          <nav>{navigation.map(([id, label, Icon]) => <Button key={id} className={page === id ? 'selected' : ''}
            current={page === id ? 'page' : undefined} onClick={() => setPage(id)}><Icon size={17} />{label}</Button>)}</nav>
          <div className="sidebar-section"><h2>Sessions</h2><Button label="New session" className="icon" disabled={!!running}
            onClick={() => void newSession()}><Plus size={16} /></Button></div>
          <div className="session-list">{sessions.map((item) => <Button key={item.session_id}
            className={item.session_id === session?.session_id ? 'selected' : ''} current={item.session_id === session?.session_id} disabled={!!running}
            onClick={() => selectSession(item)}><Clock size={14} />{item.title}</Button>)}</div>
          <div className="resize-grip right" onPointerDown={(event) => resize('width', prefs.width, event.clientX)} />
        </aside>}
        <main className="work-area">
          {page === 'chat' && <>
            <div className="timeline" ref={timeline}>
              {messages.length === 0 && <div className="chat-start"><MessageSquare size={28} /><h2>What are we working on?</h2></div>}
              {messages.map((message) => <article className={'message ' + message.role} key={message.message_id}>
                <strong>{message.role === 'user' ? 'You' : 'Mana-Agent'}</strong>
                <div>{message.content}</div>
                {message.attachments?.map((file) => <small key={file.attachment_id}><Paperclip size={12} />{file.filename}</small>)}
              </article>)}
              {running && preview && <article className="message assistant"><strong>Mana-Agent</strong><div>{preview}</div></article>}
              {running && <p className="run-status" data-tone="progress"><ActivityIcon size={15} />Run in progress</p>}
              {prompt && <PlanPrompt key={prompt.inbox_id} prompt={prompt} respond={(op, args) => void respond(op, args)} />}
              <ActivityPanel title="Activity" events={events.filter((event) => event.category !== 'coding')} approve={approve} />
              <ActivityPanel title="Coding activity" events={events.filter((event) => event.category === 'coding')} approve={approve} />
            </div>
            <form className="composer" onSubmit={(event) => void submit(event)}>
              {files.length > 0 && <div className="attachments">{files.map((file) => <Button key={file.id}
                onClick={() => setFiles((old) => old.filter((item) => item.id !== file.id))}>{file.name}<X size={13} /></Button>)}</div>}
              <textarea value={text} aria-label={running ? 'Steer execution' : 'Message'}
                placeholder={running ? 'Steer the current run…' : 'Ask Mana-Agent about this project…'}
                onChange={(event) => setText(event.target.value)}
                onKeyDown={(event) => { if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') event.currentTarget.form?.requestSubmit() }} />
              <div className="composer-actions">
                <Button label="Add attachment" className="icon" disabled={!!running || !session || files.length >= 10}
                  onClick={() => void addAttachment()}><Paperclip size={17} /></Button>
                <select aria-label="Execution mode" value={mode} disabled={!!running} onChange={(event) => setMode(event.target.value as Mode)}>
                  <option value="auto">Auto</option><option value="debug">Debug</option><option value="plan">Plan</option>
                </select>
                <select aria-label="Model provider" value={provider} disabled={!!running} onChange={(event) => {
                  setProvider(event.target.value)
                  setModel('')
                  catalog.refresh()
                }}>
                  <option value="">Use shared configuration{!provider && settings?.model ? ` · ${configuredProvider} / ${settings.model}` : ''}</option>
                  {settings?.providers.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
                </select>
                {provider && <ModelSelect label="Model" value={model} select={setModel} models={catalog.models}
                  placeholder={catalog.loading ? 'Fetching models…' : 'Select a model'}
                  disabled={!!running || !catalog.models.length} />}
                {provider && <Button disabled={!!running || catalog.loading} onClick={catalog.refresh}>Refresh models</Button>}
                <select aria-label="Execution permission" value={permission} disabled={!!running}
                  onChange={(event) => setPermission(event.target.value as Permission)}>
                  <option value="default">Ask for approval</option><option value="auto_approve_safe">Auto-approve safe actions</option>
                  <option value="full_access">Full access</option>
                </select>
                <span className="spacer" />
                {running && scope && <Button className="icon" label="Cancel execution"
                  onClick={() => void mana.cancel({ ...scope, turn: running }).catch(report)}><CircleStop size={20} /></Button>}
                <button className="primary icon" type="submit" aria-label={running ? 'Send steering' : 'Send message'}
                  disabled={!session || (!text.trim() && !files.length) || (!running && !modelReady)}><ArrowUp size={19} /></button>
              </div>
              {provider && !catalog.loading && (catalog.error || !catalog.models.length) &&
                <div className="change-actions catalog-status" role="status">
                  <span>{catalog.error || 'No compatible models discovered.'}</span>
                  <Button onClick={() => setPage('settings')}>Open Settings</Button>
                </div>}
            </form>
          </>}
          {page === 'tasks' && <section className="page"><div className="page-title"><h2>Task Board</h2></div>
            <TaskList tasks={tasks} executions={executionByTask}
              onPause={scope && ((task) => { void mana.pause({ ...scope, task }).catch(report) })}
              onResume={scope && ((task) => { void mana.resume({ ...scope, task }).catch(report) })} />
          </section>}
          {page === 'changes' && <ChangedFiles key={project.id} project={project} scheme={scheme} />}
          {page === 'terminal' && <section className="page"><div className="page-title"><h2>Command history</h2>
            <Button onClick={() => void mana.nativeTerminal(project.id).catch(report)}><TerminalIcon size={16} />Open shell</Button></div>
            <Suspense fallback={<p>Loading command history…</p>}><Terminal scheme={scheme} text={logs.length ?
              logs.map((item) => [item.title ?? item.type, item.metadata?.display_argv, item.metadata?.cwd,
                item.metadata?.exit_code !== undefined ? `Exit ${item.metadata.exit_code}` : '',
                item.duration_ms ? `${item.duration_ms} ms` : '', item.summary ?? item.message].filter(Boolean).join('  ')).join('\n\n')
              : 'Command activity from this session will appear here.'} /></Suspense>
            {scope && logs.filter((item) => item.operation_id && item.attempt_id && item.metadata?.streams)
              .slice(-15).map((item) => <details key={item.event_id}><summary>{item.title || item.type}</summary>
                <CommandOutput event={item} scope={scope} scheme={scheme} /></details>)}
          </section>}
          {page === 'canvas' && scope && <Suspense fallback={<p>Opening Live Canvas…</p>}><LiveCanvas key={scope.session} scope={scope} /></Suspense>}
          {page === 'inbox' && scope && <InboxPage key={scope.session} scope={scope} />}
          {page === 'project' && <ProjectData project={project} />}
          {page === 'settings' && <SettingsPage settings={settings} theme={theme} setTheme={(theme) => prefs.set({ theme })} refresh={refreshSettings} scope={scope} />}
        </main>
        {prefs.right && <aside className="inspector" style={{ width: prefs.inspectorWidth }}>
          <div className="resize-grip left" onPointerDown={(event) => resize('inspectorWidth', prefs.inspectorWidth, event.clientX)} />
          <div className="sidebar-section"><h2>Execution inspector</h2><Button className="icon" label="Close execution inspector"
            onClick={() => prefs.set({ right: false })}><X size={16} /></Button></div>
          <p className="inspector-status" data-tone={running ? 'progress' : undefined}><ActivityIcon size={15} />{running ? 'Running' : 'Ready'}</p>
          <ExecutionSummary executions={executions} events={events} tasks={tasks}
            onActivity={() => setPage('chat')} onInbox={() => setPage('inbox')} />
          <TaskList tasks={tasks.slice(0, 12)} executions={executionByTask} compact />
        </aside>}
      </div>}
  </div>
}

createRoot(document.getElementById('root')!).render(<App />)
