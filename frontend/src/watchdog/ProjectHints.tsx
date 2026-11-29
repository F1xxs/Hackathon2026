import { useEffect, useId, useState } from 'react'
import type { FormEvent } from 'react'
import TutorHintCard from './TutorHintCard'
import { useTutorHints } from './useTutorHints'
import './watchdog.css'

function notificationPermission(): NotificationPermission | 'unsupported' {
  return 'Notification' in window && window.isSecureContext ? Notification.permission : 'unsupported'
}

export default function ProjectHints({ projectId, csrfToken, canAsk, onAddToChat }: {
  projectId: string
  csrfToken: string
  canAsk: boolean
  onAddToChat: (loadContext: () => Promise<string | null>) => Promise<void>
}) {
  const panelId = useId()
  const { hints, settings, error, dismiss, dismissing, promote, promoting, saveSettings } = useTutorHints(projectId, csrfToken)
  const [open, setOpen] = useState(false)
  const [permission, setPermission] = useState(notificationPermission)
  const [permissionError, setPermissionError] = useState('')

  useEffect(() => {
    if (!open) return
    const close = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }
    window.addEventListener('keydown', close)
    return () => window.removeEventListener('keydown', close)
  }, [open])

  async function enableNotifications() {
    try {
      setPermission(await Notification.requestPermission())
      setPermissionError('')
    } catch {
      setPermissionError('Browser notifications are unavailable. Hints still appear here.')
    }
  }

  async function addToChat(hintId: string) {
    await onAddToChat(() => promote(hintId))
  }

  async function saveCooldown(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const seconds = Number(new FormData(event.currentTarget).get('cooldown'))
    if (!Number.isFinite(seconds) || seconds < 0 || seconds > 600) {
      setPermissionError('Cooldown must be between 0 and 600 seconds.')
      return
    }
    if (await saveSettings({ cooldown_seconds: seconds })) setPermissionError('')
  }

  const count = hints.length
  const label = count > 1 ? `${count} code hints` : count === 1 ? '1 code hint' : error ? 'Hints unavailable' : 'Review settings'

  return <section className="watchdog-hints" aria-label="Proactive code review">
    <button
      type="button"
      className={`watchdog-indicator${count ? ' has-hints' : ''}${error ? ' has-error' : ''}`}
      aria-expanded={open}
      aria-controls={panelId}
      onClick={() => setOpen(current => !current)}
    >
      <span className="watchdog-indicator-dot" aria-hidden="true" />
      {label}
      {settings && !settings.enabled && <span className="watchdog-indicator-note">off</span>}
    </button>
    <div className="visually-hidden" role="status" aria-live="polite">
      {count ? `${count} active code ${count === 1 ? 'hint' : 'hints'}.` : error || 'No active code hints.'}
    </div>
    {open && <section className="watchdog-panel" id={panelId} aria-label="Proactive review details">
      <div className="watchdog-panel-heading">
        <div>
          <h2>Proactive review</h2>
          <p>Saved-code hints from the connected CLI. They stay out of the chat until you add one.</p>
        </div>
        <button type="button" className="text-button" onClick={() => setOpen(false)}>Close</button>
      </div>
      {settings ? <div className="watchdog-settings">
        <label>
          <input type="checkbox" checked={settings.enabled} onChange={event => void saveSettings({ enabled: event.target.checked })} />
          Review saved code changes
        </label>
        <form onSubmit={event => void saveCooldown(event)}>
          <label>
            Cooldown
            <input key={settings.cooldown_seconds} name="cooldown" type="number" min="0" max="600" step="1" defaultValue={settings.cooldown_seconds} />
            seconds
          </label>
          <button type="submit" className="text-button">Save cooldown</button>
        </form>
      </div> : <p className="project-hints-caption">Loading review settings…</p>}
      {permission === 'default' && <button type="button" className="text-button" onClick={() => void enableNotifications()}>Enable browser notifications</button>}
      {permission === 'denied' && <p className="project-hints-caption">Browser notifications are blocked. Hints still appear here.</p>}
      {permission === 'unsupported' && <p className="project-hints-caption">Browser notifications are unavailable in this browser.</p>}
      <p className="project-hints-caption">Start the CLI with <code>--watch</code> to review saved files. Unsaved IDE edits and function completion are not detected.</p>
      {hints.length > 0 && <div className="tutor-hint-list">{hints.map(hint => <TutorHintCard
        key={hint.hint_id}
        hint={hint}
        dismissing={dismissing.includes(hint.hint_id)}
        promoting={promoting.includes(hint.hint_id)}
        canAsk={canAsk}
        onAsk={() => void addToChat(hint.hint_id)}
        onDismiss={() => void dismiss(hint.hint_id)}
      />)}</div>}
      {!hints.length && <p className="project-hints-caption">No active code hints.</p>}
      {(error || permissionError) && <p className="project-hints-error" role="status">{error || permissionError}</p>}
    </section>}
  </section>
}
