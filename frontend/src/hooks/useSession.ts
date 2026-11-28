import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { Session } from '../api/types'

export function useSession() {
  const [session, setSession] = useState<Session | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  function accept(value: Session) {
    api.csrfToken = value.session.csrf_token
    setSession(value)
    setError('')
  }

  useEffect(() => {
    let active = true
    const expired = () => { api.csrfToken = ''; setSession(null) }
    window.addEventListener('session-expired', expired)
    api.request<Session>('/auth/me').then(value => { if (active) accept(value) })
      .catch(() => {}).finally(() => { if (active) setLoading(false) })
    return () => { active = false; window.removeEventListener('session-expired', expired) }
  }, [])

  async function login(email: string, password: string, displayName?: string) {
    setError('')
    try {
      if (displayName !== undefined) await api.request('/auth/register', { method: 'POST', body: { email, password, display_name: displayName } })
      accept(await api.request<Session>('/auth/login', { method: 'POST', body: { email, password } }))
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Login failed.')
      throw cause
    }
  }

  async function logout() {
    await api.request('/auth/logout', { method: 'POST' })
    api.csrfToken = ''
    setSession(null)
    window.location.hash = '/'
  }

  return { session, loading, error, login, logout }
}
