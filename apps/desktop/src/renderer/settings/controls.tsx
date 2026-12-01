import type { ReactNode } from 'react'
import { Button } from '../components/ui/button'

export type FeedbackValue = { tone: 'error' | 'success' | 'neutral'; text: string }
export const errorMessage = (error: unknown) => (error instanceof Error ? error.message : String(error))
  .replace(/^Error invoking remote method '[^']+': (?:Error: )?/, '')

export function Feedback({ value }: { value?: FeedbackValue }) {
  return <div className="settings-feedback" aria-live="polite" aria-atomic="true">
    {value && <p data-tone={value.tone}>{value.text}</p>}
  </div>
}

export function Section({ title, children }: { title: string; children: ReactNode }) {
  return <section className="settings-section"><h2>{title}</h2>{children}</section>
}

export function Row({ label, htmlFor, description, children }: {
  label: string; htmlFor: string; description?: string; children: ReactNode
}) {
  return <div className="settings-row">
    <div className="settings-row-label">
      <label htmlFor={htmlFor}>{label}</label>
      {description && <p id={htmlFor + '-description'}>{description}</p>}
    </div>
    <div className="settings-row-control">{children}</div>
  </div>
}

export function Loading({ label }: { label: string }) {
  return <div className="settings-loading" role="status">
    {label}<div aria-hidden="true"><i /><i /><i /></div>
  </div>
}

export function LoadError({ message, retry }: { message: string; retry: () => void }) {
  return <div className="settings-load-error">
    <p role="alert">{message}</p><Button type="button" onClick={retry}>Try again</Button>
  </div>
}

export function EditActions({ form, dirty, saving, busy, invalid, feedback, cancel, submit = 'Save changes' }: {
  form: string; dirty: boolean; saving: boolean; busy?: boolean; invalid?: string; feedback?: FeedbackValue
  cancel: () => void; submit?: string
}) {
  return <div className="settings-actions-inner">
    <Feedback value={saving ? { tone: 'neutral', text: 'Saving…' } : invalid
      ? { tone: 'error', text: invalid } : feedback ?? (dirty
        ? { tone: 'neutral', text: 'Unsaved changes' } : undefined)} />
    <div className="settings-buttons">
      <Button type="button" disabled={!dirty || saving} onClick={cancel}>Cancel</Button>
      <Button type="submit" form={form} variant="default" disabled={!dirty || saving || busy || !!invalid}>{submit}</Button>
    </div>
  </div>
}

export function NumberField({ id, label, value, min, max, set }: {
  id: string; label: string; value: number; min: number; max: number; set: (value: number) => void
}) {
  const invalid = !validRange(value, min, max)
  return <Row label={label} htmlFor={id} description={`Enter a whole number from ${min} to ${max}.`}>
    <input id={id} type="number" min={min} max={max} step={1} required
      aria-describedby={id + '-description'} aria-invalid={invalid || undefined}
      value={Number.isNaN(value) ? '' : value} onChange={(event) => set(event.target.valueAsNumber)} />
  </Row>
}

export function validRange(value: number, min: number, max: number) {
  return Number.isInteger(value) && value >= min && value <= max
}
