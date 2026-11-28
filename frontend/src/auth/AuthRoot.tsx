import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import App from '../App'
import AuthPage from './AuthPage'
import DeviceApproval from '../components/DeviceApproval'
import { logout, restoreSession } from './api'
import type { AuthSession } from './api'

export default function AuthRoot() {
  const [session, setSession] = useState<AuthSession | null>(null)
  const [checking, setChecking] = useState(true)
  const [serviceError, setServiceError] = useState('')
  const [registeredEmail, setRegisteredEmail] = useState('')
  const [route, setRoute] = useState(() => window.location.hash.slice(1))
  const returnRoute = useRef(/^\/(subject|chat|connect)(\/|\?|$)/.test(route) ? route : '/')

  useLayoutEffect(() => {
    let theme = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
    try {
      const saved = localStorage.getItem('folio-theme')
      if (saved === 'light' || saved === 'dark') theme = saved
    } catch { /* Device preference still works when storage is unavailable. */ }
    document.documentElement.dataset.theme = theme
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    restoreSession(controller.signal).then(value => {
      if (!controller.signal.aborted) setSession(value)
    }).catch(error => {
      if (!controller.signal.aborted) setServiceError(error instanceof Error ? error.message : 'Unable to check your session. Please try signing in.')
    }).finally(() => {
      if (!controller.signal.aborted) setChecking(false)
    })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    const navigate = () => setRoute(window.location.hash.slice(1))
    window.addEventListener('hashchange', navigate)
    return () => window.removeEventListener('hashchange', navigate)
  }, [])

  useEffect(() => {
    const expired = () => {
      returnRoute.current = window.location.hash.slice(1) || '/'
      setSession(null)
      window.location.hash = '/login'
    }
    window.addEventListener('session-expired', expired)
    return () => window.removeEventListener('session-expired', expired)
  }, [])

  function signedIn(value: AuthSession) {
    setSession(value)
    setRegisteredEmail('')
    setServiceError('')
    window.location.hash = returnRoute.current
  }

  async function signOut() {
    if (!session) return
    await logout(session.session.csrf_token)
    returnRoute.current = '/'
    setSession(null)
    window.location.hash = '/login'
  }

  if (checking) return <main className="auth-loading"><p role="status">Opening your workspace…</p></main>
  if (session && route.split('?')[0] === '/connect') {
    const code = new URLSearchParams(route.split('?')[1] ?? '').get('code') ?? ''
    return <DeviceApproval key={code} code={code} session={session} />
  }
  if (session) return <App key={session.user.id} session={session} onSignOut={signOut} />
  const mode = route === '/register' ? 'register' : 'login'
  return <AuthPage key={mode} mode={mode} initialEmail={registeredEmail} notice={registeredEmail ? 'Your account is ready. Sign in to get started.' : ''} serviceError={serviceError} onLogin={signedIn} onRegistered={email => {
    setRegisteredEmail(email)
    setServiceError('')
    window.location.hash = '/login'
  }} />
}
