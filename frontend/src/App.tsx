import { useSession } from './hooks/useSession'
import Login from './components/Login'
import Workspace from './components/Workspace'
import './App.css'

export default function App() {
  const { session, loading, error, login, logout } = useSession()
  if (loading) return <main className="auth-page" role="status">Restoring your session…</main>
  if (!session) return <Login onLogin={login} error={error} />
  return <Workspace key={session.user.id} user={session.user} onLogout={logout} />
}
