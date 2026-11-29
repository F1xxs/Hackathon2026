import { useEffect, useMemo, useState, type ReactNode } from 'react'
import './statistics.css'
import DeleteConfirmation from '../components/DeleteConfirmation'
import {
  DEFAULT_SUBJECT_ID,
  clearStatistics,
  fetchDashboard,
  fetchInsights,
  fetchSubjects,
  fetchTests,
  refreshInsights,
  StatsApiError,
  USE_MOCKS,
} from './api'
import {
  browserTimezone,
  formatDateTime,
  previousPeriod,
  weekPeriods,
} from './format'
import { DateRangeFilter } from './DateRangeFilter'
import { recentPeriod } from './dateRange'
import { ActivitySection } from './sections/ActivitySection'
import { AnalyticsAssistant } from './sections/AnalyticsAssistant'
import { ClustersSection } from './sections/ClustersSection'
import { InsightsSection } from './sections/InsightsSection'
import { KpiTiles } from './sections/KpiTiles'
import { TestQuestionsSection } from './sections/TestQuestionsSection'
import { TestsSection } from './sections/TestsSection'
import { TopicsSection } from './sections/TopicsSection'
import { WeeklyResultsSection, type WeekResult } from './sections/WeeklyResultsSection'
import type { AnalyticsResponse, Dashboard, Insights, Rate, StatsQuery, Subject, Period } from './types'

const INSIGHTS_FIRST_POLL_MS = 2_000
const INSIGHTS_MAX_POLL_MS = 5_000

type Tab = 'overview' | 'tests'

type SubjectsState =
  | { status: 'loading' }
  | { status: 'error'; error: unknown }
  | { status: 'ready'; subjects: Subject[] }

/**
 * Teacher statistics. The teacher first picks one of the subjects they
 * manage; every metric below is scoped to that subject.
 */
export function StatisticsPage({ csrfToken }: { csrfToken: string }) {
  const [subjectsState, setSubjectsState] = useState<SubjectsState>({ status: 'loading' })
  const [subjectsAttempt, setSubjectsAttempt] = useState(0)
  const [chosenId, setChosenId] = useState<string | null>(subjectFromUrl)
  const [period, setPeriod] = useState<Period>(() => recentPeriod(30))
  const [tab, setTab] = useState<Tab>('overview')
  const [revision, setRevision] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    fetchSubjects({ signal: controller.signal })
      .then((subjects) => setSubjectsState({ status: 'ready', subjects }))
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setSubjectsState({ status: 'error', error })
      })
    return () => controller.abort()
  }, [subjectsAttempt])

  const subjects = subjectsState.status === 'ready' ? subjectsState.subjects : []
  // Fall back to the configured or first subject when the URL names none
  // (or one the teacher cannot see).
  const subject =
    subjects.find((item) => item.id === chosenId) ??
    subjects.find((item) => item.id === DEFAULT_SUBJECT_ID) ??
    subjects[0] ??
    null

  function chooseSubject(id: string) {
    setChosenId(id)
    const url = new URL(window.location.href)
    url.searchParams.set('subject', id)
    window.history.replaceState(null, '', url)
  }

  return (
    <div className="stats">
      {/* Shared page classes from the site: same spacing, heading and buttons. */}
      <div className="subject-selection stats-main">
        <header className="subject-selection-heading stats-header">
          <div className="stats-header__title">
            <h1>Analytics</h1>
            <p>
              {subject ? `${subject.name}: ` : ''}collected by AI from test answers and student
              questions.
              {USE_MOCKS && <span className="stats-chip stats-chip--plain">Sample data</span>}
            </p>
          </div>

          <div className="stats-controls">
            {subjects.length > 0 && subject && (
              <label className="stats-dropdown stats-dropdown--subject">
                <span className="visually-hidden">Subject</span>
                <select value={subject.id} onChange={(event) => chooseSubject(event.target.value)}>
                  {subjects.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <div className="stats-tabs" role="tablist" aria-label="Statistics view">
              <TabButton id="overview" current={tab} onSelect={setTab}>
                Overview by week
              </TabButton>
              <TabButton id="tests" current={tab} onSelect={setTab}>
                Tests &amp; topics
              </TabButton>
            </div>
            <DateRangeFilter period={period} onChange={setPeriod} />
          </div>
        </header>

        {subjectsState.status === 'loading' && (
          <p className="catalog-state" role="status">
            Loading your subjects…
          </p>
        )}

        {subjectsState.status === 'error' && (
          <ErrorPanel
            error={subjectsState.error}
            fallback="Your subjects could not be loaded. Check that the backend is running."
            onRetry={() => setSubjectsAttempt((value) => value + 1)}
          />
        )}

        {subjectsState.status === 'ready' && !subject && (
          <p className="catalog-state">
            You do not manage any subjects yet. Statistics appear here once a subject is assigned
            to you.
          </p>
        )}

        {subject && (
          // A new key per subject resets filters, lists, and loaded data.
          <>
            {!USE_MOCKS && <StatisticsCleanup key={subject.id} subject={subject} csrfToken={csrfToken} onCleared={() => setRevision(value => value + 1)} />}
            <SubjectDashboard key={`${subject.id}:${revision}`} subjectId={subject.id} period={period} tab={tab} csrfToken={csrfToken} />
            {/* A new conversation per subject and period: answers are tied to that data. */}
            <AnalyticsAssistant key={`${subject.id}:${period.from}:${period.to}:${revision}`} subjectId={subject.id} subjectName={subject.name} period={period} csrfToken={csrfToken} />
          </>
        )}
      </div>
    </div>
  )
}

function StatisticsCleanup({ subject, csrfToken, onCleared }: {
  subject: Subject; csrfToken: string; onCleared: () => void
}) {
  const [date, setDate] = useState('')
  const [cutoff, setCutoff] = useState<string | null>(null)
  const [notice, setNotice] = useState('')
  const [maxDate] = useState(() => {
    const today = new Date()
    return `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`
  })
  return <>
    <details className="stats-cleanup">
      <summary>Manage saved statistics</summary>
      <p>Exclude student questions and tests presented before a date from this subject’s statistics, including answers to those tests. Student chat history stays available.</p>
      <form onSubmit={event => {
        event.preventDefault()
        setNotice('')
        setCutoff(new Date(`${date}T00:00:00`).toISOString())
      }}>
        <label>Before date (your local time)<input type="date" required max={maxDate} value={date} onChange={event => setDate(event.target.value)} /></label>
        <button type="submit" className="text-button" disabled={!date}>Clear old statistics</button>
        <button type="button" className="text-button" onClick={() => {
          setNotice('')
          setCutoff(new Date().toISOString())
        }}>Clear all collected statistics</button>
      </form>
      {notice && <p role="status">{notice}</p>}
    </details>
    {cutoff && <DeleteConfirmation kind="statistics" name={subject.name}
      description={`Statistics before ${formatDateTime(cutoff)} will be excluded from all dashboard periods. Answers to tests presented before that time will also be excluded. Student chats are kept.`}
      onCancel={() => setCutoff(null)} onConfirm={async () => {
        await clearStatistics(subject.id, cutoff, csrfToken)
        setNotice('Old statistics cleared.')
        onCleared()
        return true
      }} />}
  </>
}

function subjectFromUrl(): string | null {
  return new URLSearchParams(window.location.search).get('subject')
}

type LoadState =
  | { status: 'loading' }
  | { status: 'error'; error: unknown }
  | { status: 'ready'; response: AnalyticsResponse<Dashboard> }

/** Weekly test results plus the accuracy of the period before the selected one. */
interface Trend {
  weeks: WeekResult[]
  previousAccuracy: Rate
}

/** A result remembered together with the request it answers. */
interface Keyed<T> {
  key: string
  value: T
}

interface SubjectDashboardProps {
  subjectId: string
  period: Period
  tab: Tab
  csrfToken: string
}

function SubjectDashboard({ subjectId, period, tab, csrfToken }: SubjectDashboardProps) {
  const [reloadKey, setReloadKey] = useState(0)
  const [result, setResult] = useState<Keyed<LoadState> | null>(null)
  const [trend, setTrend] = useState<Keyed<Trend | 'error'> | null>(null)
  const [polledInsights, setPolledInsights] = useState<Keyed<Insights> | null>(null)

  const query = useMemo<StatsQuery>(
    () => ({
      subjectId,
      period,
      bucket: 'week',
      timezone: browserTimezone(),
    }),
    [subjectId, period],
  )
  const requestKey = `${period.from}|${period.to}|${reloadKey}`

  useEffect(() => {
    const controller = new AbortController()
    fetchDashboard(query, { signal: controller.signal })
      .then((response) => setResult({ key: requestKey, value: { status: 'ready', response } }))
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setResult({ key: requestKey, value: { status: 'error', error } })
        }
      })
    return () => controller.abort()
  }, [query, requestKey])

  // A result for an earlier filter choice is stale, so show loading instead.
  const state: LoadState = result?.key === requestKey ? result.value : { status: 'loading' }
  const dashboard = state.status === 'ready' ? state.response.data : null
  const insights =
    polledInsights?.key === requestKey ? polledInsights.value : (dashboard?.insights ?? null)
  const currentTrend = trend?.key === requestKey ? trend.value : null

  // Weekly results reuse the tests endpoint once per week bucket, plus once
  // for the previous period to compare against.
  const weekStarts = dashboard?.activity.series.map((bucket) => bucket.date).join(',') ?? ''
  useEffect(() => {
    if (!weekStarts) return
    const controller = new AbortController()
    const options = { signal: controller.signal }
    const starts = weekStarts.split(',')
    Promise.all([
      Promise.all(weekPeriods(query.period, starts).map((period) => fetchTests(query, period, options))),
      fetchTests(query, previousPeriod(query.period), options),
    ])
      .then(([weekly, previous]) => {
        setTrend({
          key: requestKey,
          value: {
            weeks: weekly.map((response, index) => ({
              weekStart: starts[index],
              accuracy: response.data.summary.first_attempt.accuracy,
              answered: response.data.summary.answered_count,
            })),
            previousAccuracy: previous.data.summary.first_attempt.accuracy,
          },
        })
      })
      .catch(() => {
        if (!controller.signal.aborted) setTrend({ key: requestKey, value: 'error' })
      })
    return () => controller.abort()
  }, [query, requestKey, weekStarts])

  // The AI summary may still be generating while every other metric is ready.
  // Check soon, then back off, so a summary that takes a few seconds shows quickly.
  const insightsPending = insights?.status === 'pending'
  useEffect(() => {
    if (!insightsPending) return
    const controller = new AbortController()
    let delay = INSIGHTS_FIRST_POLL_MS
    let timer = 0
    const poll = () => {
      timer = window.setTimeout(() => {
        fetchInsights(query, { signal: controller.signal })
          .then((response) => setPolledInsights({ key: requestKey, value: response.data }))
          .catch(() => {
            // Keep showing the pending state; the next check retries.
          })
          .finally(() => {
            if (controller.signal.aborted) return
            delay = Math.min(delay * 1.3, INSIGHTS_MAX_POLL_MS)
            poll()
          })
      }, delay)
    }
    poll()
    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [insightsPending, query, requestKey])
  // Lets a teacher retry right away after a failed summary, instead of
  // waiting out the normal stale-retry cooldown.
  const [insightsRefreshing, setInsightsRefreshing] = useState(false)
  const [insightsRefreshError, setInsightsRefreshError] = useState('')
  function generateSuggestions() {
    if (insightsRefreshing) return
    setInsightsRefreshing(true)
    setInsightsRefreshError('')
    refreshInsights(query, csrfToken)
      .then((response) => setPolledInsights({ key: requestKey, value: response.data }))
      .catch((error: unknown) => {
        setInsightsRefreshError(error instanceof Error ? error.message : 'Could not start a new summary. Try again.')
      })
      .finally(() => setInsightsRefreshing(false))
  }

  // Animate the summary only when it finished generating while this page was open.
  const insightsArrivedLive =
    dashboard?.insights.status === 'pending' && polledInsights?.key === requestKey && polledInsights.value.status !== 'pending'

  const topicNames = useMemo(
    () => new Map(dashboard?.topics.items.map((topic) => [topic.topic_id, topic.name]) ?? []),
    [dashboard],
  )
  const reload = () => setReloadKey((key) => key + 1)

  return (
    <>
      {state.status === 'loading' && (
        <p className="catalog-state" role="status">
          Loading statistics…
        </p>
      )}

      {state.status === 'error' && (
        <ErrorPanel
          error={state.error}
          fallback="The statistics could not be loaded. Check that the backend is running."
          onRetry={reload}
        />
      )}

      {dashboard && tab === 'overview' && (
        <main id="panel-overview" role="tabpanel" aria-labelledby="tab-overview" className="stats-grid">
          <KpiTiles
            dashboard={dashboard}
            insights={insights ?? dashboard.insights}
            previousAccuracy={
              currentTrend && currentTrend !== 'error' ? currentTrend.previousAccuracy : null
            }
          />
          <WeeklyResultsSection
            weeks={currentTrend && currentTrend !== 'error' ? currentTrend.weeks : null}
            failed={currentTrend === 'error'}
            onRetry={reload}
          />
          <TopicsSection topics={dashboard.topics} />
          <InsightsSection
            insights={insights ?? dashboard.insights}
            topicNames={topicNames}
            animate={insightsArrivedLive}
            onGenerateSuggestions={generateSuggestions}
            generating={insightsRefreshing}
            generateError={insightsRefreshError}
          />
          <ClustersSection
            query={query}
            initialPage={dashboard.question_clusters}
            topics={dashboard.topics.items}
          />
          <ActivitySection activity={dashboard.activity} />
        </main>
      )}

      {dashboard && tab === 'tests' && (
        <main id="panel-tests" role="tabpanel" aria-labelledby="tab-tests" className="stats-grid">
          <TestsSection tests={dashboard.tests} />
          <TestQuestionsSection query={query} topics={dashboard.topics.items} topicNames={topicNames} />
        </main>
      )}

      {state.status === 'ready' && (
        <p className="stats-updated">Updated {formatDateTime(state.response.updated_at)}</p>
      )}
    </>
  )
}

function TabButton({
  id,
  current,
  onSelect,
  children,
}: {
  id: Tab
  current: Tab
  onSelect: (tab: Tab) => void
  children: ReactNode
}) {
  return (
    <button
      type="button"
      role="tab"
      id={`tab-${id}`}
      aria-selected={current === id}
      aria-controls={`panel-${id}`}
      className="stats-tabs__tab"
      onClick={() => onSelect(id)}
    >
      {children}
    </button>
  )
}

function ErrorPanel({
  error,
  fallback,
  onRetry,
}: {
  error: unknown
  fallback: string
  onRetry: () => void
}) {
  let message = fallback
  if (error instanceof StatsApiError) {
    if (error.status === 401) message = 'Sign in as a teacher to see these statistics.'
    else if (error.status === 403 || error.status === 404)
      message = 'You do not have access to statistics for this subject.'
    else message = error.message
  }
  return (
    <div className="catalog-state" role="alert">
      <p className="catalog-error">{message}</p>
      <button type="button" className="primary-button" onClick={onRetry}>
        Try again
      </button>
    </div>
  )
}
