export type DocumentStatus = 'queued' | 'processing' | 'ready' | 'failed'

export interface MaterialDocument {
  id: string
  kind: 'file' | 'link'
  title: string
  collection: string
  filename: string | null
  media_type: string | null
  size_bytes: number
  url: string | null
  description: string
  status: DocumentStatus
  error: string | null
  chunk_count: number
  created_at: string
  updated_at: string
}

export interface UploadResult {
  filename: string
  document: MaterialDocument | null
  duplicate: boolean
  error: string | null
}

export interface UploadResponse {
  results: UploadResult[]
}
