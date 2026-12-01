import { useCallback, useEffect, useRef, useState } from 'react'
import {
  Activity, Bot, Brain, Cpu, Info, Monitor, Settings2, ShieldCheck, Download,
} from 'lucide-react'

export const sections = {
  general: { title: 'General', description: 'Set activity detail and review Desktop keyboard shortcuts.', icon: Settings2 },
  appearance: { title: 'Appearance', description: 'Choose how Mana-Agent looks on this device.', icon: Monitor },
  'models-and-providers': { title: 'Models & Providers', description: 'Manage AI provider credentials and assign models to agent roles.', icon: Cpu },
  'agent-and-execution': { title: 'Agent & Execution', description: 'Set model routing, worker concurrency, and the coding backend.', icon: Bot },
  'tools-and-permissions': { title: 'Tools & Permissions', description: 'Set tool limits and review the policies that govern agent actions.', icon: ShieldCheck },
  'memory-and-context': { title: 'Memory & Context', description: 'Set the time available for memory requests.', icon: Brain },
  'logs-and-diagnostics': { title: 'Logs & Diagnostics', description: 'Configure how long context cost logs are retained.', icon: Activity },
  updates: { title: 'Updates', description: 'Choose a release channel and check for verified installers.', icon: Download },
  about: { title: 'About', description: 'View the installed Desktop and Core versions.', icon: Info },
} as const

export type SectionId = keyof typeof sections
export const defaultSection: SectionId = 'general'

export const groups: { title: string; items: SectionId[] }[] = [
  { title: 'Preferences', items: ['general', 'appearance', 'models-and-providers'] },
  { title: 'Agent configuration', items: ['agent-and-execution', 'tools-and-permissions', 'memory-and-context'] },
  { title: 'System', items: ['logs-and-diagnostics', 'updates', 'about'] },
]

export function settingsHash(section: SectionId) { return '#/settings/' + section }

type Route = { section?: SectionId; index: number; hash: string }

function readRoute(): Route {
  const hash = location.hash
  const match = /^#\/settings(?:\/([^/]*))?\/?$/.exec(hash)
  const candidate = match?.[1]
  const section = match
    ? candidate && Object.hasOwn(sections, candidate) ? candidate as SectionId : defaultSection
    : undefined
  return {
    section, index: typeof history.state?.settingsIndex === 'number' ? history.state.settingsIndex : 0,
    hash: section ? settingsHash(section) : hash,
  }
}

function writeRoute(route: Route, method: 'pushState' | 'replaceState') {
  history[method]({ ...history.state, settingsIndex: route.index }, '', location.pathname + location.search + route.hash)
}

type ExitConfirmation = { discard: () => void; keepEditing?: () => void }

export function useSettingsRoute() {
  const [route, setRoute] = useState(readRoute)
  const accepted = useRef(route)
  const dirty = useRef(false)
  const pendingHistory = useRef(false)
  const [confirmation, setConfirmation] = useState<ExitConfirmation>()
  const setDirty = useCallback((value: boolean) => { dirty.current = value }, [])

  const accept = useCallback((next: Route) => {
    if (next.hash !== location.hash) writeRoute(next, 'replaceState')
    accepted.current = next
    setRoute(next)
  }, [])

  useEffect(() => {
    writeRoute(accepted.current, 'replaceState')
    function onPopState() {
      const next = readRoute()
      const previous = accepted.current
      if (!previous.section || next.section || !dirty.current) {
        pendingHistory.current = false
        setConfirmation(undefined)
        accept(next)
        return
      }
      pendingHistory.current = true
      setConfirmation({
        discard: () => {
          pendingHistory.current = false
          dirty.current = false
          accept(next)
        },
        keepEditing: () => {
          const offset = previous.index - next.index
          if (offset && typeof history.state?.settingsIndex === 'number') {
            history.go(offset)
          } else {
            writeRoute(previous, 'replaceState')
            pendingHistory.current = false
          }
        },
      })
    }
    window.addEventListener('popstate', onPopState)
    return () => window.removeEventListener('popstate', onPopState)
  }, [accept])

  const navigate = useCallback((section?: SectionId) => {
    const current = accepted.current
    if (current.section === section || pendingHistory.current) return
    const next = { section, index: current.index + 1, hash: section ? settingsHash(section) : '' }
    writeRoute(next, 'pushState')
    accept(next)
  }, [accept])

  const exit = useCallback((after?: () => void) => {
    if (pendingHistory.current) return
    const discard = () => { dirty.current = false; navigate(); after?.() }
    if (accepted.current.section && dirty.current) setConfirmation({ discard })
    else discard()
  }, [navigate])

  const resolveConfirmation = (discard: boolean) => {
    if (!confirmation) return
    setConfirmation(undefined)
    if (discard) confirmation.discard()
    else confirmation.keepEditing?.()
  }

  return { section: route.section, navigate, exit, setDirty, confirmation, resolveConfirmation }
}
