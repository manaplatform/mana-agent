import { Fragment, lazy, Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import {
  BookOpen, Inbox, PanelsTopLeft, Activity as ActivityIcon, ArrowRight, ArrowUp, CircleStop, Clock, FolderGit2, FolderOpen,
  GitBranch, ListChecks, MessageSquare, MoreHorizontal, PanelLeft, PanelRight, Paperclip, Plus, Settings as SettingsIcon, Trash2,
  Terminal as TerminalIcon, X,
} from 'lucide-react'
import type {
  Activity, Approval, Attachment, DesktopAPI, Execution, ExecutionScope, InboxCard, InboxOperation, Message, Mode, ModePrompt, Permission, Project, ProjectOperation, ProjectView, ProjectViewRow, Session, SessionScope, Settings, Task, Theme,
} from '../contracts'
import { appIconFiles } from '../branding'
import welcomeLogo from '../../../../logo.png'
import './styles.css'
import { Button as ShadcnButton } from './components/ui/button'
import { ModelSelect, useModelCatalog } from './model-selector'
import { DiscardSettingsDialog, SettingsPage } from './settings'
import { defaultSection, useSettingsRoute } from './settings/navigation'
import { errorMessage } from './settings/controls'
import { appearanceQuery, applyTheme, normalizeTheme, preferencesKey, type ColorScheme } from './theme'

declare global { interface Window { mana: DesktopAPI } }
const mana = window.mana
const Diff = lazy(() => import('./Diff'))
const Terminal = lazy(() => import('./Terminal'))
const LiveCanvas = lazy(() => import('./Canvas'))

type Page = 'chat' | 'tasks' | 'changes' | 'terminal' | 'canvas' | 'inbox' | 'project'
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
  return <section className="activity-group" aria-label={title}>
    <h3><ActivityIcon size={16} />{title}</h3>
    {visibleOperationRows(events).slice(-35).map((event) => {
      const pending = approvalKind(event)
      const detail = event.summary || event.message
      const seconds = Math.floor((event.duration_ms ?? 0) / 1000)
      const repeatsTitle = event.metadata?.provenance === 'native_tool_runner' && detail === event.title
      return <details key={event.event_id}>
        <summary><span>{event.title || event.type}</span>
          <small data-tone={statusTone(event.status)}>
            {event.status ?? ''}{seconds >= 1 ? ` · ${seconds}s` : ''}
          </small>
        </summary>
        {detail && !repeatsTitle ? <p>{detail}</p> : null}
        {pending && <div className="approval-actions">
          <Button onClick={() => approve(event, false)}>Deny</Button>
          <Button className="primary" onClick={() => approve(event, true)}>Approve</Button>
        </div>}
      </details>
    })}
  </section>
}

function ActivityPanels({ events, approve }: {
  events: Activity[]; approve: (event: Activity, approved: boolean) => void
}) {
  return <>
    <ActivityPanel title="Activity" events={events.filter((event) => event.category !== 'coding')} approve={approve} />
    <ActivityPanel title="Coding activity" events={events.filter((event) => event.category === 'coding')} approve={approve} />
  </>
}

function groupActivity(messages: Message[], events: Activity[]) {
  const anchors = new Map<string, Message>()
  for (const message of messages) {
    const anchor = anchors.get(message.turn_id)
    if (message.turn_id && (!anchor || (anchor.role !== 'user' && message.role === 'user'))) {
      anchors.set(message.turn_id, message)
    }
  }

  const eventsByMessage = new Map<Message, Activity[]>()
  const sessionEvents: Activity[] = []
  for (const event of events) {
    const anchor = anchors.get(event.turn_id || '') ?? anchors.get(event.execution_id)
    if (!anchor) {
      sessionEvents.push(event)
      continue
    }
    const group = eventsByMessage.get(anchor)
    if (group) group.push(event)
    else eventsByMessage.set(anchor, [event])
  }
  return { eventsByMessage, sessionEvents }
}

function ChatTranscript({ messages, eventsByMessage, approve }: {
  messages: Message[]; eventsByMessage: Map<Message, Activity[]>; approve: (event: Activity, approved: boolean) => void
}) {
  return <>
    {messages.length === 0 && <div className="chat-start"><MessageSquare size={28} /><h2>What are we working on?</h2></div>}
    {messages.map((message) => {
      const group = eventsByMessage.get(message)
      const activity = group && <ActivityPanels events={group} approve={approve} />
      return <Fragment key={message.message_id}>
        {message.role !== 'user' && activity}
        <article className={'message ' + message.role}>
          <strong>{message.role === 'user' ? 'You' : 'Mana-Agent'}</strong>
          <div>{message.content}</div>
          {message.attachments?.map((file) => <small key={file.attachment_id}><Paperclip size={12} />{file.filename}</small>)}
        </article>
        {message.role === 'user' && activity}
      </Fragment>
    })}
  </>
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

type ChatState = {
  text: string; files: Attachment[]; replies: Message[]; prompt?: ModePrompt; notice?: string
}
type ActiveRun = { scope: ExecutionScope; project: Project; session: Session; message: Message; started: number }

function describeRun(event?: Activity) {
  if (!event) return 'Submitting'
  if (event.type === 'model.started' && event.status === 'running') {
    const model = event.metadata?.model
    if (event.metadata?.model_slot?.toString().startsWith('coding-') || event.title === 'Waiting for coding model') {
      return 'Waiting for Coding provider'
    }
    return typeof model === 'string' && model ? `Waiting for ${model}` : 'Waiting for the model'
  }
  return event.title ?? 'Working'
}

function isRunActivity(row: Activity) {
  if (row.metadata?.provenance === 'native_tool_runner' && row.type.startsWith('tool.')) return true
  return row.type.startsWith('model.') && row.type !== 'model.stream'
    || /^(agent.routing|coding.progress|approval\.|file.edit|verification\.|test\.|turn\.|task.waiting|tool\.(?:started|completed|failed)|command\.started)/.test(row.type)
      && row.title !== 'Repository evidence saved'
}

function visibleOperationRows(events: Activity[]) {
  const rows = new Map<string, Activity>()
  for (const event of events) {
    const isTool = event.metadata?.provenance === 'native_tool_runner'
      && /^tool\.(requested|started|completed|failed|cancelled|interrupted|waiting)$/.test(event.type)
    const isModel = /^model\.(started|completed|failed|metadata)$/.test(event.type)
    const isReview = event.type === 'coding.progress' && typeof event.metadata?.review_id === 'string'
    const key = event.operation_id && (isTool || isModel || isReview)
      ? `${event.attempt_id ?? ''}:${event.operation_attempt_id ?? ''}:${event.operation_id}`
      : event.event_id
    const previous = rows.get(key)
    rows.set(key, previous ? {
      ...previous, ...event, event_id: previous.event_id,
      started_at: previous.started_at ?? event.started_at, metadata: { ...previous.metadata, ...event.metadata },
    } : event)
  }
  return [...rows.values()]
}

function updateActivity(state: Activity[], rows: Activity[]) {
  const joined = new Map(state.map((row) => [activityKey(row), row]))
  for (const row of rows) if (row.type !== 'activity.omitted') joined.set(activityKey(row), row)
  return [...joined.values()].sort((left, right) => (left.sequence ?? 0) - (right.sequence ?? 0)).slice(-300)
}
const emptyChat: ChatState = { text: '', files: [], replies: [] }
const chatKey = (scope: SessionScope) => `${scope.project}:${scope.session}`
const activityKey = (row: Activity) => row.operation_id && (row.type === 'agent.routing' || row.type === 'model.metadata')
  ? `${row.type}:${row.operation_id}` : row.event_id

function mergeTurnMessages(saved: Message[], local: Message[]) {
  const messages = [...saved]
  for (const message of local) {
    if (saved.some((item) => item.turn_id === message.turn_id && item.role === message.role)) continue
    const anchor = messages.findIndex((item) => item.turn_id === message.turn_id)
    const index = anchor < 0 ? messages.length : anchor + (message.role === 'assistant' ? 1 : 0)
    messages.splice(index, 0, message)
  }
  return messages
}

function App() {
  const prefs = usePreferences()
  const theme = normalizeTheme(prefs.theme)
  const [scheme, setScheme] = useState(initialScheme)
  const appIcon = './' + appIconFiles[scheme]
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
  const [providerError, setProviderError] = useState<string>()
  const { section: settingsSection, navigate: navigateSettings, exit: exitSettings, setDirty, confirmation,
    resolveConfirmation } = useSettingsRoute()
  const returnFocus = useRef<HTMLElement | null>(null)
  const settingsOpen = !!settingsSection
  const openSettings = (section = defaultSection) => {
    returnFocus.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
    navigateSettings(section)
  }
  useLayoutEffect(() => {
    if (!settingsOpen && returnFocus.current) {
      returnFocus.current.focus()
      returnFocus.current = null
    }
  }, [settingsOpen])
  const [chats, setChats] = useState<Record<string, ChatState>>({})
  const [mode, setMode] = useState<Mode>('auto')
  const [model, setModel] = useState('')
  const [provider, setProvider] = useState('')
  const [permission, setPermission] = useState<Permission>('default')
  const [activeRuns, setActiveRuns] = useState<ActiveRun[]>([])
  const runRef = useRef(new Map<string, ActiveRun>())
  const [runPhases, setRunPhases] = useState<Record<string, Activity>>({})
  const [preview, setPreview] = useState<{ turn: string; text: string }>()
  const cancelRequests = useRef(new Set<string>())
  const [cancelState, setCancelState] = useState<Record<string, { pending?: boolean; error?: string }>>({})
  const [now, setNow] = useState(Date.now)
  const [navigating, setNavigating] = useState(false)
  const navigationPending = useRef(false)
  const [notice, setNotice] = useState('')
  const timeline = useRef<HTMLDivElement>(null)
  const timelineAtBottom = useRef(true)
  const projectId = project?.id
  const sessionId = session?.session_id
  const scope = projectId && sessionId ? { project: projectId, session: sessionId } : undefined
  const key = scope && chatKey(scope)
  const chat = (key && chats[key]) || emptyChat
  const { text, files, prompt } = chat
  const activeRun = activeRuns.find((run) => chatKey(run.scope) === key)
  const running = activeRun?.scope.turn
  const cancelling = !!(running && cancelState[running]?.pending)
  const hasActiveRuns = activeRuns.length > 0
  const visibleNotice = notice || chat.notice
  const catalog = useModelCatalog(page === 'chat' && project && !settingsOpen ? provider : '')
  const modelReady = !provider || catalog.models.some((item) => item.id === model)
  const configuredProvider = settings?.providers.find((item) => item.id === settings.provider)?.label

  const report = useCallback((err: unknown) => setNotice(err instanceof Error ? err.message : String(err)), [])
  const updateChat = useCallback((target: SessionScope, update: (state: ChatState) => ChatState) => {
    const targetKey = chatKey(target)
    setChats((all) => {
      const state = all[targetKey] || emptyChat
      const updated = update(state)
      return updated === state ? all : { ...all, [targetKey]: updated }
    })
  }, [])
  useEffect(() => { void mana.setSettingsVisible(settingsOpen).catch(report) }, [settingsOpen, report])
  const refreshSettings = useCallback(async () => {
    setProviderError(undefined)
    try { setSettings(await mana.settings()) }
    catch (error) { setProviderError(errorMessage(error)); throw error }
  }, [])
  const selectSession = useCallback((candidate?: Session) => {
    timelineAtBottom.current = true
    setEvents([])
    setExecutions([])
    setMessages([])
    setSession(candidate)
    setPage('chat')
  }, [])
  const navigate = useCallback(async (operation: () => Promise<void>) => {
    if (navigationPending.current) return
    navigationPending.current = true
    setNavigating(true)
    try {
      await operation()
    } catch (error) { report(error) }
    finally {
      navigationPending.current = false
      setNavigating(false)
    }
  }, [report])
  const chooseProject = useCallback((operation: () => Promise<Project | null>, preferred?: Session) =>
    navigate(async () => {
      const candidate = await operation()
      if (!candidate) return
      if (candidate.id === projectId && sessionId) {
        setSessions(await mana.sessions(candidate.id))
        return
      }
      setProject(candidate)
      setTasks([])
      setSessions(preferred ? [preferred] : [])
      selectSession(preferred)
      setNotice('')
      const rows = await mana.sessions(candidate.id)
      const current = preferred ?? rows.find((row) => row.status !== 'archived') ?? await mana.createSession(candidate.id)
      setSessions(rows.some((row) => row.session_id === current.session_id) ? rows : [current, ...rows])
      if (!preferred) selectSession(current)
    }), [navigate, projectId, selectSession, sessionId])
  const newSession = useCallback(() => {
    if (!projectId) return
    return navigate(async () => {
      const candidate = await mana.createSession(projectId)
      setSessions((old) => [candidate, ...old])
      selectSession(candidate)
    })
  }, [navigate, projectId, selectSession])
  useEffect(() => {
    void mana.projects().then(setProjects).catch(report)
  }, [report])
  useEffect(() => {
    if (page !== 'chat' && !settingsOpen) return
    const reload = () => void refreshSettings().catch((error) => { if (!settingsOpen) report(error) })
    reload()
    window.addEventListener('focus', reload)
    return () => window.removeEventListener('focus', reload)
  }, [page, settingsOpen, refreshSettings, report])
  useEffect(() => {
    const apply = () => setScheme(applyTheme(theme))
    apply()
    void mana.setTheme(theme).catch(report)
    appearanceQuery.addEventListener('change', apply)
    return () => appearanceQuery.removeEventListener('change', apply)
  }, [theme, report])
  useEffect(() => {
    document.querySelector('link[rel="icon"]')?.setAttribute('href', appIcon)
  }, [appIcon])
  useEffect(() => mana.menuEvent((action) => {
    if (action === 'open') exitSettings(() => void chooseProject(() => mana.openProject()))
    if (action === 'session' && projectId) exitSettings(() => void newSession())
    if (action === 'inspector') prefs.set({ right: !prefs.right })
  }), [chooseProject, exitSettings, newSession, prefs, projectId])

  useEffect(() => {
    if (!hasActiveRuns) return
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [hasActiveRuns])

  const updateRunPhase = useCallback((target: SessionScope, row: Activity) => {
    if (!isRunActivity(row)) return
    if (row.metadata?.review_id && (row.type.startsWith('model.') || row.metadata.blocking === false)) return
    const active = runRef.current.get(chatKey(target))
    if (!active || (row.turn_id !== active.scope.turn && row.execution_id !== active.scope.turn)) return
    setRunPhases((all) => {
      const previous = all[active.scope.turn]
      return (previous?.sequence ?? 0) > (row.sequence ?? 0) ? all : { ...all, [active.scope.turn]: row }
    })
  }, [])

  useEffect(() => mana.onActivity((row) => {
    if (row.type === 'agent.session_title' && row.repository_id === projectId && row.title) {
      const title = row.title
      setSessions((rows) => rows.map((item) => item.session_id === row.conversation_id ? { ...item, title } : item))
      setSession((item) => item?.session_id === row.conversation_id ? { ...item, title } : item)
    }
    updateRunPhase({ project: row.repository_id, session: row.conversation_id }, row)
  }), [projectId, updateRunPhase])

  useEffect(() => {
    if (!projectId || !sessionId) return
    const current = { project: projectId, session: sessionId }
    let stopped = false
    let timer: ReturnType<typeof setTimeout>
    let cursor = 0
    const receive = mana.onActivity((row) => {
      if (row.repository_id === projectId && row.conversation_id === sessionId && row.type !== 'agent.session_title') {
        setEvents((state) => updateActivity(state, [row]))
      }
    })
    const refresh = async () => {
      try {
        await mana.watchSession(current)
        if (stopped) return
        let more = true
        while (more && !stopped) {
          const rows = await mana.events(current, cursor)
          if (stopped) return
          const next = Math.max(cursor, ...rows.map((row) => row.sequence ?? 0))
          more = rows.length >= 100 && cursor > 0 && next > cursor
          cursor = next
          if (rows.length) {
            for (const row of rows) updateRunPhase(current, row)
            setEvents((state) => updateActivity(state, rows.filter((row) => row.type !== 'agent.session_title')))
          }
        }
      } catch (error) {
        if (!stopped) report(error)
      } finally {
        if (!stopped) timer = setTimeout(() => void refresh(), 2500)
      }
    }
    void refresh()
    return () => { stopped = true; clearTimeout(timer); receive() }
  }, [projectId, sessionId, report, updateRunPhase])

  useEffect(() => {
    if (!projectId || !sessionId) return
    const current = { project: projectId, session: sessionId }
    let stopped = false
    let timer: ReturnType<typeof setTimeout>
    const refresh = async () => {
      try {
        const saved = await mana.session(current)
        if (stopped) return
        setMessages(saved.messages)
        setSession((current) => current?.session_id === saved.session.session_id && current.title !== saved.session.title
          ? saved.session : current)
        setSessions((rows) => rows.map((row) => row.session_id === saved.session.session_id && row.title !== saved.session.title
          ? saved.session : row))
        updateChat(current, (state) => {
          const replies = state.replies.filter((message) => !saved.messages.some(
            (item) => item.turn_id === message.turn_id && item.role === message.role))
          return replies.length === state.replies.length ? state : { ...state, replies }
        })
      } catch (error) {
        if (!stopped) report(error)
      } finally {
        if (!stopped) timer = setTimeout(() => void refresh(), 2500)
      }
    }
    void refresh()
    return () => { stopped = true; clearTimeout(timer) }
  }, [projectId, sessionId, report, updateChat])

  const showExecutionDetails = prefs.right || page === 'tasks'
  useEffect(() => {
    if (!projectId || !showExecutionDetails) return
    let stopped = false
    let timer: ReturnType<typeof setTimeout>
    const refresh = async () => {
      try {
        const board = await mana.tasks(projectId)
        if (!stopped) setTasks(board)
      } catch (error) {
        if (!stopped) report(error)
      } finally {
        if (!stopped) timer = setTimeout(() => void refresh(), 2500)
      }
    }
    void refresh()
    return () => { stopped = true; clearTimeout(timer) }
  }, [projectId, showExecutionDetails, report])

  useEffect(() => {
    if (!projectId || !sessionId || !showExecutionDetails) return
    const current = { project: projectId, session: sessionId }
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
  }, [projectId, sessionId, showExecutionDetails, report])

  useLayoutEffect(() => {
    const target = timeline.current
    if (target && timelineAtBottom.current) {
      target.scrollTop = target.scrollHeight
    }
  }, [messages, running, events, preview])
  useEffect(() => {
    if (!projectId || !sessionId || !running) return
    const target = { project: projectId, session: sessionId, turn: running }
    let discarded = false
    let timer: ReturnType<typeof setTimeout>
    const refresh = async () => {
      try {
        const value = await mana.preview(target)
        if (!discarded) setPreview({ turn: target.turn, text: value.text })
      } catch { /* The turn request reports transport failures. */ }
      finally { if (!discarded) timer = setTimeout(() => void refresh(), 350) }
    }
    void refresh()
    return () => { discarded = true; clearTimeout(timer) }
  }, [projectId, sessionId, running])

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!scope || !key || !project || !session || navigationPending.current || (!text.trim() && !files.length)) return
    const pending = runRef.current.get(key)
    if (pending) {
      if (!text.trim()) return
      try {
        await mana.steer({ ...pending.scope, instruction: text, request_id: crypto.randomUUID() })
        updateChat(scope, (state) => ({ ...state, text: state.text === text ? '' : state.text,
          notice: 'Steering instruction submitted.' }))
      } catch (error) { updateChat(scope, (state) => ({ ...state, notice: errorMessage(error) })) }
      return
    }
    if (!modelReady) return
    const turn = crypto.randomUUID()
    const message: Message = { message_id: `msg_${turn}`, role: 'user', content: text, turn_id: turn,
      attachments: files.map((file) => ({ attachment_id: file.id, filename: file.name })) }
    const run = { scope: { ...scope, turn }, message, project, session, started: Date.now() }
    runRef.current.set(key, run)
    setNow(run.started)
    setActiveRuns((runs) => [...runs, run])
    setNotice('')
    updateChat(scope, (state) => ({ ...state, text: '', files: [], notice: undefined }))
    try {
      const result = await mana.start({ ...run.scope, text, mode, model, provider, permission, attachments: files.map((file) => file.id) })
      updateChat(scope, (state) => ({ ...state,
        prompt: result.next_prompt ?? state.prompt,
        notice: result.error ? result.answer || result.error : state.notice,
        replies: result.answer ? [...state.replies, message,
          { role: 'assistant', content: result.answer, turn_id: turn, message_id: turn }] : state.replies,
      }))
    } catch (error) {
      updateChat(scope, (state) => ({ ...state, notice: errorMessage(error),
        text: state.text || text, files: state.files.length ? state.files : files }))
    } finally {
      runRef.current.delete(key)
      setActiveRuns((runs) => runs.filter((item) => item.scope.turn !== turn))
      setPreview((value) => value?.turn === turn ? undefined : value)
      setRunPhases(({ [turn]: _finished, ...other }) => other)
      setCancelState(({ [turn]: _finished, ...other }) => other)
    }
  }
  const returnToRun = (run: ActiveRun) => exitSettings(() => {
    if (navigationPending.current) return
    if (projectId !== run.scope.project) void chooseProject(() => mana.recentProject(run.project.id), run.session)
    else if (sessionId !== run.scope.session) selectSession(run.session)
    else setPage('chat')
  })
  const cancelRun = async (target: ExecutionScope) => {
    if (cancelRequests.current.has(target.turn)) return
    cancelRequests.current.add(target.turn)
    setCancelState((all) => ({ ...all, [target.turn]: { pending: true } }))
    let error: string | undefined
    try {
      const result = await mana.cancel(target)
      if (!result.cancelled) error = 'Cancellation was not accepted. The run is still active.'
    } catch (cause) { error = errorMessage(cause) }
    finally {
      cancelRequests.current.delete(target.turn)
      if (runRef.current.get(chatKey(target))?.scope.turn === target.turn) {
        setCancelState((all) => ({ ...all, [target.turn]: { error } }))
      }
    }
  }
  const deleteSession = (target: Session) => {
    if (!projectId) return
    const owner = { project: projectId, session: target.session_id }
    void navigate(async () => {
      if (!(await mana.deleteSession(owner)).deleted) return
      const remaining = sessions.filter((item) => item.session_id !== target.session_id)
      setSessions(remaining)
      setChats(({ [chatKey(owner)]: _removed, ...other }) => other)
      if (sessionId === target.session_id) {
        selectSession(remaining.find((item) => item.status !== 'archived'))
      }
    })
  }
  const respond = async (operation: 'approve' | 'deny' | 'answer', answers: Record<string, string> = {}) => {
    if (!prompt || !scope) return
    try {
      const result = await mana.respond({ ...scope, request: prompt.inbox_id, task: prompt.task_id,
        digest: prompt.digest, operation, answers })
      if (!result.dismissed) updateChat(scope, (state) => state.prompt?.inbox_id === prompt.inbox_id
        ? { ...state, prompt: undefined } : state)
    } catch (error) { updateChat(scope, (state) => ({ ...state, notice: errorMessage(error) })) }
  }
  const addAttachment = async () => {
    if (!scope) return
    try {
      const file = await mana.attach(scope)
      if (file) updateChat(scope, (state) => ({ ...state, files: [...state.files, file].slice(0, 10) }))
    } catch (error) { updateChat(scope, (state) => ({ ...state, notice: errorMessage(error) })) }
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
  const localMessages = running && activeRun ? [...chat.replies, activeRun.message] : chat.replies
  const transcript = localMessages.length ? mergeTurnMessages(messages, localMessages) : messages
  const { eventsByMessage, sessionEvents } = groupActivity(transcript, events)
  const hasReply = running && messages.some((message) => message.role === 'assistant' && message.turn_id === running)
  return <div className="app">
    {hasActiveRuns && <div className="run-list" aria-label="Active runs">
      {activeRuns.map((run) => {
        const cancel = cancelState[run.scope.turn]
        const phase = runPhases[run.scope.turn]
        const modelProvider = phase?.type.startsWith('model.') && phase.metadata?.provider
        const phaseStarted = Date.parse(String(phase?.metadata?.started_at ?? phase?.started_at ?? ''))
        const title = projectId === run.scope.project
          ? sessions.find((item) => item.session_id === run.scope.session)?.title ?? run.session.title
          : run.session.title
        return <div className="notice run-banner" key={run.scope.turn}>
          <span role="status" data-tone="progress"><ActivityIcon size={15} />
            <span>Run in progress · {run.project.name}</span>
            <span>{title}</span>
            <span>{describeRun(phase)}</span>
            {typeof modelProvider === 'string' && <small>{modelProvider}</small>}
            <time>{Math.max(0, Math.floor((now - (phaseStarted || run.started)) / 1000))}s</time>
          </span>
          {cancel?.error && <span role="alert">{cancel.error}</span>}
          <div>
            <Button disabled={navigating} onClick={() => returnToRun(run)}>Return to run</Button>
            <Button disabled={cancel?.pending} onClick={() => void cancelRun(run.scope)}>{cancel?.pending ? 'Cancelling…' : 'Cancel run'}</Button>
          </div>
        </div>
      })}
    </div>}
    <div className="app-workspace" hidden={settingsOpen}>
    <header className="top">
      <div className="top-left">
        <Button label="Toggle project sidebar" className="icon" onClick={() => prefs.set({ left: !prefs.left })}><PanelLeft size={18} /></Button>
        <span className="brand"><img className="app-icon" src={appIcon} alt="" />Mana-Agent</span>
        {project && <span className="project-crumb">{project.name}</span>}
        {page === 'chat' && session && <span className="chat-title">{session.title}</span>}
      </div>
      <div className="top-right">
        {(!project || !prefs.left) && <Button label="Settings" className="icon" onClick={() => openSettings()}>
          <SettingsIcon size={17} />
        </Button>}
        <Button label="Open project" className="icon" disabled={navigating} onClick={() => void chooseProject(() => mana.openProject())}><FolderOpen size={18} /></Button>
        <Button label="Toggle execution inspector" className="icon" onClick={() => prefs.set({ right: !prefs.right })}><PanelRight size={18} /></Button>
      </div>
    </header>
    {visibleNotice && <div className="notice" role="status"><span>{visibleNotice}</span><Button className="icon" label="Dismiss status" onClick={() => {
      if (notice) setNotice('')
      else if (scope) updateChat(scope, (state) => ({ ...state, notice: undefined }))
    }}><X size={16} /></Button></div>}
    {!project ? <Welcome projects={projects} onOpen={() => void chooseProject(() => mana.openProject())}
      onCreate={() => void chooseProject(() => mana.newProject())} onClone={(url) => void chooseProject(() => mana.cloneProject(url))}
      onRecent={(id) => void chooseProject(() => mana.recentProject(id))} />
      : <div className="workspace">
        {prefs.left && <aside className="sidebar" style={{ width: prefs.width }}>
          <nav>{navigation.map(([id, label, Icon]) => <Button key={id} className={page === id ? 'selected' : ''}
            current={page === id ? 'page' : undefined} onClick={() => id === 'settings' ? openSettings() : setPage(id)}>
            <Icon size={17} />{label}</Button>)}</nav>
          <div className="sidebar-section"><h2>Sessions</h2><Button label="New session" className="icon" disabled={navigating}
            onClick={() => void newSession()}><Plus size={16} /></Button></div>
          <div className="session-list">{sessions.map((item) => <div className="session-row" key={item.session_id}>
            <Button className={item.session_id === sessionId ? 'selected session-link' : 'session-link'}
              current={item.session_id === sessionId} disabled={navigating}
              onClick={() => item.session_id === sessionId ? setPage('chat') : selectSession(item)}>
              <Clock size={14} /><span>{item.title}</span>
            </Button>
            <details className="session-menu">
              <summary aria-label={`Actions for ${item.title}`} title="Session actions"><MoreHorizontal size={16} /></summary>
              <Button label={`Delete session ${item.title}`}
                disabled={navigating || activeRuns.some((run) => run.scope.session === item.session_id)}
                onClick={() => void deleteSession(item)}><Trash2 size={15} />Delete session</Button>
            </details>
          </div>)}</div>
          <div className="resize-grip right" onPointerDown={(event) => resize('width', prefs.width, event.clientX)} />
        </aside>}
        <main className="work-area">
          {page === 'chat' && <>
            <div className="timeline" ref={timeline} onScroll={(event) => {
              const node = event.currentTarget
              // Allow for rounding between fractional scrollTop and integer layout heights.
              timelineAtBottom.current = node.scrollHeight - node.clientHeight - node.scrollTop <= 1
            }}>
              <ChatTranscript messages={transcript} eventsByMessage={eventsByMessage} approve={approve} />
              {running && preview?.turn === running && preview.text && !hasReply &&
                <article className="message assistant"><strong>Mana-Agent</strong><div>{preview.text}</div></article>}
              {prompt && <PlanPrompt key={prompt.inbox_id} prompt={prompt} respond={(op, args) => void respond(op, args)} />}
            </div>
            <form className="composer" onSubmit={(event) => void submit(event)}>
              {files.length > 0 && <div className="attachments">{files.map((file) => <Button key={file.id}
                onClick={() => scope && updateChat(scope, (state) => ({ ...state, files: state.files.filter((item) => item.id !== file.id) }))}>{file.name}<X size={13} /></Button>)}</div>}
              <textarea value={text} aria-label={running ? 'Steer execution' : 'Message'}
                placeholder={running ? 'Steer the current run…' : 'Ask Mana-Agent about this project…'}
                disabled={!scope} onChange={(event) => {
                  const value = event.target.value
                  if (scope) updateChat(scope, (state) => ({ ...state, text: value }))
                }}
                onKeyDown={(event) => { if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') event.currentTarget.form?.requestSubmit() }} />
              <div className="composer-actions">
                <Button label="Add attachment" className="icon" disabled={!!running || navigating || !session || files.length >= 10}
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
                {running && scope && <Button className="icon" label="Cancel execution" disabled={cancelling}
                  onClick={() => void cancelRun({ ...scope, turn: running })}><CircleStop size={20} /></Button>}
                <button className="primary icon" type="submit" aria-label={running ? 'Send steering' : 'Send message'}
                  disabled={!session || navigating || (running ? !text.trim() :
                    (!text.trim() && !files.length) || !modelReady)}><ArrowUp size={19} /></button>
              </div>
              {provider && !catalog.loading && (catalog.error || !catalog.models.length) &&
                <div className="change-actions catalog-status" role="status">
                  <span>{catalog.error || 'No compatible models discovered.'}</span>
                  <Button onClick={() => openSettings('models-and-providers')}>Open Settings</Button>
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
        </main>
        {prefs.right && <aside className="inspector" aria-label="Execution inspector" style={{ width: prefs.inspectorWidth }}>
          <div className="resize-grip left" onPointerDown={(event) => resize('inspectorWidth', prefs.inspectorWidth, event.clientX)} />
          <div className="sidebar-section"><h2>Execution inspector</h2><Button className="icon" label="Close execution inspector"
            onClick={() => prefs.set({ right: false })}><X size={16} /></Button></div>
          <p className="inspector-status" data-tone={running ? 'progress' : undefined}><ActivityIcon size={15} />{running ? 'Running' : 'Ready'}</p>
          {sessionEvents.length > 0 && <details key={key} className="session-activity">
            <summary>Session activity</summary>
            <ActivityPanels events={sessionEvents} approve={approve} />
          </details>}
          <ExecutionSummary executions={executions} events={events} tasks={tasks}
            onActivity={() => setPage('chat')} onInbox={() => setPage('inbox')} />
          <TaskList tasks={tasks.slice(0, 12)} executions={executionByTask} compact />
        </aside>}
      </div>}
    </div>
    {settingsSection && <SettingsPage section={settingsSection} navigate={navigateSettings} leave={() => exitSettings()}
      onDirty={setDirty} theme={theme} setTheme={(value) => prefs.set({ theme: value })}
      settings={settings} providerError={providerError} refreshProviders={refreshSettings}
      scope={scope} hasProject={!!project} icon={appIcon} />}
    {confirmation && <DiscardSettingsDialog resolve={resolveConfirmation} />}
  </div>
}

createRoot(document.getElementById('root')!).render(<App />)
