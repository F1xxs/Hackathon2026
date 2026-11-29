import type { TutorHint } from './types'

function location(hint: TutorHint): string {
  const start = hint.range.start_line
  const end = hint.range.end_line
  return start === end ? `line ${start}` : `lines ${start}-${end}`
}

export default function TutorHintCard({ hint, dismissing, promoting, canAsk, onAsk, onDismiss }: {
  hint: TutorHint
  dismissing: boolean
  promoting: boolean
  canAsk: boolean
  onAsk: () => void
  onDismiss: () => void
}) {
  const headingId = `hint-${hint.hint_id}`
  return <article className="tutor-hint-card" aria-labelledby={headingId}>
    <div className="tutor-hint-meta">
      <h3 id={headingId}><code>{hint.path}</code></h3>
      <span>{location(hint)}</span>
    </div>
    <p>{hint.message}</p>
    <p className="tutor-hint-next"><strong>Suggested next step:</strong> Add this hint to the composer and ask the tutor to help you investigate it. Nothing is sent automatically.</p>
    <div className="tutor-hint-actions">
      <button type="button" disabled={!canAsk || promoting} onClick={onAsk}>{promoting ? 'Adding…' : 'Add to chat'}</button>
      <button type="button" disabled={dismissing} onClick={onDismiss}>{dismissing ? 'Dismissing…' : 'Dismiss'}</button>
    </div>
  </article>
}
