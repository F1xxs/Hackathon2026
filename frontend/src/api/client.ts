import type { Page } from './types'

class ApiClient {
  csrfToken = ''

  async request<T>(path: string, options: { method?: string; body?: unknown; signal?: AbortSignal } = {}): Promise<T> {
    const method = options.method ?? 'GET'
    const response = await fetch(`/api${path}`, {
      method,
      credentials: 'same-origin',
      signal: options.signal,
      headers: {
        ...(options.body !== undefined ? { 'Content-Type': 'application/json' } : {}),
        ...(method !== 'GET' && this.csrfToken ? { 'X-CSRF-Token': this.csrfToken } : {}),
      },
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    })
    if (!response.ok) {
      const data = await response.json().catch(() => null)
      if (response.status === 401) window.dispatchEvent(new Event('session-expired'))
      const message = data?.error?.message ?? (typeof data?.detail === 'string' ? data.detail : 'The request failed. Please try again.')
      throw new Error(message)
    }
    if (response.status === 204) return undefined as T
    return response.json() as Promise<T>
  }

  async all<T>(path: string, signal?: AbortSignal): Promise<T[]> {
    const items: T[] = []
    let cursor: string | null = null
    do {
      const query: string = cursor ? `?cursor=${encodeURIComponent(cursor)}` : ''
      const page: Page<T> = await this.request(`${path}${query}`, { signal })
      items.push(...page.items)
      cursor = page.next_cursor
    } while (cursor)
    return items
  }
}

export const api = new ApiClient()
