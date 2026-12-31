import { useEffect, useState } from 'react'
import type { CatalogModel } from '../contracts'

export function useModelCatalog(provider: string) {
  const [revision, setRevision] = useState(0)
  const [reply, setReply] = useState<{ provider: string; revision: number; models: CatalogModel[]; error?: string }>()
  useEffect(() => {
    if (!provider) return
    let current = true
    void window.mana.models(provider).then((result) => {
      if (current) setReply({ provider, revision, models: result.models })
    }).catch((error: unknown) => {
      const message = (error instanceof Error ? error.message : String(error))
        .replace(/^Error invoking remote method 'mana:runtime': Error: /, '')
      if (current) setReply({ provider, revision, models: [], error: message })
    })
    return () => { current = false }
  }, [provider, revision])

  const catalog = provider && reply?.provider === provider && reply.revision === revision ? reply : undefined
  return {
    models: catalog?.models ?? [],
    loading: !!provider && !catalog,
    error: catalog?.error,
    refresh: () => setRevision((value) => value + 1),
  }
}

export function ModelSelect({ label, value, select, models, placeholder, savedValue, disabled, id, describedBy, showCapabilities = true }: {
  label: string; value: string; select: (value: string) => void; models: CatalogModel[];
  placeholder: string; savedValue?: string; disabled?: boolean; id?: string; describedBy?: string; showCapabilities?: boolean
}) {
  return <select id={id} aria-label={label} aria-describedby={describedBy} value={value} disabled={disabled} onChange={(event) => select(event.target.value)}>
    <option value="">{placeholder}</option>
    {models.map((model) => <option key={model.id} value={model.id}>
      {model.id}{showCapabilities && model.capabilities.length > 0 && ` · ${model.capabilities.join(', ').replaceAll('_', ' ')}`}
    </option>)}
    {savedValue && !models.some((item) => item.id === savedValue) &&
      <option value={savedValue}>{savedValue} · saved</option>}
    {value && value !== savedValue && !models.some((item) => item.id === value) &&
      <option value={value} disabled>{value} · unavailable</option>}
  </select>
}
