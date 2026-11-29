import { useId, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import type { FormEvent } from 'react'
import TutorHintCard from './TutorHintCard'
import { useTutorHints } from './useTutorHints'
import './watchdog.css'

function notificationPermission(): NotificationPermission | 'unsupported' {
  return 'Notification' in window && window.isSecureContext ? Notification.permission : 'unsupported'
}

export function ReviewIcon() {
  return <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M8 3H5a2 2 0 0 0-2 2v3m13-5h3a2 2 0 0 1 2 2v3M3 16v3a2 2 0 0 0 2 2h3m8 0h3a2 2 0 0 0 2-2v-3M8 12l3 3 5-6" /></svg>
}

export default function ProjectHints({ projectId, projectName = 'Local project', csrfToken, canAsk, onAddToChat }: {
  projectId: string
  projectName?: string
  csrfToken: string
  canAsk: boolean
  onAddToChat: (loadContext: () => Promise<string | null>) => Promise<void>
}) {
  const panelId = useId()
  const dialog = useRef<HTMLDialogElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const { hints, settings, error, dismiss, dismissing, promote, promoting, saveSettings } = useTutorHints(projectId, csrfToken)
  const [open, setOpen] = useState(false)
  const [view, setView] = useState<'hints' | 'settings'>('hints')
  const [permission, setPermission] = useState(notificationPermission)
  const [localError, setLocalError] = useState('')
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState(false)

  function showPanel() {
    setPermission(notificationPermission())
    setOpen(true)
    dialog.current?.showModal()
  }

  function closePanel() { dialog.current?.close() }

  async function enableNotifications() {
    try {
      setPermission(await Notification.requestPermission())
      setLocalError('')
    } catch {
      setLocalError('Browser notifications are unavailable. Hints still appear here.')
    }
  }

  async function updateSettings(update: { enabled?: boolean; cooldown_seconds?: number }) {
    if (saving) return
    setSaving(true)
    setSaved(false)
    try {
      if (await saveSettings(update)) { setLocalError(''); setSaved(true) }
    } finally { setSaving(false) }
  }

  async function saveCooldown(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    event.stopPropagation()
    const value = String(new FormData(event.currentTarget).get('cooldown') ?? '').trim()
    const seconds = Number(value)
    if (!value || !Number.isFinite(seconds) || seconds < 0 || seconds > 600) {
      setLocalError('Enter a cooldown between 0 and 600 seconds.')
      return
    }
    await updateSettings({ cooldown_seconds: seconds })
  }

  async function addToChat(hintId: string) {
    let added = false
    await onAddToChat(async () => { const context = await promote(hintId); added = !!context; return context })
    if (added) closePanel()
  }

  const count = hints.length
  const label = `Code review${count ? `, ${count} ${count === 1 ? 'hint' : 'hints'}` : ''}${settings && !settings.enabled ? ', paused' : ''}${error ? ', unavailable' : ''}`

  return <div className="watchdog-hints">
    <button ref={trigger} type="button" className={`watchdog-indicator${count ? ' has-hints' : ''}${error ? ' has-error' : ''}`} aria-label={label} title={label} aria-haspopup="dialog" aria-expanded={open} aria-controls={panelId} onClick={showPanel}>
      <ReviewIcon /><span className="watchdog-trigger-label">Code review</span>
      {count > 0 ? <span className="watchdog-count" aria-hidden="true">{count}</span> : settings && !settings.enabled ? <span className="watchdog-paused" aria-hidden="true">Paused</span> : error ? <span aria-hidden="true">!</span> : null}
    </button>
    <span className="visually-hidden" role="status" aria-live="polite">{count ? `${count} active code ${count === 1 ? 'hint' : 'hints'}.` : error || 'No active code hints.'}</span>
    {createPortal(<dialog ref={dialog} className="watchdog-panel" id={panelId} aria-labelledby={`${panelId}-title`} onClose={() => { setOpen(false); trigger.current?.focus({ preventScroll: true }) }} onClick={event => { if (event.target === event.currentTarget) closePanel() }}>
      <div className="watchdog-panel-content">
        <header className="watchdog-panel-heading">
          <span className="watchdog-heading-icon"><ReviewIcon /></span>
          <div><h2 id={`${panelId}-title`}>Code review</h2><p title={projectName}>{projectName} <span>· Saved changes</span></p></div>
          <button type="button" className="watchdog-close" aria-label="Close code review" onClick={closePanel}><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" aria-hidden="true"><path d="m6 6 12 12M6 18 18 6" /></svg></button>
        </header>
        <nav className="watchdog-views" aria-label="Code review sections">
          <button type="button" aria-pressed={view === 'hints'} onClick={() => setView('hints')}>Hints <span>{count}</span></button>
          <button type="button" aria-pressed={view === 'settings'} onClick={() => setView('settings')}>Settings</button>
        </nav>
        <div className="watchdog-panel-body">
          {view === 'hints' ? <>
            {count > 0 ? <><p className="watchdog-section-note">Possible issues in your saved code. Choose a hint to discuss it.</p><div className="tutor-hint-list">{hints.map(hint => <TutorHintCard key={hint.hint_id} hint={hint} dismissing={dismissing.includes(hint.hint_id)} promoting={promoting.includes(hint.hint_id)} canAsk={canAsk} onAsk={() => void addToChat(hint.hint_id)} onDismiss={() => void dismiss(hint.hint_id)} />)}</div></> : <div className="watchdog-empty"><span className="watchdog-empty-icon"><ReviewIcon /></span><h3>{settings?.enabled === false ? 'Code review is paused' : 'No hints to review'}</h3><p>{settings?.enabled === false ? 'Enable reviews in Settings to check future saved changes.' : 'Findings will appear here after your saved code is reviewed.'}</p><button type="button" className="watchdog-secondary" onClick={() => setView('settings')}>{settings?.enabled === false ? 'Open settings' : 'Review settings'}</button></div>}
            <details className="watchdog-setup"><summary>How to start reviews</summary><p>Connect your project with <code>--watch</code>, save a code file, then pause editing. Only saved changes are reviewed; unsaved edits are not visible.</p></details>
          </> : <div className="watchdog-settings">
            {settings ? <>
              <div className="watchdog-setting-row"><div><h3 id={`${panelId}-enabled`}>Review saved changes</h3><p>Check this project for possible bugs.</p></div><button type="button" role="switch" className="watchdog-switch" aria-labelledby={`${panelId}-enabled`} aria-checked={settings.enabled} disabled={saving} onClick={() => void updateSettings({ enabled: !settings.enabled })}><span /></button></div>
              <form className="watchdog-cooldown" onSubmit={event => void saveCooldown(event)}>
                <label htmlFor={`${panelId}-cooldown`}>Review cooldown</label><p id={`${panelId}-cooldown-help`}>Minimum time between reviews of the same file.</p>
                <div><div className="watchdog-number"><input id={`${panelId}-cooldown`} key={settings.cooldown_seconds} name="cooldown" type="number" min="0" max="600" step="1" required defaultValue={settings.cooldown_seconds} aria-describedby={`${panelId}-cooldown-help`} disabled={saving} onChange={() => setSaved(false)} /><span>seconds</span></div><button type="submit" className="watchdog-secondary" disabled={saving}>{saving ? 'Saving…' : 'Save'}</button><span className="watchdog-saved" role="status">{saved ? 'Saved' : ''}</span></div>
              </form>
            </> : <p role="status" className="watchdog-section-note">{error ? 'Review settings are unavailable.' : 'Loading review settings…'}</p>}
            <div className="watchdog-setting-row watchdog-notifications"><div><h3>Browser notifications</h3><p>{permission === 'granted' ? 'Allowed. New hints can notify you while this tab is in the background.' : permission === 'denied' ? 'Blocked in your browser. You can still read hints here.' : permission === 'unsupported' ? 'Unavailable in this browser. Hints still appear here.' : 'Get notified of new hints while this tab is in the background.'}</p></div>{permission === 'default' && <button type="button" className="watchdog-secondary" onClick={() => void enableNotifications()}>Enable</button>}{permission === 'granted' && <span className="watchdog-permission">Allowed</span>}</div>
            <p className="watchdog-setting-footnote">The CLI must be running with <code>--watch</code>. These settings do not start the watcher.</p>
          </div>}
          {(error || localError) && <p className="project-hints-error" role="alert">{localError || error}</p>}
        </div>
        <footer className="watchdog-panel-footer">Hints stay separate from your messages until you add one.</footer>
      </div>
    </dialog>, document.body)}
  </div>
}
