import { useState } from 'react'
import type { RefObject } from 'react'
import type { User } from '../api/types'
import { keepFocusInDialog } from '../lib/dialog'

export default function UserSettings({ dialogRef, user, onLogout }: {
  dialogRef: RefObject<HTMLDialogElement | null>; user: User; onLogout: () => Promise<void>
}) {
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  async function logout() {
    setPending(true)
    try { await onLogout() }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Logout failed.') }
    finally { setPending(false) }
  }
  return <dialog ref={dialogRef} className="settings-dialog" aria-labelledby="settings-title" onKeyDown={keepFocusInDialog} onClick={event => { if (event.target === event.currentTarget) dialogRef.current?.close() }}>
    <div className="settings-panel"><div className="dialog-top"><h2 id="settings-title">Settings</h2><button type="button" className="icon-button dialog-close" aria-label="Close settings" onClick={() => dialogRef.current?.close()}><span aria-hidden="true">×</span></button></div>
      <section className="settings-content"><h3>Account</h3><dl className="account-details"><div><dt>Name</dt><dd>{user.display_name}</dd></div><div><dt>Email</dt><dd>{user.email}</dd></div><div><dt>Role</dt><dd>{user.role === 'teacher' ? 'Teacher' : 'Student'}</dd></div></dl>
        {error && <p role="alert">{error}</p>}<button className="auth-submit settings-signout" disabled={pending} onClick={() => void logout()}>{pending ? 'Signing out…' : 'Sign out'}</button>
      </section>
    </div>
  </dialog>
}
