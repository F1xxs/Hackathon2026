// Subject creation (teacher), join-by-code (student), and listing
// (GET /api/subjects — role-agnostic: a teacher sees subjects they own,
// a student sees subjects they're enrolled in).

import { apiRequest } from '../api/client'
import type { Page, Subject, SubjectWithCode } from './types'

/** Teacher-only. The returned join_code is shown once; share it with students. */
export function createSubject(name: string, csrfToken: string, signal?: AbortSignal): Promise<SubjectWithCode> {
  return apiRequest<SubjectWithCode>('/api/subjects', {
    method: 'POST',
    body: { name },
    csrfToken,
    signal,
  })
}

/** Student-only. Re-submitting the same code is a harmless no-op. */
export function joinSubject(code: string, csrfToken: string, signal?: AbortSignal): Promise<Subject> {
  return apiRequest<Subject>('/api/subjects/join', {
    method: 'POST',
    body: { code },
    csrfToken,
    signal,
  })
}

/** All subjects visible to the signed-in user, fully paginated. */
export async function listAllSubjects(signal?: AbortSignal): Promise<Subject[]> {
  const subjects: Subject[] = []
  let cursor: string | null = null
  do {
    const search = new URLSearchParams({ limit: '100' })
    if (cursor) search.set('cursor', cursor)
    const page = await apiRequest<Page<Subject>>(`/api/subjects?${search}`, { signal })
    subjects.push(...page.items)
    cursor = page.next_cursor
  } while (cursor)
  return subjects
}
