import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Check, KeyRound, RefreshCw } from 'lucide-react'
import type { ModelCapabilities, Permission, RuntimePreferences, Settings } from '../../contracts'
import { Button } from '../components/ui/button'
import { ModelSelect, useModelCatalog } from '../model-selector'
import { errorMessage, Feedback, LoadError, Loading, NumberField, Row, Section, validRange, type FeedbackValue } from './controls'
import type { SectionId } from './navigation'

const modelsSection = 'models-and-providers'
const roles = [
  ['model', 'Main model', 'Reasoning, planning, and orchestration.'],
  ['coding_model', 'Coding model', 'Implementation, debugging, and verification.'],
  ['fast_model', 'Fast/Tool model', 'Tool execution and lightweight tasks.'],
] as const

function useSelectedModelCapabilities(preferences?: RuntimePreferences) {
  const { provider, model, coding_model, fast_model, engine } = preferences ?? {}
  const [refresh, setRefresh] = useState(0)
  const requested = useRef(0)
  const [reply, setReply] = useState<{ selection: string; refresh: number; data: ModelCapabilities }>()
  const selection = JSON.stringify([provider, model, coding_model, fast_model, engine])
  useEffect(() => {
    if (!provider || !engine || !(model || coding_model || fast_model)) return
    let current = true
    const check = async (force = false) => {
      try {
        const data = await window.mana.modelCapabilities({
          provider, engine, model: model ?? '', coding_model: coding_model ?? '', fast_model: fast_model ?? '', force,
        })
        if (!current) return
        setReply({ selection, refresh, data })
        if (data.refresh_at) timer = window.setTimeout(() => { void check() }, Math.max(1000, Date.parse(data.refresh_at) - Date.now()))
      } catch {
        if (current) timer = window.setTimeout(() => { void check() }, 60_000)
      }
    }
    let timer = window.setTimeout(() => {
      const force = requested.current !== refresh
      requested.current = refresh
      void check(force)
    }, 150)
    return () => { current = false; window.clearTimeout(timer) }
  }, [provider, model, coding_model, fast_model, engine, selection, refresh])
  return {
    diagnostics: reply?.selection === selection && reply.refresh === refresh ? reply.data.diagnostics : undefined,
    refresh: () => setRefresh((value) => value + 1),
  }
}

export function useRuntimeSettings(section: SectionId, refreshProviders: () => Promise<void>) {
  const [draft, setDraft] = useState<RuntimePreferences>()
  const [saved, setSaved] = useState<RuntimePreferences>()
  const [loadError, setLoadError] = useState('')
  const [feedback, setFeedback] = useState<FeedbackValue>()
  const [saving, setSaving] = useState(false)
  const [modelsVisited, setModelsVisited] = useState(section === modelsSection)
  const savedModels = saved?.provider === draft?.provider ? saved : undefined
  const modelsChanged = !!draft && (!savedModels || roles.some(([role]) => draft[role] !== savedModels[role]))
  const catalog = useModelCatalog(section === modelsSection || modelsChanged ? draft?.provider ?? '' : '')
  const capabilities = useSelectedModelCapabilities(section === modelsSection ? draft : undefined)
  useEffect(() => { if (section === modelsSection) setModelsVisited(true) }, [section])

  const load = useCallback(async () => {
    setLoadError('')
    try {
      const value = await window.mana.preferences()
      setDraft(value)
      setSaved(value)
    } catch (error) { setLoadError(errorMessage(error)) }
  }, [])
  useEffect(() => { void load() }, [load])

  const dirty = !!draft && !!saved && (Object.keys(draft) as (keyof RuntimePreferences)[])
    .some((key) => draft[key] !== saved[key])
  let invalid: string | undefined
  if (draft) {
    if (!validRange(draft.lane_workers, 1, 50)) invalid = 'Enter a worker limit from 1 to 50 in Agent & Execution.'
    else if (!validRange(draft.tool_limit, 1, 200)) invalid = 'Enter a tool call limit from 1 to 200 in Tools & Permissions.'
    else if (!validRange(draft.memory_timeout, 1, 300)) invalid = 'Enter a timeout from 1 to 300 in Memory & Context.'
    else if (!validRange(draft.log_retention, 1, 3650)) invalid = 'Enter a retention period from 1 to 3650 in Logs & Diagnostics.'
    else if (modelsChanged && (!draft.model || roles.some(([role]) => draft[role] && draft[role] !== savedModels?.[role] &&
      !catalog.models.some((item) => item.id === draft[role])))) {
      invalid = catalog.loading ? 'Waiting for the selected provider’s model catalog.' : 'Choose available models in Models & Providers.'
    }
  }

  function set<K extends keyof RuntimePreferences>(key: K, value: RuntimePreferences[K]) {
    setDraft((previous) => previous && { ...previous, [key]: value })
    setFeedback(undefined)
  }

  function selectProvider(provider: string) {
    const previous = saved?.provider === provider ? saved : undefined
    setDraft((values) => values && { ...values, provider, model: previous?.model ?? '',
      coding_model: previous?.coding_model ?? '', fast_model: previous?.fast_model ?? '' })
    setFeedback(undefined)
    catalog.refresh()
  }

  function cancel() {
    setDraft(saved)
    setFeedback(undefined)
  }

  async function submit() {
    if (!draft || !dirty || saving || invalid) return
    setSaving(true)
    setFeedback(undefined)
    try {
      const result = await window.mana.configureRuntime(draft)
      if (!result.saved) {
        setFeedback({ tone: 'neutral', text: 'Save canceled. Your changes are still here.' })
        return
      }
      const [stored, providers] = await Promise.allSettled([window.mana.preferences(), refreshProviders()])
      const value = stored.status === 'fulfilled' ? stored.value : draft
      setSaved(value)
      setDraft(value)
      setFeedback(stored.status === 'fulfilled' && providers.status === 'fulfilled'
        ? { tone: 'success', text: 'Shared settings saved.' }
        : { tone: 'neutral', text: 'Shared settings saved. Reopen Settings to refresh the saved values.' })
    } catch (error) { setFeedback({ tone: 'error', text: errorMessage(error) }) }
    finally { setSaving(false) }
  }

  return { draft, savedModels, loadError, feedback, saving, modelsVisited, catalog, capabilities, dirty, invalid,
    set, selectProvider, submit, cancel, load }
}

type Editor = ReturnType<typeof useRuntimeSettings>
const noProviders: Settings['providers'] = []
export const runtimeSections = new Set<SectionId>([
  'general', modelsSection, 'agent-and-execution', 'tools-and-permissions', 'memory-and-context', 'logs-and-diagnostics',
])

function Models({ editor, providers, providerError, retryProviders, onCredentialDirty }: {
  editor: Editor; providers?: Settings['providers']; providerError?: string
  retryProviders: () => Promise<void>; onCredentialDirty: (dirty: boolean) => void
}) {
  const [editing, setEditing] = useState<string>()
  const [hasKey, setHasKey] = useState(false)
  const [saving, setSaving] = useState(false)
  const [feedback, setFeedback] = useState<FeedbackValue>()
  const [urlDrafts, setUrlDrafts] = useState<Record<string, string>>({})
  const [savingUrl, setSavingUrl] = useState(false)
  const [urlFeedback, setUrlFeedback] = useState<FeedbackValue>()
  const keyInput = useRef<HTMLInputElement>(null)
  const { draft, catalog, capabilities, savedModels } = editor
  const allProviders = providers ?? noProviders
  const hasUrlDraft = allProviders.some((item) => item.id in urlDrafts && urlDrafts[item.id] !== item.base_url)
  useLayoutEffect(() => {
    onCredentialDirty(hasKey || hasUrlDraft)
    return () => onCredentialDirty(false)
  }, [hasKey, hasUrlDraft, onCredentialDirty])
  useEffect(() => { if (editing && keyInput.current?.getClientRects().length) keyInput.current.focus() }, [editing])
  if (!draft) return null

  const selected = allProviders.find(({ id }) => id === draft.provider)
  const credential = allProviders.find(({ id }) => id === editing)
  const apiUrl = selected ? urlDrafts[selected.id] ?? selected.base_url : ''
  const urlChanged = !!selected && apiUrl !== selected.base_url
  const busy = saving || savingUrl || editor.saving
  const refreshModels = () => { catalog.refresh(); capabilities.refresh() }

  const editUrl = (value: string) => {
    if (!selected) return
    setUrlDrafts((previous) => ({ ...previous, [selected.id]: value }))
    setUrlFeedback(undefined)
  }

  const saveUrl = async () => {
    const baseUrl = apiUrl.trim()
    if (!selected || !baseUrl || baseUrl === selected.base_url || busy) return
    setSavingUrl(true)
    setUrlFeedback(undefined)
    try {
      const { saved } = await window.mana.saveProviderUrl({
        provider: selected.id, base_url: baseUrl, previous_base_url: selected.base_url,
      })
      if (!saved) return
      refreshModels()
      try {
        await retryProviders()
        setUrlDrafts(({ [selected.id]: _savedUrl, ...remaining }) => remaining)
        setUrlFeedback({ tone: 'success', text: 'API base URL saved.' })
      } catch {
        setUrlFeedback({ tone: 'neutral', text: 'API base URL saved. Refresh provider status to see the change.' })
      }
    } catch (error) { setUrlFeedback({ tone: 'error', text: errorMessage(error) }) }
    finally { setSavingUrl(false) }
  }

  const openCredential = (id: string) => {
    if (id === editing) {
      keyInput.current?.focus()
      return
    }
    setHasKey(false)
    setFeedback(undefined)
    setEditing(id)
  }
  const closeCredential = () => { setEditing(undefined); setHasKey(false) }

  const saveCredential = async () => {
    const input = keyInput.current
    const key = input?.value.trim()
    if (!editing || !input || !key || saving) return
    input.value = ''
    setHasKey(false)
    setSaving(true)
    setFeedback(undefined)
    try {
      const { saved } = await window.mana.saveCredential(editing, key)
      if (!saved) {
        setFeedback({ tone: 'neutral', text: 'Credential save canceled. Re-enter the key to try again.' })
        return
      }
      closeCredential()
      if (editing === draft.provider) refreshModels()
      try {
        await retryProviders()
        setFeedback({ tone: 'success', text: 'Credential saved.' })
      } catch {
        setFeedback({ tone: 'neutral', text: 'Credential saved. Refresh provider status to see the change.' })
      }
    } catch (error) { setFeedback({ tone: 'error', text: errorMessage(error) }) }
    finally { setSaving(false) }
  }

  return <>
    <Section title="AI providers">
      {providerError && <LoadError message={providerError} retry={() => { void retryProviders().catch(() => {}) }} />}
      {!providers && !providerError && <Loading label="Loading providers…" />}
      {allProviders.length > 0 && <ul className="settings-provider-grid">
        {allProviders.map((provider) => <li key={provider.id} className="settings-provider">
          <div className="settings-provider-heading">
            <span className="settings-provider-icon"><KeyRound size={16} aria-hidden="true" /></span>
            <strong>{provider.label}</strong>
          </div>
          <span className="settings-provider-status" data-tone={provider.configured ? 'success' : undefined}>
            {provider.configured && <Check aria-hidden="true" size={14} />}
            {provider.configured ? 'Key saved' : 'Not configured'}
          </span>
          <Button type="button" className="settings-provider-action" aria-label={(provider.configured ? 'Manage ' : 'Connect ') + provider.label}
            aria-expanded={editing === provider.id} disabled={busy}
            onClick={() => openCredential(provider.id)}>
            {provider.configured ? 'Manage' : 'Connect'}
          </Button>
        </li>)}
      </ul>}
      {credential && <div className="settings-credential">
        <Row label={credential.label + ' key'} htmlFor="settings-provider-key">
          <input key={credential.id} id="settings-provider-key" ref={keyInput} type="password" autoComplete="off"
            aria-label="Provider key" maxLength={4096} disabled={busy}
            onChange={(event) => setHasKey(!!event.target.value.trim())}
            onKeyDown={(event) => {
              if (event.key === 'Enter') { event.preventDefault(); void saveCredential() }
            }} />
        </Row>
        <div className="settings-buttons">
          <Button type="button" disabled={saving} onClick={closeCredential}>Cancel credential edit</Button>
          <Button type="button" variant="default" disabled={!hasKey || busy}
            onClick={() => void saveCredential()}>Save credential</Button>
        </div>
      </div>}
      <Feedback value={saving ? { tone: 'neutral', text: 'Saving credential…' } : feedback} />
    </Section>
    <Section title="Model assignments">
      <Row label="Inference provider" htmlFor="settings-inference-provider" description="The provider supplies the catalog for all three roles.">
        <select id="settings-inference-provider" value={draft.provider} disabled={busy || !allProviders.length}
          aria-describedby="settings-inference-provider-description" onChange={(event) => {
            setUrlFeedback(undefined)
            editor.selectProvider(event.target.value)
          }}>
          {!selected && <option value={draft.provider}>{draft.provider}</option>}
          {allProviders.map((provider) => <option key={provider.id} value={provider.id}>{provider.label}</option>)}
        </select>
      </Row>
      {selected && <Row label="API base URL" htmlFor="settings-provider-url"
        description={selected.configured ? 'Mana-Agent uses the saved key for this provider.' : 'Connect this provider to save an API key.'}>
        <div className="settings-provider-url">
          <input id="settings-provider-url" type="url" value={apiUrl} autoComplete="off" maxLength={2048}
            aria-describedby="settings-provider-url-description"
            placeholder="https://api.example.com/v1" disabled={busy} onChange={(event) => editUrl(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter') { event.preventDefault(); void saveUrl() }
            }} />
          <div className="settings-buttons">
            {selected.default_base_url && apiUrl !== selected.default_base_url &&
              <Button type="button" disabled={busy} onClick={() => editUrl(selected.default_base_url)}>Use default URL</Button>}
            {urlChanged && <Button type="button" disabled={busy} onClick={() => editUrl(selected.base_url)}>Cancel URL edit</Button>}
            <Button type="button" disabled={!urlChanged || !apiUrl.trim() || busy} onClick={() => void saveUrl()}>
              Save API URL
            </Button>
          </div>
          <Feedback value={savingUrl ? { tone: 'neutral', text: 'Saving API base URL…' } : urlFeedback} />
        </div>
      </Row>}
      <div className="settings-catalog">
        <p role="status" data-tone={catalog.error ? 'error' : undefined}>
          {catalog.loading ? 'Fetching models…' : catalog.error || (catalog.models.length ? '' : 'No compatible models discovered.')}
        </p>
        <Button type="button" disabled={!draft.provider || busy || catalog.loading} onClick={refreshModels}>
          <RefreshCw size={14} aria-hidden="true" /> Refresh models
        </Button>
      </div>
      {roles.map(([role, label, description]) => {
        const id = 'settings-' + role
        const diagnostic = capabilities.diagnostics?.[role]
        return <Row key={role} label={label} htmlFor={id} description={description}>
          <div className="settings-model-assignment">
            <ModelSelect id={id} describedBy={id + '-description' + (diagnostic ? ' ' + id + '-diagnostic' : '')}
              label={label} value={draft[role]} select={(value) => editor.set(role, value)} models={catalog.models}
              savedValue={savedModels?.[role]} showCapabilities={false}
              placeholder={role === 'model' ? 'Select a model' : 'Use Main model'} disabled={busy} />
            {diagnostic && <p id={id + '-diagnostic'} role="status">{diagnostic}</p>}
          </div>
        </Row>
      })}
    </Section>
    <p className="settings-callout"><KeyRound size={16} aria-hidden="true" /> Desktop saves provider keys to the system credential store.
      Model assignments are shared with the CLI and TUI.</p>
  </>
}

export function RuntimeFields({ section, editor, providers, providerError, retryProviders, onCredentialDirty }: {
  section: SectionId; editor: Editor; providers?: Settings['providers']; providerError?: string
  retryProviders: () => Promise<void>; onCredentialDirty: (value: boolean) => void
}) {
  const { draft, set } = editor
  return <form id="settings-runtime" hidden={!runtimeSections.has(section)} noValidate
    onSubmit={(event) => { event.preventDefault(); void editor.submit() }}>
    {runtimeSections.has(section) && !draft && (editor.loadError
      ? <LoadError message={editor.loadError} retry={() => void editor.load()} />
      : <Loading label="Loading shared settings…" />)}
    {draft && <fieldset disabled={editor.saving}>
      {section === 'general' && <Section title="Activity">
        <Row label="Activity detail" htmlFor="settings-activity">
          <select id="settings-activity" value={draft.activity}
            onChange={(event) => set('activity', event.target.value as RuntimePreferences['activity'])}>
            <option value="minimal">Minimal</option><option value="normal">Normal</option><option value="verbose">Verbose</option>
          </select>
        </Row>
      </Section>}
      {(section === modelsSection || editor.modelsVisited) && <div hidden={section !== modelsSection}>
        <Models editor={editor} providers={providers} providerError={providerError}
          retryProviders={retryProviders} onCredentialDirty={onCredentialDirty} />
      </div>}
      {section === 'agent-and-execution' && <>
        <Section title="Routing and workers">
          <Row label="Adaptive routing" htmlFor="settings-adaptive-routing" description="Allow the runtime to select a model for the task.">
            <input id="settings-adaptive-routing" type="checkbox" role="switch" aria-describedby="settings-adaptive-routing-description"
              checked={draft.adaptive_routing} onChange={(event) => set('adaptive_routing', event.target.checked)} />
          </Row>
          <NumberField id="settings-worker-limit" label="Concurrent worker limit" value={draft.lane_workers}
            min={1} max={50} set={(value) => set('lane_workers', value)} />
          <Row label="Adaptive multi-agent" htmlFor="settings-adaptive-multi-agent"
            description="Enable the optional 1 Main, 4 Coding, and 8 Tools topology. Simple edits stay on one coding owner.">
            <input id="settings-adaptive-multi-agent" type="checkbox" role="switch"
              checked={draft.adaptive_multi_agent} onChange={(event) => set('adaptive_multi_agent', event.target.checked)} />
          </Row>
          <Row label="Peer consultation" htmlFor="settings-consultation"
            description="Allow a coding owner to ask one eligible peer about a concrete blocker.">
            <input id="settings-consultation" type="checkbox" role="switch"
              checked={draft.consultation} onChange={(event) => set('consultation', event.target.checked)} />
          </Row>
          <Row label="Board broadcast" htmlFor="settings-broadcast"
            description="Publish scoped board updates through the shared broadcast interface.">
            <input id="settings-broadcast" type="checkbox" role="switch"
              checked={draft.broadcast} onChange={(event) => set('broadcast', event.target.checked)} />
          </Row>
          <NumberField id="settings-coding-slots" label="Coding slots" value={draft.coding_slots}
            min={1} max={4} set={(value) => set('coding_slots', value)} />
          <NumberField id="settings-tools-slots" label="Tools model slots" value={draft.tools_slots}
            min={0} max={8} set={(value) => set('tools_slots', value)} />
        </Section>
        <Section title="Coding engine">
          <Row label="Backend" htmlFor="settings-engine">
            <select id="settings-engine" value={draft.engine} onChange={(event) => set('engine', event.target.value as RuntimePreferences['engine'])}>
              <option value="internal">Mana-Agent native</option><option value="external">Codex</option>
            </select>
          </Row>
        </Section>
      </>}
      {section === 'tools-and-permissions' && <Section title="Shared tool policy">
        <NumberField id="settings-tool-limit" label="Internal tool call limit" value={draft.tool_limit}
          min={1} max={200} set={(value) => set('tool_limit', value)} />
        <Row label="Shared approval policy" htmlFor="settings-approval">
          <select id="settings-approval" value={draft.approval} onChange={(event) => set('approval', event.target.value as Permission)}>
            <option value="default">Ask for approval</option><option value="auto_approve_safe">Auto-approve safe actions</option>
            <option value="full_access">Full access</option>
          </select>
        </Row>
      </Section>}
      {section === 'memory-and-context' && <Section title="Memory requests">
        <NumberField id="settings-memory-timeout" label="Memory request timeout in seconds" value={draft.memory_timeout}
          min={1} max={300} set={(value) => set('memory_timeout', value)} />
      </Section>}
      {section === 'logs-and-diagnostics' && <Section title="Log retention">
        <NumberField id="settings-log-retention" label="Context cost log retention in days" value={draft.log_retention}
          min={1} max={3650} set={(value) => set('log_retention', value)} />
      </Section>}
    </fieldset>}
  </form>
}
