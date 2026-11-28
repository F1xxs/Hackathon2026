import { useState } from 'react'
import type { FormEvent } from 'react'
import { BrandMark } from '../Icons'

export default function Login({ onLogin, error }: {
  onLogin: (email: string, password: string, name?: string) => Promise<void>; error: string
}) {
  const [register, setRegister] = useState(false)
  const [pending, setPending] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    setPending(true)
    try {
      await onLogin(String(form.get('email')), String(form.get('password')), register ? String(form.get('name')) : undefined)
    } catch {}
    finally { setPending(false) }
  }

  return <main className="auth-page"><section className="auth-panel" aria-labelledby="login-title">
    <a href="#/" className="wordmark"><BrandMark /><span>folio</span></a>
    <h1 id="login-title">{register ? 'Create your account' : 'Welcome back'}</h1>
    <p>Learn with your course materials and your local project.</p>
    <form onSubmit={submit} aria-busy={pending}>
      {register && <label>Name<input name="name" autoComplete="name" required maxLength={100} disabled={pending} /></label>}
      <label>Email<input name="email" type="email" autoComplete="username" required maxLength={254} disabled={pending} /></label>
      <label>Password<input name="password" type="password" autoComplete={register ? 'new-password' : 'current-password'} required minLength={8} maxLength={256} disabled={pending} /></label>
      {error && <p role="alert">{error}</p>}
      <button className="primary-button" disabled={pending}>{pending ? 'Signing in…' : register ? 'Create account' : 'Sign in'}</button>
    </form>
    <button className="text-button" disabled={pending} onClick={() => setRegister(value => !value)}>{register ? 'Already have an account? Sign in' : 'Create a student account'}</button>
  </section></main>
}
