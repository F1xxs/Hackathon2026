// Subject creation (teacher), join-by-code (student), and listing
// (GET /api/subjects — role-agnostic: a teacher sees subjects they own,
// a student sees subjects they're enrolled in).

import { ApiError, apiRequest } from '../api/client'
import type { Subject as EditorSubject } from '../study-data'
import { uploadMaterials as uploadFiles } from '../materials/api'
import type { MaterialDocument, UploadResult } from '../materials/types'
import type { Page, Subject, SubjectWithCode } from './types'
import type { WebsiteImage } from './websiteSource'

/** Teacher-only. The returned join_code is shown once; share it with students. */
export function createSubject(name: string, csrfToken: string, signal?: AbortSignal): Promise<SubjectWithCode> {
  return apiRequest<SubjectWithCode>('/api/subjects', {
    method: 'POST',
    body: { name },
    csrfToken,
    signal,
  })
}

/** Owning teacher only: the subject's join code, to share it again after creation. */
export async function getJoinCode(subjectId: string, signal?: AbortSignal): Promise<string | null> {
  const body = await apiRequest<{ join_code: string | null }>(
    `/api/subjects/${encodeURIComponent(subjectId)}/join-code`,
    { signal },
  )
  return body.join_code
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

export type SourceFile = Pick<MaterialDocument, 'id' | 'kind' | 'url' | 'title' | 'filename' | 'status' | 'error'>
export type { UploadResult } from '../materials/types'

export async function saveSubject(id: string | undefined, name: string, csrfToken: string): Promise<EditorSubject> {
  const item = id
    ? await apiRequest<Subject>(`/api/subjects/${encodeURIComponent(id)}`, { method: 'PATCH', body: { name }, csrfToken })
    : await createSubject(name, csrfToken)
  return { id: item.id, title: item.name, description: `Materials shared by ${item.teacher.display_name}`, icon: 'book', ...('join_code' in item ? { joinCode: String(item.join_code) } : {}) }
}

export function deleteSubject(id: string, csrfToken: string): Promise<void> {
  return apiRequest(`/api/subjects/${encodeURIComponent(id)}`, { method: 'DELETE', csrfToken })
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
  return files.sort((left, right) => left.title.localeCompare(right.title, undefined, {
    numeric: true,
    sensitivity: 'base',
  }))
}

export async function uploadMaterials(subjectId: string, files: File[], csrfToken: string): Promise<UploadResult[]> {
  return (await uploadFiles(subjectId, files, csrfToken)).results
}

export function removeMaterial(subjectId: string, documentId: string, csrfToken: string): Promise<void> {
  return apiRequest(`/api/subjects/${encodeURIComponent(subjectId)}/materials/${encodeURIComponent(documentId)}`, { method: 'DELETE', csrfToken })
}

export type LinkPreview =
  | { status: 'success'; title: string; content: string; images?: WebsiteImage[]; warnings?: string[] }
  | { status: 'failed' | 'unavailable'; message: string }

/** Preview main text and contextual image snapshots without saving a source.
 * POST /api/materials/link-preview { url } -> LinkPreview.
 */
export async function previewLink(url: string, csrfToken: string, signal?: AbortSignal): Promise<LinkPreview> {
  try {
    const result = await apiRequest<LinkPreview>('/api/materials/link-preview', { method: 'POST', body: { url }, csrfToken, signal })
    if (result.status === 'success') {
      if (typeof result.content !== 'string' || !result.content.trim()) return { status: 'failed', message: 'No readable text was extracted from this page.' }
      return { ...result, title: typeof result.title === 'string' ? result.title : '', content: result.content.trim() }
    }
    if (result.status === 'failed' || result.status === 'unavailable') return result
    return { status: 'failed', message: 'The importer returned an unexpected response. Try again.' }
  } catch (error) {
    if (signal?.aborted) throw error
    if (error instanceof ApiError && [404, 405, 501].includes(error.status)) return { status: 'unavailable', message: 'Website import is not connected yet. This page has not been scraped.' }
    return { status: 'failed', message: error instanceof Error ? error.message : 'Could not extract this page. Try again.' }
  }
}
