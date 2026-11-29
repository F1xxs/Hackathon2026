import type { Period } from './types'

export function localDate(date: Date): string {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
}

/** Date inputs are local calendar dates; the selected end day is inclusive. */
export function periodForDates(from: string, to: string): Period | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(from) || !/^\d{4}-\d{2}-\d{2}$/.test(to) || from > to) return null
  const start = new Date(`${from}T00:00:00`)
  const end = new Date(`${to}T00:00:00`)
  if (!Number.isFinite(start.getTime()) || !Number.isFinite(end.getTime()) || localDate(start) !== from || localDate(end) !== to) return null
  end.setDate(end.getDate() + 1)
  return { from: start.toISOString(), to: end.toISOString() }
}

export function recentPeriod(days: number, now = new Date()): Period {
  const start = new Date(now)
  start.setDate(start.getDate() - days + 1)
  return periodForDates(localDate(start), localDate(now))!
}

export function inclusiveEndDate(period: Period): string {
  const end = new Date(period.to)
  end.setDate(end.getDate() - 1)
  return localDate(end)
}
