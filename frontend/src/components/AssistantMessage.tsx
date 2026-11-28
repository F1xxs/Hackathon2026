import PracticeQuestionCard from './PracticeQuestionCard'
import MarkdownContent from '../chat/MarkdownContent'
import { BrandMark } from '../Icons'
import type { Message } from '../study-data'

export default function AssistantMessage({ message, chatId, csrfToken, onAttempt }: {
  message: Message; chatId: string; csrfToken: string; onAttempt: () => void
}) {
  return <article className="assistant-message" aria-label="Lecly answer">
    <div className="assistant-heading"><span className="assistant-mark"><BrandMark /></span><strong>Lecly</strong><span>Your study companion</span></div>
    <div className="assistant-content"><MarkdownContent>{message.text}</MarkdownContent>
      {message.test && <PracticeQuestionCard chatId={chatId} question={message.test} csrfToken={csrfToken} onAttempt={onAttempt} />}
    </div>
  </article>
}
