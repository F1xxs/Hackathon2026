import type { ClearHint, HintEvent, TutorHint } from './types.ts'

export interface HintState {
  items: TutorHint[]
  cleared: Record<string, number>
}

export function emptyHints(): HintState {
  return { items: [], cleared: {} }
}

export function updateHints(state: HintState, event: HintEvent, projectId: string): HintState {
  if (event.type === 'snapshot') {
    return { items: event.items.filter(hint => hint.project_id === projectId), cleared: {} }
  }
  if (event.project_id !== projectId) return state
  if (event.type === 'clear_hint') {
    return {
      items: state.items.filter(hint => hint.hint_id !== event.hint_id || hint.hint_version > event.hint_version),
      cleared: { ...state.cleared, [event.hint_id]: Math.max(state.cleared[event.hint_id] ?? -1, event.hint_version) },
    }
  }
  if ((state.cleared[event.hint_id] ?? -1) >= event.hint_version) return state
  const previous = state.items.find(hint => hint.hint_id === event.hint_id)
  if (previous && previous.hint_version >= event.hint_version) return state
  return { ...state, items: [...state.items.filter(hint => hint.hint_id !== event.hint_id), event] }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function isRange(value: unknown): boolean {
  return isRecord(value) && Number.isSafeInteger(value.start_line) && Number.isSafeInteger(value.end_line)
    && Number(value.start_line) >= 1 && Number(value.end_line) >= Number(value.start_line)
}

function isHint(value: unknown): value is TutorHint {
  return isRecord(value) && value.type === 'tutor_hint' && value.version === 1
    && typeof value.event_id === 'string' && typeof value.hint_id === 'string'
    && Number.isSafeInteger(value.hint_version) && Number(value.hint_version) >= 1
    && typeof value.project_id === 'string' && typeof value.session_id === 'string'
    && typeof value.path === 'string' && Number.isSafeInteger(value.revision)
    && typeof value.content_hash === 'string' && isRange(value.range)
    && typeof value.message === 'string' && value.verification === 'verified'
    && typeof value.created_at === 'string' && typeof value.promoted === 'boolean'
}

function isClear(value: unknown): value is ClearHint {
  return isRecord(value) && value.type === 'clear_hint' && value.version === 1
    && typeof value.event_id === 'string' && typeof value.hint_id === 'string'
    && Number.isSafeInteger(value.hint_version) && Number(value.hint_version) >= 1
    && typeof value.project_id === 'string' && typeof value.session_id === 'string'
    && typeof value.path === 'string' && Number.isSafeInteger(value.revision)
    && typeof value.content_hash === 'string' && isRange(value.range)
    && typeof value.reason === 'string' && (value.verification === 'resolved' || value.verification === 'dismissed')
}

export function parseHintEvent(type: string, data: string): HintEvent {
  const value: unknown = JSON.parse(data)
  if (type === 'snapshot' && isRecord(value) && Array.isArray(value.items) && value.items.every(isHint)) {
    return { type: 'snapshot', items: value.items }
  }
  if (type === 'tutor_hint' && isHint(value)) return value
  if (type === 'clear_hint' && isClear(value)) return value
  throw new Error('The project hint update could not be read.')
}
