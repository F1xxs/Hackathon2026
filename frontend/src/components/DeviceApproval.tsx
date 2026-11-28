import { useEffect, useState } from 'react'
import { BrandMark } from '../Icons'
import { apiRequest } from '../api/client'
import type { AuthSession } from '../auth/api'
import '../auth/auth.css'

export default function DeviceApproval({ code, session }: { code: string; session: AuthSession }) {
  const [device, setDevice] = useState<{ name: string; user_code: string } | null>(null)
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  const [decision, setDecision] = useState<'approved' | 'denied' | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    apiRequest<{ name: string; user_code: string }>(`/api/remote-connect/device/requests/${encodeURIComponent(code)}`, {
      signal: controller.signal,
    }).then(value => { if (!controller.signal.aborted) setDevice(value) })
      .catch(cause => { if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : 'Unable to load this request.') })
    return () => controller.abort()
  }, [code])

  async function decide(approved: boolean) {
    if (pending) return
    setPending(true)
    setError('')
    try {
      await apiRequest('/api/remote-connect/device/approve', {
        method: 'POST', body: { user_code: code, approved }, csrfToken: session.session.csrf_token,
      })
      setDecision(approved ? 'approved' : 'denied')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to approve this connection.')
    } finally {
      setPending(false)
    }
  }

  return <main className="auth-page">
    <header className="auth-header"><a href="#/" className="wordmark" aria-label="Lecly home"><BrandMark /><span>Lecly</span></a></header>
    <div className="auth-content"><section className="auth-card" aria-labelledby="connect-title">
      <h1 id="connect-title">{decision === 'approved' ? 'CLI approved' : decision === 'denied' ? 'Connection declined' : 'Connect your CLI'}</h1>
      {decision ? <><p className="auth-description">{decision === 'approved' ? 'Return to your terminal. It will remember this sign-in and reconnect your project automatically.' : 'No access was granted to this CLI.'}</p><p className="auth-switch"><a href="#/">Back to workspace</a></p></> : <>
        <p className="auth-description">Signed in as {session.user.email}.</p>
        {!device && !error && <p role="status">Loading connection request…</p>}
        {device && <><p className="auth-description">Approve <strong>{device.name}</strong> only if you started this request. Check that this code matches your terminal:</p>
          <p className="join-code-banner"><strong>{device.user_code}</strong></p>
          <p className="auth-description">The CLI will stay signed in for up to 90 days. It can expose directories you explicitly connect with read-only access.</p>
          <button type="button" className="auth-submit" disabled={pending} onClick={() => void decide(true)}>{pending ? 'Saving…' : 'Approve CLI'}</button>
          <button type="button" className="text-button" disabled={pending} onClick={() => void decide(false)}>Decline</button>
        </>}
      </>}
      {error && <p className="auth-error-summary" role="alert">{error}</p>}
    </section></div>
  </main>
}
