import { apiRequest } from './client'
import type { Page } from './types'

export class ApiClient {
  csrfToken = ''

  request<T>(path: string, options: { method?: string; body?: unknown; signal?: AbortSignal } = {}): Promise<T> {
    return apiRequest<T>(`/api${path}`, { ...options, csrfToken: this.csrfToken })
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
