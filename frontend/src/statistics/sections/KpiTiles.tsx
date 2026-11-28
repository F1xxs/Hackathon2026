import type { ReactNode } from 'react'
import { Icon, type IconName } from '../../Icons'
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
    <ul className="stats-kpis">
      <Tile
        icon="test"
        label="Avg knowledge check"
        value={formatRate(accuracy)}
        note={
          delta ? (
            <span className={`stats-chip stats-chip--${deltaTone}`}>{delta} vs previous period</span>
          ) : (
            <span className="stats-chip">First-try answers</span>
          )
        }
      />
      <Tile
        icon="leaf"
        label="Active students"
        value={formatNumber(dashboard.activity.summary.active_students)}
        note={
          thisWeek && (
            <span className="stats-chip">{formatNumber(thisWeek.active_students)} this week</span>
          )
        }
      />
      <Tile
        icon="message"
        label="Questions asked to AI"
        value={formatNumber(dashboard.activity.summary.student_prompt_count)}
        note={
          thisWeek && (
            <span className="stats-chip">
              {formatNumber(thisWeek.student_prompt_count)} this week
            </span>
          )
        }
      />
      <Tile
        icon="bookmark"
        label="Topics need attention"
        value={insights.status === 'ready' ? formatNumber(attention.length) : '—'}
        note={
          attention.length > 0 ? (
            <span className="stats-chip stats-chip--warning">
              {attention.map((topic) => topic.topic_name).join(', ')}
            </span>
          ) : (
            <span className="stats-chip">
              {insights.status === 'ready' ? 'None this period' : 'Waiting for AI summary'}
            </span>
          )
        }
      />
    </ul>
  )
}

/** Built like the site's subject cards: icon tile, label, value. */
function Tile({
  icon,
  label,
  value,
  note,
}: {
  icon: IconName
  label: string
  value: string
  note: ReactNode
}) {
  return (
    <li className="stats-card stats-kpi">
      <div className="card-icon-row">
        <span className="card-icon">
          <Icon name={icon} />
        </span>
      </div>
      <p className="stats-kpi__label">{label}</p>
      <p className="stats-kpi__value">{value}</p>
      {note && <p>{note}</p>}
    </li>
  )
}
