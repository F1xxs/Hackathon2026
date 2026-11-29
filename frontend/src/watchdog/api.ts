import { apiRequest } from '../api/http'
import type { TutorHint, WatchdogSettings } from './types'

export function hintPath(projectId: string): string {
  return `/api/remote-connect/projects/${encodeURIComponent(projectId)}/hints`
}

export function settingsPath(projectId: string): string {
  return `/api/remote-connect/projects/${encodeURIComponent(projectId)}/watchdog`
}

export function listHints(projectId: string, signal?: AbortSignal): Promise<TutorHint[]> {
  return apiRequest<TutorHint[]>(hintPath(projectId), { signal })
}

export function getWatchdogSettings(projectId: string, signal?: AbortSignal): Promise<WatchdogSettings> {
  return apiRequest<WatchdogSettings>(settingsPath(projectId), { signal })
}

export function updateWatchdogSettings(
  projectId: string,
  update: Partial<WatchdogSettings>,
  csrfToken: string,
): Promise<WatchdogSettings> {
  return apiRequest<WatchdogSettings>(settingsPath(projectId), {
    method: 'PATCH', csrfToken, body: update,
  })
}

export function dismissHint(projectId: string, hintId: string, csrfToken: string): Promise<void> {
  return apiRequest<void>(`${hintPath(projectId)}/${encodeURIComponent(hintId)}/dismiss`, {
    method: 'POST', csrfToken,
  })
}

export function promoteHint(projectId: string, hintId: string, csrfToken: string): Promise<{ hint_id: string; chat_context: string; promoted_at: string }> {
  return apiRequest(`${hintPath(projectId)}/${encodeURIComponent(hintId)}/promote`, {
    method: 'POST', csrfToken,
  })
}
