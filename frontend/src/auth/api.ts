import { NGROK_BYPASS_HEADERS } from '../api/http'

export type User = {
  id: string
  email: string
  display_name: string
  role: 'student' | 'teacher'
}

export type AuthSession = {
  user: User
  session: { expires_at: string; csrf_token: string }
}

export class AuthError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request(path: string, options: RequestInit = {}): Promise<unknown> {
  let response: Response
  const signals = [AbortSignal.timeout(10_000)]
  if (options.signal) signals.push(options.signal)
  try {
    response = await fetch(`/api/auth/${path}`, {
      ...options,
      credentials: 'same-origin',
      signal: AbortSignal.any(signals),
      headers: { 'Content-Type': 'application/json', ...NGROK_BYPASS_HEADERS, ...options.headers },
    })
  } catch (error) {
    if (options.signal?.aborted) throw error
    throw new AuthError(0, 'Unable to reach the sign-in service. Check your connection and try again.')
  }
  if (!response.ok) {
    const messages: Record<number, string> = {
      401: 'The email or password is incorrect. Please try again.',
      403: 'This request was not accepted. Refresh the page and try again.',
      404: 'The sign-in service is unavailable. Please try again later.',
      409: 'An account with this email already exists. Sign in instead.',
      422: 'Check your name, email and password, then try again.',
      429: 'Too many attempts. Please wait a few minutes before trying again.',
    }
    throw new AuthError(response.status, messages[response.status] ?? 'The sign-in service is temporarily unavailable. Please try again.')
  }
  if (response.status === 204) return null
  try { return await response.json() } catch {
    throw new AuthError(response.status, 'The sign-in service returned an unexpected response. Please try again.')
  }
}

function readSession(value: unknown): AuthSession {
  const data = value as AuthSession | null
  if (!data?.user || typeof data.user.id !== 'string' ||
      typeof data.user.display_name !== 'string' || typeof data.user.email !== 'string' ||
      !['student', 'teacher'].includes(data.user.role) ||
      typeof data.session?.csrf_token !== 'string' || !Number.isFinite(Date.parse(data.session.expires_at))) {
    throw new AuthError(200, 'The sign-in service returned an unexpected response. Please try again.')
  }
  return data
}

export async function restoreSession(signal: AbortSignal): Promise<AuthSession | null> {
  try { return readSession(await request('me', { signal })) } catch (error) {
    if (error instanceof AuthError && error.status === 401) return null
    throw error
  }
}

export async function login(email: string, password: string, signal: AbortSignal): Promise<AuthSession> {
  return readSession(await request('login', { method: 'POST', body: JSON.stringify({ email, password }), signal }))
}

export async function register(display_name: string, email: string, password: string, signal: AbortSignal): Promise<void> {
  await request('register', { method: 'POST', body: JSON.stringify({ display_name, email, password }), signal })
}

export async function logout(csrfToken: string): Promise<void> {
  await request('logout', { method: 'POST', headers: { 'X-CSRF-Token': csrfToken } })
}
