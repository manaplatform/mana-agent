import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { ArrowLeft, ChevronDown, Search, X } from 'lucide-react'
import type { SessionScope, Settings, Theme } from '../../contracts'
import { Button } from '../components/ui/button'
import { EditActions } from './controls'
import { IntegrationSettings } from './integrations'
import { groups, sections, settingsHash, type SectionId } from './navigation'
import { About, Appearance, ComputerControls, KeyboardShortcuts, Updates } from './panels'
import { RuntimeFields, runtimeSections, useRuntimeSettings } from './runtime'
import './styles.css'

const narrowSettings = '(max-width: 720px)'

export function DiscardSettingsDialog({ resolve }: { resolve: (discard: boolean) => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const element = dialog.current
    element?.showModal()
    return () => element?.close()
  }, [])
  return <dialog ref={dialog} className="settings-dialog" aria-labelledby="settings-discard-title"
    aria-describedby="settings-discard-description" onCancel={(event) => { event.preventDefault(); resolve(false) }}>
    <h2 id="settings-discard-title">Discard changes?</h2>
    <p id="settings-discard-description">Your unsaved settings will be lost.</p>
    <div className="settings-buttons">
      <Button type="button" onClick={() => resolve(false)}>Keep editing</Button>
      <Button type="button" variant="default" onClick={() => resolve(true)}>Discard changes</Button>
    </div>
  </dialog>
}

function SettingsNavigation({ active, navigate, leave, backLabel, icon }: {
  active: SectionId; navigate: (section: SectionId) => void; leave: () => void; backLabel: string; icon: string
}) {
  const [query, setQuery] = useState('')
  const desktopSearch = useRef<HTMLInputElement>(null)
  const mobileSearch = useRef<HTMLInputElement>(null)
  const drawer = useRef<HTMLDialogElement>(null)
  const activeSection = sections[active]
  const searchTerms = query.trim().toLowerCase().split(/\s+/)

  function openDrawer() {
    if (!drawer.current?.open) drawer.current?.showModal()
    mobileSearch.current?.focus()
  }

  useEffect(() => {
    const media = matchMedia(narrowSettings)
    const onShortcut = (event: KeyboardEvent) => {
      if (event.defaultPrevented || !(event.metaKey || event.ctrlKey) || event.shiftKey || event.altKey ||
          event.key.toLowerCase() !== 'k' || document.querySelector('.settings-dialog[open]')) return
      event.preventDefault()
      if (media.matches) openDrawer()
      else desktopSearch.current?.focus()
    }
    const closeWideDrawer = () => { if (!media.matches) drawer.current?.close() }
    window.addEventListener('keydown', onShortcut)
    media.addEventListener('change', closeWideDrawer)
    return () => {
      window.removeEventListener('keydown', onShortcut)
      media.removeEventListener('change', closeWideDrawer)
    }
  }, [])

  function navigation(search: typeof desktopSearch, suffix: string) {
    let results = 0
    const links = groups.map(({ title, items }) => {
      const matches = items.filter((id) => {
        const { title: name, description } = sections[id]
        const terms = `${title} ${name} ${description}`.toLowerCase()
        return searchTerms.every((term) => terms.includes(term))
      })
      results += matches.length
      if (matches.length === 0) return null
      return <section key={title} className="settings-nav-group">
        <h2>{title}</h2>
        <ul>{matches.map((id) => {
          const { title: label, icon: Icon } = sections[id]
          return <li key={id}><a href={settingsHash(id)} aria-current={id === active ? 'page' : undefined}
            onClick={(event) => {
              event.preventDefault()
              drawer.current?.close()
              setQuery('')
              navigate(id)
            }}>
            <Icon size={17} aria-hidden="true" /><span>{label}</span>
          </a></li>
        })}</ul>
      </section>
    })
    return <>
      <div className="settings-search">
        <Search size={16} aria-hidden="true" />
        <input type="search" aria-label="Search settings" placeholder="Search settings" ref={search}
          aria-controls={'settings-nav-' + suffix} value={query} onChange={(event) => setQuery(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Escape' && query) { event.preventDefault(); setQuery('') }
          }} />
        <kbd aria-hidden="true">⌘/Ctrl K</kbd>
      </div>
      <nav aria-label="Settings sections" id={'settings-nav-' + suffix}>
        {links}
        {!results && <p className="settings-no-results" role="status">No matching settings.</p>}
      </nav>
    </>
  }

  const back = <Button type="button" variant="ghost" className="settings-back" onClick={() => {
    drawer.current?.close()
    leave()
  }}><ArrowLeft size={16} aria-hidden="true" /> {backLabel}</Button>

  return <>
    <aside className="settings-sidebar">
      <div className="settings-brand">
        <img className="app-icon" src={icon} alt="" />
        <div><strong>Mana-Agent</strong><span>Settings</span></div>
      </div>
      <div className="settings-sidebar-scroll">{navigation(desktopSearch, 'desktop')}</div>
      <div className="settings-sidebar-footer">{back}</div>
    </aside>
    <div className="settings-mobile-bar">
      {back}
      <Button type="button" aria-haspopup="dialog" onClick={openDrawer}>
        {activeSection.title}<ChevronDown size={16} aria-hidden="true" />
      </Button>
    </div>
    <dialog ref={drawer} className="settings-drawer" aria-labelledby="settings-drawer-title">
      <div className="settings-drawer-title">
        <h2 id="settings-drawer-title">Settings sections</h2>
        <Button type="button" variant="ghost" aria-label="Close settings navigation"
          onClick={() => drawer.current?.close()}><X size={20} aria-hidden="true" /></Button>
      </div>
      {navigation(mobileSearch, 'mobile')}
    </dialog>
  </>
}

export function SettingsPage({ section, navigate, leave, onDirty, settings, providerError, refreshProviders,
  theme, setTheme, scope, hasProject, icon }: {
  section: SectionId; navigate: (section: SectionId) => void; leave: () => void; onDirty: (value: boolean, integration?: boolean) => void
  settings?: Settings; providerError?: string; refreshProviders: () => Promise<void>
  theme: Theme; setTheme: (value: Theme) => void; scope?: SessionScope; hasProject: boolean; icon: string
}) {
  const [computerDirty, setComputerDirty] = useState(false)
  const [credentialDirty, setCredentialDirty] = useState(false)
  const [integrationDirty, setIntegrationDirty] = useState(false)
  const heading = useRef<HTMLHeadingElement>(null)
  const scroll = useRef<HTMLDivElement>(null)
  const editor = useRuntimeSettings(section, refreshProviders)
  const currentSection = sections[section]
  const dirty = editor.dirty || computerDirty || credentialDirty || integrationDirty
  useLayoutEffect(() => {
    onDirty(dirty, integrationDirty)
    return () => onDirty(false)
  }, [dirty, integrationDirty, onDirty])

  useLayoutEffect(() => {
    if (scroll.current) scroll.current.scrollTop = 0
    heading.current?.focus({ preventScroll: true })
  }, [section])

  return <div className="settings-screen">
    <SettingsNavigation active={section} navigate={navigate} leave={leave} icon={icon}
      backLabel={hasProject ? 'Back to workspace' : 'Back to Welcome'} />
    <main className="settings-main" aria-labelledby="settings-page-title">
      <div className="settings-scroll" ref={scroll}>
        <div className="settings-content">
          <header className="settings-header">
            <p><span>Settings</span><span aria-hidden="true">/</span>{currentSection.title}</p>
            <h1 id="settings-page-title" ref={heading} tabIndex={-1}>{currentSection.title}</h1>
            <p>{currentSection.description}</p>
          </header>
          <RuntimeFields section={section} editor={editor} providers={settings?.providers} providerError={providerError}
            retryProviders={refreshProviders} onCredentialDirty={setCredentialDirty} />
          {section === 'general' && <KeyboardShortcuts />}
          {section === 'appearance' && <Appearance theme={theme} setTheme={setTheme} />}
          <IntegrationSettings key={section} section={section} onDirty={setIntegrationDirty}
            refreshProviders={refreshProviders} />
          {scope && <ComputerControls key={scope.project + ':' + scope.session} active={section === 'tools-and-permissions'}
            scope={scope} onDirty={setComputerDirty} />}
          <Updates active={section === 'updates'} />
          <About active={section === 'about'} />
        </div>
      </div>
      {runtimeSections.has(section) && editor.draft && <footer className="settings-actions">
        <EditActions form="settings-runtime" dirty={editor.dirty} saving={editor.saving} invalid={editor.invalid}
          feedback={editor.feedback ?? (!dirty ? { tone: 'success', text: 'All changes saved' } : undefined)}
          cancel={editor.cancel} />
      </footer>}
    </main>
  </div>
}
