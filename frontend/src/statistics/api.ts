// Data access for the teacher dashboard. Uses the authenticated API by default;
// set VITE_STATS_SOURCE=mock for a local design preview.

import { buildMockActivity, buildMockTests } from './mockData'
import { getSubjectMock, mockSubjects } from './mockSubjects'
import { apiRequest, NGROK_BYPASS_HEADERS } from '../api/http'
import { browserTimezone } from './format'
import type {
  AnalyticsResponse,
  Dashboard,
  Insights,
  Page,
  Period,
  QuestionCluster,
  QuestionStats,
  StatsQuery,
  Subject,
  Tests,
} from './types'

export const USE_MOCKS = import.meta.env.VITE_STATS_SOURCE === 'mock'
/** Optional subject to open first when the URL does not name one. */
export const DEFAULT_SUBJECT_ID: string | undefined = import.meta.env.VITE_STATS_SUBJECT_ID || undefined
export const PAGE_SIZE = 20

export async function clearStatistics(subjectId: string, before: string, csrfToken: string): Promise<void> {
  await apiRequest(`/api/subjects/${encodeURIComponent(subjectId)}/analytics?${new URLSearchParams({ before })}`, {
    method: 'DELETE', csrfToken,
  })
}

export interface AssistantTurn {
  role: 'user' | 'assistant'
  content: string
}

/**
 * Teacher-only chat about this subject's statistics for `period`. The backend
 * answers from aggregated data only; the client keeps the conversation.
 */
export async function askAnalyticsAssistant(
  subjectId: string,
  period: Period,
  messages: AssistantTurn[],
  csrfToken: string,
  signal?: AbortSignal,
): Promise<string> {
  if (USE_MOCKS) {
    await delay(900, signal)
    return 'In this sample, **Derivatives** needs the most attention: first-try accuracy is lowest there and the chain rule is the most frequent question. Consider a short worked example on recognising composite functions.'
  }
  const search = new URLSearchParams({ from: period.from, to: period.to })
  const reply = await apiRequest<{ content: string }>(
    `/api/subjects/${encodeURIComponent(subjectId)}/analytics/assistant?${search}`,
    { method: 'POST', body: { messages, timezone: browserTimezone() }, csrfToken, signal },
  )
  return reply.content
}

export class StatsApiError extends Error {
  status: number
  code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.name = 'StatsApiError'
    this.status = status
    this.code = code
  }
}

export interface PageOptions {
  topicId?: string
  cursor?: string | null
  limit?: number
}

interface RequestOptions {
  signal?: AbortSignal
}

/** Subjects the signed-in teacher manages (GET /api/subjects). */
export async function fetchSubjects(options: RequestOptions = {}): Promise<Subject[]> {
  if (USE_MOCKS) {
    await delay(200, options.signal)
    return mockSubjects
  }
  const subjects: Subject[] = []
  let cursor: string | null = null
  do {
    const search = new URLSearchParams({ limit: '100' })
    if (cursor) search.set('cursor', cursor)
    const response = await fetch(`/api/subjects?${search}`, {
      headers: { Accept: 'application/json', ...NGROK_BYPASS_HEADERS },
      signal: options.signal,
    })
    if (!response.ok) throw await toError(response)
    const page = (await response.json()) as Page<Subject>
    subjects.push(...page.items)
    cursor = page.next_cursor
  } while (cursor)
  return subjects
}

export function fetchDashboard(
  query: StatsQuery,
  options: RequestOptions = {},
): Promise<AnalyticsResponse<Dashboard>> {
  if (USE_MOCKS) {
    const mock = getSubjectMock(query.subjectId)
    return mockResponse(query, {
      topics: mock.topics,
      question_clusters: paginate(mock.clusters, {}),
      tests: mock.tests,
      activity: mockActivity(query),
      insights: mock.insights,
    }, options.signal)
  }
  return request(query, 'dashboard', { bucket: query.bucket, timezone: query.timezone }, options)
}

export function fetchQuestionClusters(
  query: StatsQuery,
  page: PageOptions,
  options: RequestOptions = {},
): Promise<AnalyticsResponse<Page<QuestionCluster>>> {
  if (USE_MOCKS) {
    return mockResponse(query, paginate(getSubjectMock(query.subjectId).clusters, page), options.signal)
  }
  return request(query, 'analytics/question-clusters', pageParams(page), options)
}

export function fetchTestQuestions(
  query: StatsQuery,
  page: PageOptions,
  options: RequestOptions = {},
): Promise<AnalyticsResponse<Page<QuestionStats>>> {
  if (USE_MOCKS) {
    return mockResponse(query, paginate(getSubjectMock(query.subjectId).testQuestions, page), options.signal)
  }
  return request(query, 'analytics/tests/questions', pageParams(page), options)
}

/**
 * Aggregate test results. Used per week and for the previous period, so the
 * caller passes the period to ask about explicitly.
 */
export function fetchTests(
  query: StatsQuery,
  period: Period,
  options: RequestOptions = {},
): Promise<AnalyticsResponse<Tests>> {
  const scoped = { ...query, period }
  if (USE_MOCKS) {
    return mockResponse(
      scoped,
      buildMockTests(new Date(period.from), new Date(period.to), salt(query.subjectId)),
      options.signal,
    )
  }
  return request(scoped, 'analytics/tests', {}, options)
}

export function fetchInsights(
  query: StatsQuery,
  options: RequestOptions = {},
): Promise<AnalyticsResponse<Insights>> {
  if (USE_MOCKS) {
    return mockResponse(query, getSubjectMock(query.subjectId).insights, options.signal)
  }
  return request(query, 'analytics/insights', {}, options)
}

/**
 * Asks for a fresh AI teaching summary right away, instead of waiting out the
 * normal stale-retry cooldown. Returns the summary as 'pending'; the caller
 * polls fetchInsights (as it already does for a summary still generating).
 */
export function refreshInsights(
  query: StatsQuery,
  csrfToken: string,
  options: RequestOptions = {},
): Promise<AnalyticsResponse<Insights>> {
  if (USE_MOCKS) {
    return mockResponse(query, { ...getSubjectMock(query.subjectId).insights, status: 'pending' as const }, options.signal)
  }
  const search = new URLSearchParams({ from: query.period.from, to: query.period.to })
  return apiRequest<AnalyticsResponse<Insights>>(
    `/api/subjects/${encodeURIComponent(query.subjectId)}/analytics/insights/refresh?${search}`,
    { method: 'POST', csrfToken, signal: options.signal },
  )
}

async function request<T>(
  query: StatsQuery,
  path: string,
  params: Record<string, string | number | undefined>,
  options: RequestOptions,
): Promise<AnalyticsResponse<T>> {
  const search = new URLSearchParams({ from: query.period.from, to: query.period.to })
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') search.set(key, String(value))
  }
  const url = `/api/subjects/${encodeURIComponent(query.subjectId)}/${path}?${search}`

  const response = await fetch(url, {
    headers: { Accept: 'application/json', ...NGROK_BYPASS_HEADERS },
    signal: options.signal,
  })
  if (!response.ok) throw await toError(response)
  return (await response.json()) as AnalyticsResponse<T>
}

async function toError(response: Response): Promise<StatsApiError> {
  try {
    const body = (await response.json()) as { error?: { code?: string; message?: string } }
    if (body.error?.message) {
      return new StatsApiError(response.status, body.error.code ?? 'error', body.error.message)
    }
  } catch {
    // The body was not JSON; fall back to the status text below.
  }
  return new StatsApiError(response.status, 'http_error', response.statusText || 'Request failed')
}

function pageParams(page: PageOptions): Record<string, string | number | undefined> {
  return {
    topic_id: page.topicId,
    cursor: page.cursor ?? undefined,
    limit: page.limit ?? PAGE_SIZE,
  }
}

// --- Mock helpers ---------------------------------------------------------

/** Varies generated mock numbers between subjects. */
function salt(subjectId: string): number {
  return [...subjectId].reduce((sum, char) => sum + char.charCodeAt(0), 0)
}

function delay(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(resolve, ms)
    signal?.addEventListener('abort', () => {
      clearTimeout(timer)
      reject(new DOMException('Aborted', 'AbortError'))
    })
  })
}

function mockActivity(query: StatsQuery) {
  return buildMockActivity(
    new Date(query.period.from),
    new Date(query.period.to),
    query.bucket,
    query.timezone,
    salt(query.subjectId),
  )
}

/** Cursor-based pagination over a list; the mock cursor is the next offset. */
function paginate<T extends { topic_id: string }>(items: T[], page: PageOptions): Page<T> {
  const filtered = page.topicId ? items.filter((item) => item.topic_id === page.topicId) : items
  const offset = page.cursor ? Number(page.cursor) : 0
  const limit = page.limit ?? PAGE_SIZE
  const next = offset + limit
  return {
    items: filtered.slice(offset, next),
    next_cursor: next < filtered.length ? String(next) : null,
  }
}

function mockResponse<T>(
  query: StatsQuery,
  data: T,
  signal?: AbortSignal,
): Promise<AnalyticsResponse<T>> {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      resolve({
        subject_id: query.subjectId,
        period: query.period,
        updated_at: new Date().toISOString(),
        data,
      })
    }, 350)
    signal?.addEventListener('abort', () => {
      clearTimeout(timer)
      reject(new DOMException('Aborted', 'AbortError'))
    })
  })
}
