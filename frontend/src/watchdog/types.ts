export interface ChangedRange {
  start_line: number
  end_line: number
}

export interface TutorHint {
  type: 'tutor_hint'
  version: 1
  event_id: string
  hint_id: string
  hint_version: number
  project_id: string
  session_id: string
  path: string
  revision: number
  content_hash: string
  range: ChangedRange
  message: string
  verification: 'verified'
  created_at: string
  promoted: boolean
}

export interface ClearHint {
  type: 'clear_hint'
  version: 1
  event_id: string
  hint_id: string
  hint_version: number
  project_id: string
  session_id: string
  path: string
  revision: number
  content_hash: string
  range: ChangedRange
  reason: string
  verification: 'resolved' | 'dismissed'
}

export interface WatchdogSettings {
  enabled: boolean
  triage_model: string
  cooldown_seconds: number
}

export type HintEvent = TutorHint | ClearHint | { type: 'snapshot'; items: TutorHint[] }
