import { useCallback, useEffect, useState } from 'react'
import type { PageOptions } from './api'
import type { AnalyticsResponse, Page, StatsQuery } from './types'

type Endpoint<T> = (
  query: StatsQuery,
  page: PageOptions,
  options: { signal?: AbortSignal },
) => Promise<AnalyticsResponse<Page<T>>>

type Status = 'loading' | 'ready' | 'loadingMore' | 'error'

interface ListState<T> {
  key: string
  items: T[]
  cursor: string | null
  status: Status
}

interface PagedList<T> {
  items: T[]
  hasMore: boolean
  status: Status
  loadMore: () => void
  retry: () => void
}

/**
 * Loads a cursor-paginated analytics list filtered by topic. When `initial`
 * is given (the first page from the combined dashboard), the unfiltered view
 * uses it instead of a second request.
 */
export function usePagedList<T>(
  endpoint: Endpoint<T>,
  query: StatsQuery,
  topicId: string,
  initial?: Page<T>,
): PagedList<T> {
  const [attempt, setAttempt] = useState(0)
  const [stored, setStored] = useState<ListState<T> | null>(null)

  // State saved for another query, topic, or attempt is stale; derive the
  // current view from the inputs instead.
  const key = [query.subjectId, query.period.from, query.period.to, topicId, attempt].join('|')
  const useInitial = Boolean(initial) && !topicId
  const current: ListState<T> =
    stored?.key === key
      ? stored
      : useInitial && initial
        ? { key, items: initial.items, cursor: initial.next_cursor, status: 'ready' }
        : { key, items: [], cursor: null, status: 'loading' }

  useEffect(() => {
    if (useInitial) return
    const controller = new AbortController()
    endpoint(query, { topicId: topicId || undefined }, { signal: controller.signal })
      .then((response) => {
        setStored({
          key,
          items: response.data.items,
          cursor: response.data.next_cursor,
          status: 'ready',
        })
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setStored({ key, items: [], cursor: null, status: 'error' })
        }
      })
    return () => controller.abort()
  }, [endpoint, query, topicId, key, useInitial])

  const { items, cursor } = current
  const loadMore = useCallback(() => {
    if (!cursor) return
    setStored({ key, items, cursor, status: 'loadingMore' })
    endpoint(query, { topicId: topicId || undefined, cursor }, {})
      .then((response) => {
        setStored({
          key,
          items: [...items, ...response.data.items],
          cursor: response.data.next_cursor,
          status: 'ready',
        })
      })
      .catch(() => setStored({ key, items, cursor, status: 'error' }))
  }, [endpoint, query, topicId, key, items, cursor])

  const retry = useCallback(() => setAttempt((value) => value + 1), [])

  return { items, hasMore: cursor !== null, status: current.status, loadMore, retry }
}
