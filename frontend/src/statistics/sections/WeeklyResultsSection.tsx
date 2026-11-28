import { formatDay, formatNumber, formatRate } from '../format'
import type { Rate } from '../types'

export interface WeekResult {
  /** Local date of the week's Monday. */
  weekStart: string
  accuracy: Rate
  answered: number
}

const bands = [
  { tone: 'good', label: '70% or more', test: (rate: number) => rate >= 0.7 },
  { tone: 'warning', label: '55–69%', test: (rate: number) => rate >= 0.55 },
  { tone: 'critical', label: 'Below 55%', test: () => true },
] as const

function toneFor(rate: number): string {
  return bands.find((band) => band.test(rate))?.tone ?? 'critical'
}

interface WeeklyResultsSectionProps {
  weeks: WeekResult[] | null
  failed: boolean
  onRetry: () => void
}

export function WeeklyResultsSection({ weeks, failed, onRetry }: WeeklyResultsSectionProps) {
  return (
    <section className="stats-card stats-weekly" aria-labelledby="weekly-title">
      <h2 id="weekly-title" className="stats-card__title">
        Knowledge check results by week
      </h2>

      {failed ? (
        <p role="alert">
          Weekly results could not be loaded.{' '}
          <button type="button" className="stats-link-button" onClick={onRetry}>
            Try again
          </button>
        </p>
      ) : weeks === null ? (
        <p className="stats-muted" role="status">
          Loading weekly results…
        </p>
      ) : (
        <>
          <ol className="stats-columns" aria-label="First-try accuracy per week">
            {weeks.map((week, index) => (
              <li key={week.weekStart} className="stats-columns__item">
                <span className="stats-columns__track">
                  {week.accuracy !== null && (
                    <span
                      className={`stats-columns__bar stats-tone--${toneFor(week.accuracy)}`}
                      style={{ height: `${Math.max(week.accuracy * 100, 2)}%` }}
                    />
                  )}
                  <span
                    className="stats-columns__value"
                    style={{ bottom: `calc(${(week.accuracy ?? 0) * 100}% + 6px)` }}
                  >
                    {week.accuracy === null ? 'No data' : formatRate(week.accuracy)}
                  </span>
                </span>
                <span className="stats-columns__label">W{index + 1}</span>
                <span className="stats-columns__sub">
                  {formatDay(week.weekStart)}
                  <span className="visually-hidden">
                    , {formatNumber(week.answered)} answers
                  </span>
                </span>
              </li>
            ))}
          </ol>
          <ul className="stats-legend">
            {bands.map((band) => (
              <li key={band.tone}>
                <span className={`stats-legend__swatch stats-tone--${band.tone}`} />
                {band.label}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}
