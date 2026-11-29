import { useState, type FormEvent } from 'react'
import { inclusiveEndDate, localDate, periodForDates, recentPeriod } from './dateRange'
import type { Period } from './types'

export function DateRangeFilter({ period, onChange }: { period: Period; onChange: (period: Period) => void }) {
  const [preset, setPreset] = useState('30')
  const [from, setFrom] = useState(() => localDate(new Date(period.from)))
  const [to, setTo] = useState(() => inclusiveEndDate(period))
  const invalidOrder = !!from && !!to && from > to

  function apply(event: FormEvent) {
    event.preventDefault()
    const next = periodForDates(from, to)
    if (next) onChange(next)
  }

  return <div className="stats-date-filter">
    <label className="stats-dropdown">
      <span className="visually-hidden">Period</span>
      <select value={preset} onChange={event => {
        const value = event.target.value
        setPreset(value)
        if (value === 'custom') return
        const next = recentPeriod(Number(value))
        setFrom(localDate(new Date(next.from)))
        setTo(inclusiveEndDate(next))
        onChange(next)
      }}>
        <option value="7">Last week</option>
        <option value="14">Last 2 weeks</option>
        <option value="30">Last month (30 days)</option>
        <option value="custom">Custom range</option>
      </select>
    </label>
    {preset === 'custom' && <form className="stats-date-range" onSubmit={apply} aria-label="Custom date range">
      <label>From<input type="date" value={from} max={to || undefined} required onChange={event => setFrom(event.target.value)} /></label>
      <label>To<input type="date" value={to} min={from || undefined} required aria-invalid={invalidOrder || undefined} aria-describedby={invalidOrder ? 'stats-date-error' : undefined} onChange={event => setTo(event.target.value)} /></label>
      <button className="manage-subject-button" type="submit" disabled={!periodForDates(from, to)}>Apply</button>
      {invalidOrder && <p className="stats-date-error" id="stats-date-error" role="alert">End date must be on or after start date.</p>}
    </form>}
  </div>
}
