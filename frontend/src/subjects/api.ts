// Subject creation (teacher), join-by-code (student), and listing
// (GET /api/subjects — role-agnostic: a teacher sees subjects they own,
// a student sees subjects they're enrolled in).

import { apiRequest } from '../api/client'
import type { Subject as EditorSubject } from '../study-data'
import { uploadMaterials as uploadFiles } from '../materials/api'
import type { MaterialDocument, UploadResult } from '../materials/types'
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

export type SourceFile = Pick<MaterialDocument, 'id' | 'title' | 'filename' | 'status' | 'error'>
export type { UploadResult } from '../materials/types'

export async function saveSubject(id: string | undefined, name: string, csrfToken: string): Promise<EditorSubject> {
  const item = id
    ? await apiRequest<Subject>(`/api/subjects/${encodeURIComponent(id)}`, { method: 'PATCH', body: { name }, csrfToken })
    : await createSubject(name, csrfToken)
  return { id: item.id, title: item.name, description: `Materials shared by ${item.teacher.display_name}`, icon: 'book', materialCount: 0, materials: [], ...('join_code' in item ? { joinCode: String(item.join_code) } : {}) }
}

export async function listMaterials(subjectId: string, signal?: AbortSignal): Promise<SourceFile[]> {
  const files: SourceFile[] = []
  let cursor: string | null = null
  do {
    const query = new URLSearchParams({ limit: '100' })
    if (cursor) query.set('cursor', cursor)
    const page = await apiRequest<Page<SourceFile>>(`/api/subjects/${encodeURIComponent(subjectId)}/materials?${query}`, { signal })
    files.push(...page.items)
    cursor = page.next_cursor
  } while (cursor)
  return files
}

export async function uploadMaterials(subjectId: string, files: File[], csrfToken: string): Promise<UploadResult[]> {
  return (await uploadFiles(subjectId, files, csrfToken)).results
}
