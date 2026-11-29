/**
 * Harmless against a normal backend; skips ngrok's free-tier browser-warning
 * interstitial when the backend is tunneled through it. Every direct fetch()
 * to the API (not just apiRequest/apiUpload below) must spread this in, or
 * that one call silently breaks under an ngrok tunnel.
 */
export const NGROK_BYPASS_HEADERS = { 'ngrok-skip-browser-warning': 'true' } as const

export class ApiError extends Error {
  status: number
  code: string
  details: Record<string, unknown>

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

export interface RequestOptions {
  method?: string
  body?: unknown
  /** Required for POST/PUT/DELETE: the signed-in user's session.csrf_token. */
  csrfToken?: string
  signal?: AbortSignal
}

/** JSON request/response. Attaches the session cookie and CSRF header automatically. */
export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json', ...NGROK_BYPASS_HEADERS }
  let body: BodyInit | undefined
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(options.body)
  }
  if (options.csrfToken) headers['X-CSRF-Token'] = options.csrfToken

  let response: Response
  try {
    response = await fetch(path, {
      method: options.method ?? 'GET',
      credentials: 'same-origin',
      headers,
      body,
      signal: options.signal,
    })
  } catch (error) {
    if (options.signal?.aborted) throw error
    throw new ApiError(0, 'network_error', 'Unable to reach the server. Check your connection and try again.')
  }
  if (response.status === 401) window.dispatchEvent(new Event('session-expired'))
  if (!response.ok) throw await toApiError(response)
  if (response.status === 204) return undefined as T
  try {
    return (await response.json()) as T
  } catch {
    throw new ApiError(response.status, 'invalid_response', 'The server returned an unexpected response.')
  }
}

/** multipart/form-data upload; never set Content-Type manually, the browser adds the boundary. */
export async function apiUpload<T>(
  path: string,
  formData: FormData,
  csrfToken: string | undefined,
  signal?: AbortSignal,
): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json', ...NGROK_BYPASS_HEADERS }
  if (csrfToken) headers['X-CSRF-Token'] = csrfToken
  let response: Response
  try {
    response = await fetch(path, { method: 'POST', credentials: 'same-origin', headers, body: formData, signal })
  } catch (error) {
    if (signal?.aborted) throw error
    throw new ApiError(0, 'network_error', 'Unable to reach the server. Check your connection and try again.')
  }
  if (response.status === 401) window.dispatchEvent(new Event('session-expired'))
  if (!response.ok) throw await toApiError(response)
  return (await response.json()) as T
}

async function toApiError(response: Response): Promise<ApiError> {
  try {
    const body = (await response.json()) as {
      error?: { code?: string; message?: string; details?: Record<string, unknown> }
      detail?: string
    }
    if (body.error?.message) {
      return new ApiError(response.status, body.error.code ?? 'error', body.error.message, body.error.details ?? {})
    }
    if (typeof body.detail === 'string') {
      return new ApiError(response.status, 'http_error', body.detail)
    }
  } catch {
    // Body was not JSON; fall back to the status text below.
  }
  return new ApiError(response.status, 'http_error', response.statusText || 'Request failed')
}

export function newClientId(): string {
  return crypto.randomUUID()
}
