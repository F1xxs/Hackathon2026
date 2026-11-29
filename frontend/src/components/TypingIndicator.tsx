import { BrandMark } from '../Icons'

export default function TypingIndicator({ label = 'Thinking' }: { label?: string }) {
  return <article className="assistant-message message-enter" aria-label={`${label}…`} role="status">
    <div className="assistant-heading"><span className="assistant-mark"><BrandMark /></span><strong>Lecly</strong><span className="typing-label">{label}<span className="typing-ellipsis" aria-hidden="true"><span>.</span><span>.</span><span>.</span></span></span></div>
  </article>
}
