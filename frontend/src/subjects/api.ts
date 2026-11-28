import type { Subject } from '../study-data'

type Page<T> = { items: T[]; next_cursor: string | null }
type SubjectResponse = { id: string; name: string; teacher: { id: string; display_name: string } }
export type SourceFile = {
  id: string
  title: string
  filename: string | null
  status: 'queued' | 'processing' | 'ready' | 'failed'
  error: string | null
}
export type UploadResult = { filename: string; error: string | null; duplicate: boolean; document: SourceFile | null }

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const signals = [AbortSignal.timeout(options.body instanceof FormData ? 120_000 : 15_000)]
  if (options.signal) signals.push(options.signal)
  let response: Response
  try {
    response = await fetch(path, {
      ...options, credentials: 'same-origin', signal: AbortSignal.any(signals),
      headers: { Accept: 'application/json', ...(typeof options.body === 'string' ? { 'Content-Type': 'application/json' } : {}), ...options.headers },
    })
  } catch (error) {
    if (options.signal?.aborted) throw error
    throw new Error('Unable to reach the server. Check your connection and try again.')
  }
  if (!response.ok) {
    if (response.status === 401) throw new Error('Your session has expired. Reload the page to sign in again.')
    if (response.status === 403) throw new Error('You do not have permission to make this change. Refresh the page and try again.')
    if (response.status === 404) throw new Error('This subject is no longer available to your account.')
    let message = 'The request could not be completed. Please try again.'
    try {
      const body = await response.json()
      const detail = body.error?.message ?? body.detail
      if (typeof detail === 'string') message = detail
    } catch { /* Keep the readable fallback for non-JSON proxy errors. */ }
    throw new Error(message)
  }
  return response.json() as Promise<T>
}

function mapSubject(item: SubjectResponse): Subject {
  return { id: item.id, title: item.name, description: 'Materials shared by ' + item.teacher.display_name, icon: 'book', materialCount: 0, materials: [] }
}

export async function listSubjects(signal: AbortSignal): Promise<Subject[]> {
  const subjects: Subject[] = []
  let cursor: string | null = null
  do {
    const query = new URLSearchParams({ limit: '100' })
    if (cursor) query.set('cursor', cursor)
    const page: Page<SubjectResponse> = await request('/api/subjects?' + query, { signal })
    subjects.push(...page.items.map(mapSubject))
    cursor = page.next_cursor
  } while (cursor)
  return subjects
}

export async function saveSubject(id: string | undefined, name: string, csrfToken: string): Promise<Subject> {
  return mapSubject(await request<SubjectResponse>('/api/subjects' + (id ? '/' + encodeURIComponent(id) : ''), {
    method: id ? 'PATCH' : 'POST', body: JSON.stringify({ name }), headers: { 'X-CSRF-Token': csrfToken },
  }))
}

export async function listMaterials(subjectId: string, signal: AbortSignal): Promise<SourceFile[]> {
  const files: SourceFile[] = []
  let cursor: string | null = null
  do {
    const query = new URLSearchParams({ limit: '100' })
    if (cursor) query.set('cursor', cursor)
    const page: Page<SourceFile> = await request(`/api/subjects/${encodeURIComponent(subjectId)}/materials?${query}`, { signal })
    files.push(...page.items)
    cursor = page.next_cursor
  } while (cursor)
  return files
}

export async function uploadMaterials(subjectId: string, files: File[], csrfToken: string): Promise<UploadResult[]> {
  const body = new FormData()
  for (const file of files) body.append('files', file)
  const result = await request<{ results: UploadResult[] }>(`/api/subjects/${encodeURIComponent(subjectId)}/materials`, {
    method: 'POST', body, headers: { 'X-CSRF-Token': csrfToken },
  })
  return result.results
}
