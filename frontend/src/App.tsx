import { useLayoutEffect } from 'react'
import type { AuthSession } from './auth/api'
import { api } from './api/client'
import Workspace from './components/Workspace'
import './App.css'

export default function App({ session, onSignOut }: { session: AuthSession; onSignOut: () => Promise<void> }) {
  useLayoutEffect(() => {
    api.csrfToken = session.session.csrf_token
    return () => { api.csrfToken = '' }
  }, [session.session.csrf_token])

  return <Workspace user={session.user} csrfToken={session.session.csrf_token} onLogout={onSignOut} />
}
