import { BrandMark } from '../Icons'

export default function TypingIndicator() {
  return <article className="assistant-message message-enter" aria-label="Lecly is writing" role="status">
    <div className="assistant-heading"><span className="assistant-mark"><BrandMark /></span><strong>Lecly</strong><span>Thinking…</span></div>
    <div className="assistant-content"><span className="typing-dots" aria-hidden="true"><span /><span /><span /></span></div>
  </article>
}
