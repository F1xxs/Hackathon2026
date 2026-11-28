import type { Period, Rate } from './types'

const numberFormat = new Intl.NumberFormat('en-GB')

export function formatNumber(value: number): string {
  return numberFormat.format(value)
}

/** Rates arrive as 0–1; `null` means there was nothing to divide by. */
export function formatRate(rate: Rate): string {
  return rate === null ? 'No data' : `${Math.round(rate * 100)}%`
}

/** Difference between two rates in percentage points, e.g. "+4%". */
export function formatRateDelta(current: Rate, previous: Rate): string | null {
  if (current === null || previous === null) return null
  const points = Math.round((current - previous) * 100)
  return `${points > 0 ? '+' : points < 0 ? '−' : '±'}${Math.abs(points)}%`
}

export function formatDay(isoDate: string): string {
  return new Date(`${isoDate}T00:00:00`).toLocaleDateString('en-GB', {
    day: 'numeric',
    month: 'short',
  })
}

export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString('en-GB', {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export const weekOptions = [4, 5, 8] as const
export type WeekCount = (typeof weekOptions)[number]

/**
 * The last `weeks` calendar weeks including the current one, from Monday at
 * local midnight (inclusive) to next Monday (exclusive).
 */
export function periodForWeeks(weeks: number, now = new Date()): Period {
  const mondayOffset = (now.getDay() + 6) % 7
  const nextMonday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - mondayOffset + 7)
  const from = new Date(nextMonday)
  from.setDate(from.getDate() - weeks * 7)
  return { from: from.toISOString(), to: nextMonday.toISOString() }
}

/** The period of the same length that ends where `period` starts. */
export function previousPeriod(period: Period): Period {
  const from = new Date(period.from)
  const to = new Date(period.to)
  const days = Math.round((to.getTime() - from.getTime()) / 86_400_000)
  const previousFrom = new Date(from)
  previousFrom.setDate(previousFrom.getDate() - days)
  return { from: previousFrom.toISOString(), to: period.from }
}

/** One period per week bucket (local date of its Monday), clipped to `period`. */
export function weekPeriods(period: Period, weekStarts: string[]): Period[] {
  return weekStarts.map((date) => {
    const start = new Date(`${date}T00:00:00`)
    const end = new Date(start)
    end.setDate(end.getDate() + 7)
    const from = Math.max(start.getTime(), new Date(period.from).getTime())
    const to = Math.min(end.getTime(), new Date(period.to).getTime())
    return { from: new Date(from).toISOString(), to: new Date(to).toISOString() }
  })
}

export function browserTimezone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
}
