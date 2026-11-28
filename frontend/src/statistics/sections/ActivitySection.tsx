import { useLayoutEffect, useRef, useState, type RefObject } from 'react'
import { formatDay, formatNumber } from '../format'
import type { Activity, ActivityBucket, ActivityCounts } from '../types'

type Metric = keyof ActivityCounts

const metrics: { id: Metric; label: string }[] = [
  { id: 'student_prompt_count', label: 'Questions' },
  { id: 'active_students', label: 'Students' },
  { id: 'active_chats', label: 'Chats' },
]

const CHART_HEIGHT = 200
const MARGIN = { top: 12, right: 8, bottom: 26, left: 36 }

export function ActivitySection({ activity }: { activity: Activity }) {
  const [metric, setMetric] = useState<Metric>('student_prompt_count')
  const metricLabel = metrics.find((item) => item.id === metric)?.label ?? ''

  return (
    <section className="stats-card stats-activity" aria-labelledby="activity-title">
      <div className="stats-section-head">
        <h2 id="activity-title" className="stats-card__title">
          Student activity by week
        </h2>
        <div className="stats-segmented stats-segmented--small" role="radiogroup" aria-label="Chart shows">
          {metrics.map((item) => (
            <button
              key={item.id}
              type="button"
              role="radio"
              aria-checked={item.id === metric}
              className="stats-segmented__option"
              onClick={() => setMetric(item.id)}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>

      <BarChart
        series={activity.series}
        metric={metric}
        metricLabel={metricLabel}
        weekly={activity.bucket === 'week'}
      />

      <details className="stats-table-toggle">
        <summary>Show as table</summary>
        <div className="stats-table-wrap">
          <table className="stats-table">
            <thead>
              <tr>
                <th scope="col">{activity.bucket === 'week' ? 'Week of' : 'Date'}</th>
                <th scope="col" className="stats-num">Questions</th>
                <th scope="col" className="stats-num">Active students</th>
                <th scope="col" className="stats-num">Active chats</th>
              </tr>
            </thead>
            <tbody>
              {activity.series.map((row) => (
                <tr key={row.date}>
                  <td>{formatDay(row.date)}</td>
                  <td className="stats-num">{formatNumber(row.student_prompt_count)}</td>
                  <td className="stats-num">{formatNumber(row.active_students)}</td>
                  <td className="stats-num">{formatNumber(row.active_chats)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
      <p className="stats-muted stats-small">
        Questions are student messages to the AI tutor. Weeks start on Monday ({activity.timezone}).
      </p>
    </section>
  )
}

interface BarChartProps {
  series: ActivityBucket[]
  metric: Metric
  metricLabel: string
  weekly: boolean
}

function BarChart({ series, metric, metricLabel, weekly }: BarChartProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const width = useElementWidth(containerRef)
  const [hovered, setHovered] = useState<number | null>(null)

  if (series.length === 0) {
    return <p className="stats-muted">No activity in this period.</p>
  }

  const plotWidth = Math.max(0, width - MARGIN.left - MARGIN.right)
  const plotHeight = CHART_HEIGHT - MARGIN.top - MARGIN.bottom
  const maxValue = Math.max(...series.map((item) => item[metric]))
  const ticks = niceTicks(maxValue)
  const top = ticks[ticks.length - 1] || 1
  const slot = plotWidth / series.length
  const gap = Math.max(2, slot * 0.25)
  const barWidth = Math.max(1, slot - gap)
  const y = (value: number) => MARGIN.top + plotHeight - (value / top) * plotHeight
  const labelEvery = Math.ceil(series.length / Math.max(1, Math.floor(plotWidth / 56)))
  const active = hovered === null ? null : series[hovered]

  return (
    <div className="stats-chart" ref={containerRef}>
      {width > 0 && (
        <svg
          width={width}
          height={CHART_HEIGHT}
          role="img"
          aria-label={`${metricLabel} per ${weekly ? 'week' : 'day'}, peaking at ${formatNumber(maxValue)}`}
          onMouseLeave={() => setHovered(null)}
        >
          {ticks.map((tick) => (
            <g key={tick}>
              <line
                className={tick === 0 ? 'stats-chart__baseline' : 'stats-chart__grid'}
                x1={MARGIN.left}
                x2={MARGIN.left + plotWidth}
                y1={y(tick)}
                y2={y(tick)}
              />
              <text className="stats-chart__tick" x={MARGIN.left - 8} y={y(tick)} dy="0.32em" textAnchor="end">
                {formatNumber(tick)}
              </text>
            </g>
          ))}

          {series.map((item, index) => {
            const x = MARGIN.left + index * slot + gap / 2
            const value = item[metric]
            return (
              <g key={item.date}>
                <path
                  className="stats-chart__bar"
                  data-active={hovered === index || undefined}
                  d={roundedTopBar(x, y(value), barWidth, y(0) - y(value), Math.min(4, barWidth / 2))}
                />
                {index % labelEvery === 0 && (
                  <text
                    className="stats-chart__tick"
                    x={x + barWidth / 2}
                    y={CHART_HEIGHT - 8}
                    textAnchor="middle"
                  >
                    {formatDay(item.date)}
                  </text>
                )}
                <rect
                  className="stats-chart__hit"
                  x={MARGIN.left + index * slot}
                  y={MARGIN.top}
                  width={slot}
                  height={plotHeight}
                  onMouseEnter={() => setHovered(index)}
                />
              </g>
            )
          })}
        </svg>
      )}

      {active && hovered !== null && (
        <div
          className="stats-tooltip"
          style={{
            left: Math.min(
              Math.max(MARGIN.left + hovered * slot + slot / 2, 80),
              Math.max(80, width - 80),
            ),
          }}
        >
          <p className="stats-tooltip__title">
            {weekly ? `Week of ${formatDay(active.date)}` : formatDay(active.date)}
          </p>
          <dl>
            {metrics.map((item) => (
              <div key={item.id} data-current={item.id === metric || undefined}>
                <dt>{item.label}</dt>
                <dd>{formatNumber(active[item.id])}</dd>
              </div>
            ))}
          </dl>
        </div>
      )}
    </div>
  )
}

function useElementWidth(ref: RefObject<HTMLElement | null>): number {
  const [width, setWidth] = useState(0)
  useLayoutEffect(() => {
    const element = ref.current
    if (!element) return
    setWidth(element.clientWidth)
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(element)
    return () => observer.disconnect()
  }, [ref])
  return width
}

/** Up to five evenly spaced, round tick values from 0 to at least `max`. */
function niceTicks(max: number): number[] {
  if (max <= 0) return [0, 1]
  const rough = max / 4
  const magnitude = 10 ** Math.floor(Math.log10(rough))
  const step = Math.max(1, [1, 2, 5, 10].map((m) => m * magnitude).find((s) => s >= rough) ?? rough)
  const ticks: number[] = []
  for (let tick = 0; tick < max + step; tick += step) ticks.push(Math.round(tick))
  return ticks
}

function roundedTopBar(x: number, y: number, width: number, height: number, radius: number): string {
  if (height <= 0) return ''
  const r = Math.min(radius, height)
  return [
    `M${x},${y + height}`,
    `V${y + r}`,
    `Q${x},${y} ${x + r},${y}`,
    `H${x + width - r}`,
    `Q${x + width},${y} ${x + width},${y + r}`,
    `V${y + height}`,
    'Z',
  ].join(' ')
}
