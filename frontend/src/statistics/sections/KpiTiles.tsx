import { formatNumber, formatRate, formatRateDelta } from '../format'
import type { Dashboard, Insights, Rate } from '../types'

interface KpiTilesProps {
  dashboard: Dashboard
  insights: Insights
  previousAccuracy: Rate
}

export function KpiTiles({ dashboard, insights, previousAccuracy }: KpiTilesProps) {
  const accuracy = dashboard.tests.summary.first_attempt.accuracy
  const delta = formatRateDelta(accuracy, previousAccuracy)
  const deltaTone =
    accuracy !== null && previousAccuracy !== null && accuracy < previousAccuracy ? 'down' : 'up'
  const thisWeek = dashboard.activity.series.at(-1)
  const attention = insights.status === 'ready' ? insights.topics_needing_attention : []

  return (
    <dl className="stats-kpis">
      <div className="stats-card stats-kpi">
        <dt>Avg knowledge check</dt>
        <dd className="stats-kpi__value">{formatRate(accuracy)}</dd>
        <dd>
          {delta ? (
            <span className={`stats-chip stats-chip--${deltaTone}`}>{delta} vs previous period</span>
          ) : (
            <span className="stats-chip stats-chip--plain">First-try answers</span>
          )}
        </dd>
      </div>

      <div className="stats-card stats-kpi">
        <dt>Active students</dt>
        <dd className="stats-kpi__value">{formatNumber(dashboard.activity.summary.active_students)}</dd>
        {thisWeek && (
          <dd>
            <span className="stats-chip">{formatNumber(thisWeek.active_students)} this week</span>
          </dd>
        )}
      </div>

      <div className="stats-card stats-kpi">
        <dt>Questions asked to AI</dt>
        <dd className="stats-kpi__value">
          {formatNumber(dashboard.activity.summary.student_prompt_count)}
        </dd>
        {thisWeek && (
          <dd>
            <span className="stats-chip">
              {formatNumber(thisWeek.student_prompt_count)} this week
            </span>
          </dd>
        )}
      </div>

      <div className="stats-card stats-kpi">
        <dt>Topics need attention</dt>
        <dd className="stats-kpi__value">
          {insights.status === 'ready' ? formatNumber(attention.length) : '—'}
        </dd>
        <dd>
          {attention.length > 0 ? (
            <span className="stats-chip stats-chip--warning">
              {attention.map((topic) => topic.topic_name).join(', ')}
            </span>
          ) : (
            <span className="stats-chip stats-chip--plain">
              {insights.status === 'ready' ? 'None this period' : 'Waiting for AI summary'}
            </span>
          )}
        </dd>
      </div>
    </dl>
  )
}
