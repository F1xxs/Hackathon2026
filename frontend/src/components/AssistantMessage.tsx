import PracticeQuestionCard from './PracticeQuestionCard'
import { BrandMark } from '../Icons'
import type { Message } from '../study-data'

export default function AssistantMessage({ message, chatId, csrfToken }: { message: Message; chatId: string; csrfToken: string }) {
  return <article className="assistant-message" aria-label="Folio answer">
    <div className="assistant-heading"><span className="assistant-mark"><BrandMark /></span><strong>Folio</strong><span>Your study companion</span></div>
    <div className="assistant-content">{message.text.split(/(```[\s\S]*?```)/g).map((part, index) =>
      part.startsWith('```') ? <pre key={index}><code>{part.replace(/^```[^\n]*\n?/, '').replace(/```$/, '')}</code></pre> : <p key={index}>{part}</p>
    )}{message.test && <PracticeQuestionCard chatId={chatId} question={message.test} csrfToken={csrfToken} />}</div>
  </article>
}
