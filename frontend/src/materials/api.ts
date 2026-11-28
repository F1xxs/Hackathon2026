// Teacher-only course material upload. Scoped server-side to the subject the
// teacher owns — the frontend never chooses the storage collection.

import { apiUpload } from '../api/client'
import type { UploadResponse } from './types'

/**
 * Uploads to the subject's own collection and queues extraction/embedding.
 * Poll the returned documents' `status` (via a future GET if exposed, or
 * just re-list) until it reaches 'ready' or 'failed'.
 */
export function uploadMaterials(
  subjectId: string,
  files: File[],
  csrfToken: string,
  signal?: AbortSignal,
): Promise<UploadResponse> {
  const formData = new FormData()
  for (const file of files) formData.append('files', file)
  return apiUpload<UploadResponse>(
    `/api/subjects/${encodeURIComponent(subjectId)}/materials`,
    formData,
    csrfToken,
    signal,
  )
}
