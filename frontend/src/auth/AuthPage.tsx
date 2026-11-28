import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { BrandMark } from '../Icons'
import { login, register } from './api'
import type { AuthSession } from './api'
import './auth.css'

type Fields = 'display_name' | 'email' | 'password'

export default function AuthPage({ mode, initialEmail, notice, serviceError, onLogin, onRegistered }: {
  mode: 'login' | 'register'
  initialEmail: string
  notice: string
  serviceError: string
  onLogin: (session: AuthSession) => void
  onRegistered: (email: string) => void
}) {
  const registering = mode === 'register'
  const [errors, setErrors] = useState<Partial<Record<Fields, string>>>({})
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  const [showPassword, setShowPassword] = useState(false)
  const formRef = useRef<HTMLFormElement>(null)
  const errorRef = useRef<HTMLDivElement>(null)
  const requestRef = useRef<AbortController | null>(null)
  useEffect(() => () => requestRef.current?.abort(), [])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending) return
    const form = event.currentTarget
    const values = new FormData(form)
    const email = String(values.get('email') ?? '').trim()
    const password = String(values.get('password') ?? '')
    const name = String(values.get('display_name') ?? '').trim()
    const nextErrors: Partial<Record<Fields, string>> = {}
    if (registering && !name) nextErrors.display_name = 'Enter your name.'
    if (!email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) nextErrors.email = 'Enter a valid email address.'
    if (password.length < 8) nextErrors.password = 'Use at least 8 characters.'
    if (password.length > 256) nextErrors.password = 'Use no more than 256 characters.'
    setErrors(nextErrors)
    setError('')
    const firstInvalid = (Object.keys(nextErrors) as Fields[])[0]
    if (firstInvalid) {
      form.querySelector<HTMLInputElement>(`[name="${firstInvalid}"]`)?.focus()
      return
    }
    const controller = new AbortController()
    requestRef.current = controller
    setPending(true)
    try {
      if (registering) {
        await register(name, email, password, controller.signal)
        if (!controller.signal.aborted) onRegistered(email)
      } else {
        const session = await login(email, password, controller.signal)
        if (!controller.signal.aborted) onLogin(session)
      }
    } catch (caught) {
      if (!controller.signal.aborted) {
        setError(caught instanceof Error ? caught.message : 'Something went wrong. Please try again.')
        requestAnimationFrame(() => errorRef.current?.focus())
      }
    } finally {
      if (!controller.signal.aborted) setPending(false)
    }
  }

  return <div className="auth-page">
    <header className="auth-header">
      <a className="wordmark" href="#/login" aria-label="Folio sign in"><BrandMark /><span translate="no">folio</span></a>
    </header>
    <main className="auth-content">
      <section className="auth-card" aria-labelledby="auth-title">
        <h1 id="auth-title">{registering ? 'Create your account' : 'Welcome back'}</h1>
        <p className="auth-description">{registering ? 'A space for your subjects, questions and progress.' : 'Sign in to your study workspace.'}</p>
        {!registering && notice && <p className="auth-success" role="status">{notice}</p>}
        {serviceError && !error && <p className="auth-service-message" role="status">{serviceError}</p>}
        {error && <div className="auth-error-summary" ref={errorRef} tabIndex={-1} role="alert">{error}</div>}
        <form ref={formRef} className="auth-form" noValidate onSubmit={submit} aria-busy={pending}>
          {registering && <div className="auth-field">
            <label htmlFor="display-name">Full name</label>
            <input id="display-name" name="display_name" autoComplete="name" maxLength={100} required aria-invalid={!!errors.display_name} aria-describedby={errors.display_name ? 'name-error' : undefined} />
            {errors.display_name && <p id="name-error" className="field-error">{errors.display_name}</p>}
          </div>}
          <div className="auth-field">
            <label htmlFor="email">Email address</label>
            <input id="email" name="email" type="email" inputMode="email" autoComplete="email" spellCheck={false} autoCapitalize="none" maxLength={254} defaultValue={initialEmail} required aria-invalid={!!errors.email} aria-describedby={errors.email ? 'email-error' : undefined} />
            {errors.email && <p id="email-error" className="field-error">{errors.email}</p>}
          </div>
          <div className="auth-field">
            <label htmlFor="password">Password</label>
            <div className="password-input">
              <input id="password" name="password" type={showPassword ? 'text' : 'password'} autoComplete={registering ? 'new-password' : 'current-password'} minLength={8} maxLength={256} required aria-invalid={!!errors.password} aria-describedby={errors.password ? 'password-error' : registering ? 'password-hint' : undefined} />
              <button type="button" className="password-toggle" aria-controls="password" aria-label={showPassword ? 'Hide password' : 'Show password'} aria-pressed={showPassword} onClick={() => setShowPassword(current => !current)}>{showPassword ? 'Hide' : 'Show'}</button>
            </div>
            {errors.password ? <p id="password-error" className="field-error">{errors.password}</p> : registering && <p id="password-hint" className="auth-field-hint">Use at least 8 characters.</p>}
          </div>
          <button className="auth-submit" type="submit" disabled={pending}>{pending ? registering ? 'Creating account…' : 'Signing in…' : registering ? 'Create account' : 'Sign in'}</button>
        </form>
        <p className="auth-switch">{registering ? 'Already have an account?' : 'New to Folio?'} <a href={registering ? '#/login' : '#/register'}>{registering ? 'Sign in' : 'Create an account'}</a></p>
      </section>
    </main>
    <footer className="auth-footer">Your subjects. Your teacher’s materials. Your pace.</footer>
  </div>
}
