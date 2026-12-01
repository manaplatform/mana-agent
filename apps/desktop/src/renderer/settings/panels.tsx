import { useCallback, useEffect, useLayoutEffect, useState } from 'react'
import { Download, RefreshCw } from 'lucide-react'
import type { ComputerDecision, ComputerRead, ComputerSettings, SessionScope, Theme, Update, UpdateChannel } from '../../contracts'
import { Button } from '../components/ui/button'
import { EditActions, errorMessage, Feedback, LoadError, Loading, NumberField, Row, Section, validRange, type FeedbackValue } from './controls'

export function KeyboardShortcuts() {
  return <Section title="Keyboard shortcuts">
    <dl className="settings-facts">
      <div><dt>Open project</dt><dd><kbd>Ctrl or ⌘ + O</kbd></dd></div>
      <div><dt>New session</dt><dd><kbd>Ctrl or ⌘ + N</kbd></dd></div>
      <div><dt>Toggle execution inspector</dt><dd><kbd>Ctrl or ⌘ + Shift + I</kbd></dd></div>
      <div><dt>Send message or steering</dt><dd><kbd>Ctrl or ⌘ + Enter</kbd></dd></div>
      <div><dt>Search settings</dt><dd><kbd>Ctrl or ⌘ + K</kbd></dd></div>
    </dl>
  </Section>
}

export function Appearance({ theme, setTheme }: { theme: Theme; setTheme: (value: Theme) => void }) {
  return <Section title="Color theme">
    <Row label="Theme" htmlFor="appearance-theme" description="System follows your device’s appearance settings.">
      <select id="appearance-theme" value={theme} aria-describedby="appearance-theme-description"
        onChange={(event) => setTheme(event.target.value as Theme)}>
        <option value="system">System</option><option value="light">Light</option><option value="dark">Dark</option>
      </select>
    </Row>
  </Section>
}

export function Updates({ active }: { active: boolean }) {
  const [channel, setChannel] = useState<UpdateChannel>(
    localStorage.getItem('mana-desktop-update-channel') === 'prerelease' ? 'prerelease' : 'stable')
  const [update, setUpdate] = useState<Update | null>(null)
  const [feedback, setFeedback] = useState<FeedbackValue>()
  const [working, setWorking] = useState(false)

  const check = async () => {
    setWorking(true)
    setFeedback({ tone: 'neutral', text: 'Checking for updates…' })
    setUpdate(null)
    try {
      const candidate = await window.mana.checkUpdate(channel)
      setUpdate(candidate)
      setFeedback(candidate ? undefined : { tone: 'neutral', text: 'No newer version is available on this channel.' })
    } catch (error) { setFeedback({ tone: 'error', text: errorMessage(error) }) }
    finally { setWorking(false) }
  }
  const download = async (name: string) => {
    if (!update) return
    setWorking(true)
    setFeedback({ tone: 'neutral', text: 'Downloading verified installer…' })
    try {
      const saved = await window.mana.downloadUpdate(update.id, name)
      setFeedback(saved ? { tone: 'success', text: 'Verified installer saved to ' + saved }
        : { tone: 'neutral', text: 'Download canceled.' })
    } catch (error) { setFeedback({ tone: 'error', text: errorMessage(error) }) }
    finally { setWorking(false) }
  }

  return <div hidden={!active}><Section title="Release channel">
    <Row label="Channel" htmlFor="settings-update-channel">
      <select id="settings-update-channel" value={channel} disabled={working} onChange={(event) => {
        const selected = event.target.value as UpdateChannel
        localStorage.setItem('mana-desktop-update-channel', selected)
        setChannel(selected)
        setUpdate(null)
        setFeedback(undefined)
      }}>
        <option value="stable">Stable</option><option value="prerelease">Prerelease</option>
      </select>
    </Row>
    <Button type="button" disabled={working} onClick={() => void check()}><RefreshCw size={14} aria-hidden="true" /> Check for updates</Button>
    {update && <ul className="settings-installer-list">{update.files.map((file) => <li key={file.name}>
      <Button type="button" disabled={working} onClick={() => void download(file.name)}>
        <Download size={14} aria-hidden="true" /> Download {file.name}
      </Button>
    </li>)}</ul>}
    <Feedback value={feedback} />
  </Section></div>
}

export function About({ active }: { active: boolean }) {
  const [versions, setVersions] = useState<{ desktop?: string; core?: string }>()
  const load = useCallback(async () => {
    setVersions(undefined)
    const [desktop, core] = await Promise.allSettled([window.mana.version(), window.mana.health()])
    setVersions({ desktop: desktop.status === 'fulfilled' ? desktop.value : undefined,
      core: core.status === 'fulfilled' ? core.value.coreVersion : undefined })
  }, [])
  useEffect(() => { if (active) void load() }, [active, load])
  if (!active) return null
  return <Section title="Versions">
    {versions ? <>
      <dl className="settings-facts">
        <div><dt>Mana-Agent Desktop</dt><dd>{versions.desktop ?? 'Unavailable'}</dd></div>
        <div><dt>Mana-Agent Core</dt><dd>{versions.core ?? 'Unavailable'}</dd></div>
      </dl>
      {(!versions.desktop || !versions.core) &&
        <LoadError message="Some version information could not be loaded." retry={() => void load()} />}
    </> : <Loading label="Loading versions…" />}
  </Section>
}

const computerFlags = [
  ['enabled', 'Enable computer control'],
  ['allow_remote_control', 'Allow configured remote clients'],
  ['require_local_confirmation_for_high_risk', 'Require local confirmation for high-risk remote actions'],
  ['audit_enabled', 'Record sanitized audit log'],
] as const

export function ComputerControls({ scope, active, onDirty }: {
  scope: SessionScope; active: boolean; onDirty: (dirty: boolean) => void
}) {
  const { project, session } = scope
  const [state, setState] = useState<ComputerRead>()
  const [draft, setDraft] = useState<ComputerSettings>()
  const [working, setWorking] = useState(false)
  const [saving, setSaving] = useState(false)
  const [feedback, setFeedback] = useState<FeedbackValue>()
  const [loadError, setLoadError] = useState('')
  const values = draft ?? state?.settings
  const dirty = !!draft && JSON.stringify(draft) !== JSON.stringify(state?.settings)
  const invalid = values && (!validRange(values.audit_retention_days, 1, 3650)
    ? 'Enter an audit retention period from 1 to 3650 days.'
    : values.allowed_paths.filter((path) => path.trim()).length > 50 ? 'Enter up to 50 allowed paths.' : undefined)

  const refresh = useCallback(async () => {
    setWorking(true)
    setLoadError('')
    try { setState(await window.mana.computer({ project, session })) }
    catch (error) { setLoadError(errorMessage(error)) }
    finally { setWorking(false) }
  }, [project, session])
  useEffect(() => { if (active) void refresh() }, [active, refresh])
  useLayoutEffect(() => {
    onDirty(dirty)
    return () => onDirty(false)
  }, [dirty, onDirty])

  function edit<K extends keyof ComputerSettings>(key: K, value: ComputerSettings[K]) {
    if (!values) return
    setDraft({ ...values, [key]: value })
    setFeedback(undefined)
  }

  async function save() {
    if (!draft || !dirty || invalid || working || saving) return
    setSaving(true)
    setFeedback(undefined)
    try {
      const result = await window.mana.configureComputer({
        ...draft, allowed_paths: draft.allowed_paths.map((path) => path.trim()).filter(Boolean),
      })
      if (!result.saved) {
        setFeedback({ tone: 'neutral', text: 'Save canceled. Your changes are still here.' })
        return
      }
      setState((previous) => previous && { ...previous, settings: draft })
      setDraft(undefined)
      setFeedback({ tone: 'success', text: 'Computer-control policy saved.' })
      await refresh()
    } catch (error) { setFeedback({ tone: 'error', text: errorMessage(error) }) }
    finally { setSaving(false) }
  }

  async function approve(request: string, decision: ComputerDecision) {
    setWorking(true)
    setFeedback(undefined)
    try {
      const { message } = await window.mana.approveComputer({ project, session, request, decision })
      if (message) setFeedback({ tone: 'neutral', text: message })
      await refresh()
    } catch (error) { setFeedback({ tone: 'error', text: errorMessage(error) }) }
    finally { setWorking(false) }
  }

  if (!active) return null
  return <Section title="Computer Control">
    {loadError && <LoadError message={loadError} retry={() => void refresh()} />}
    {!values && !loadError && <Loading label="Loading computer-control policy…" />}
    {values && <form id="settings-computer" noValidate onSubmit={(event) => { event.preventDefault(); void save() }}>
      <fieldset disabled={saving}>
        {computerFlags.map(([key, label]) => <Row key={key} label={label} htmlFor={'settings-computer-' + key}>
          <input id={'settings-computer-' + key} type="checkbox" role="switch" checked={values[key]}
            onChange={(event) => edit(key, event.target.checked)} />
        </Row>)}
        <NumberField id="settings-audit-retention" label="Audit retention in days" value={values.audit_retention_days}
          min={1} max={3650} set={(value) => edit('audit_retention_days', value)} />
        <Row label="Allowed filesystem paths" htmlFor="settings-computer-paths" description="Enter one absolute path per line.">
          <textarea id="settings-computer-paths" rows={3} aria-describedby="settings-computer-paths-description"
            value={values.allowed_paths.join('\n')} onChange={(event) => edit('allowed_paths', event.target.value.split('\n'))} />
        </Row>
        <details><summary>Permission scopes</summary>{Object.entries(values.permissions).map(([name, value]) =>
          <Row key={name} label={name} htmlFor={'settings-computer-permission-' + name}>
            <select id={'settings-computer-permission-' + name} value={value} onChange={(event) => edit('permissions', {
              ...values.permissions, [name]: event.target.value as ComputerSettings['permissions'][string],
            })}><option value="denied">Deny</option><option value="ask">Ask</option><option value="always">Always allow</option></select>
          </Row>)}</details>
      </fieldset>
      <EditActions form="settings-computer" dirty={dirty} saving={saving} busy={working} invalid={invalid}
        feedback={feedback} cancel={() => { setDraft(undefined); setFeedback(undefined) }} submit="Save computer-control policy" />
    </form>}
    {state && <div className="settings-computer-requests">
      <h3>Session requests</h3>
      <Button type="button" disabled={working || saving} onClick={() => void refresh()}>
        <RefreshCw size={14} aria-hidden="true" /> Refresh pending requests
      </Button>
      {state.permissions.length === 0 && state.confirmations.length === 0 && <p>No pending requests.</p>}
      {state.capabilities && <details><summary>Capability matrix</summary>
        <pre className="project-details">{JSON.stringify(state.capabilities, null, 2)}</pre></details>}
      {state.permissions.map((item) => <article className="activity-group" key={item.permission_request_id}>
        <p>{item.preview}</p><small>{item.permission_scope}</small>
        <div className="settings-buttons">
          {([['deny', 'Deny'], ['allow_once', 'Allow once'], ['allow_session', 'Allow for session'], ['always_allow', 'Always allow']] as const)
            .map(([decision, label]) => <Button key={decision} type="button" disabled={working || saving}
              onClick={() => void approve(item.permission_request_id, decision)}>{label}</Button>)}
        </div>
      </article>)}
      {state.confirmations.map((item) => <article className="activity-group" key={item.confirmation_request_id}>
        <p>{item.preview}</p>
        <Button type="button" variant="default" disabled={working || saving}
          onClick={() => void approve(item.confirmation_request_id, 'confirm')}>Approve exact action</Button>
      </article>)}
    </div>}
  </Section>
}
