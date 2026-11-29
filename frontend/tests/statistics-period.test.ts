import assert from 'node:assert/strict'
import { test } from 'node:test'
import { inclusiveEndDate, localDate, periodForDates, recentPeriod } from '../src/statistics/dateRange.ts'

test('presets include today and exactly 7, 14 or 30 calendar dates across month boundaries', () => {
  const today = new Date(2026, 2, 5, 16)
  for (const [days, expected] of [[7, '2026-02-27'], [14, '2026-02-20'], [30, '2026-02-04']] as const) {
    const period = recentPeriod(days, today)
    assert.equal(localDate(new Date(period.from)), expected)
    assert.equal(inclusiveEndDate(period), '2026-03-05')
    const end = new Date(period.to)
    assert.equal(localDate(end), '2026-03-06')
    assert.equal(end.getHours(), 0)
  }
})

test('a single-day range includes the entire selected day, including DST changes', () => {
  const period = periodForDates('2026-03-29', '2026-03-29')!
  assert.equal(new Date(period.from).getHours(), 0)
  assert.equal(new Date(period.to).getHours(), 0)
  assert.equal(localDate(new Date(period.to)), '2026-03-30')
  assert.equal(inclusiveEndDate(period), '2026-03-29')
})

test('missing, reversed and impossible dates cannot become an analytics query', () => {
  for (const [from, to] of [['', '2026-03-05'], ['2026-03-05', ''], ['2026-03-06', '2026-03-05'], ['2026-02-30', '2026-03-05'], ['invalid', '2026-03-05']]) {
    assert.equal(periodForDates(from, to), null)
  }
})
