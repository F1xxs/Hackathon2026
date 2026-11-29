import { useEffect, useRef } from 'react'
import PracticeQuestionCard from './PracticeQuestionCard'
import MarkdownContent from '../chat/MarkdownContent'
import { useTextReveal } from '../chat/useTextReveal'
import { BrandMark } from '../Icons'
import type { Message } from '../study-data'
import type { PublicQuestion } from '../tutor/types'

export default function AssistantMessage({ message, referencedQuestion, chatId, csrfToken, onAttempt, entering = false }: {
  message: Message; referencedQuestion?: PublicQuestion; chatId: string; csrfToken: string; onAttempt: () => void; entering?: boolean
}) {
  const text = message.test?.question_text ?? message.text
  const [waveMsPerChar, revealed] = useTextReveal(text.length, entering)
  const articleRef = useRef<HTMLElement>(null)
  useEffect(() => {
    const article = articleRef.current
    const list = article?.closest('.chat-body')
    if (entering && article && list && article.offsetHeight > list.clientHeight * 0.8) article.scrollIntoView({ block: 'start', behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
  }, [entering])
  return <article ref={articleRef} className={`assistant-message${entering ? ' message-enter' : ''}`} aria-label="Lecly reply" aria-busy={!revealed}>
    <div className="assistant-heading"><span className="assistant-mark"><BrandMark /></span><strong>Lecly</strong><span>Your study companion</span></div>
    <div className="assistant-content">
      {referencedQuestion && <p className="message-reference">Re: <q>{referencedQuestion.question_text}</q></p>}
      <MarkdownContent waveMsPerChar={waveMsPerChar}>{text}</MarkdownContent>
      {revealed && message.test && <PracticeQuestionCard chatId={chatId} question={message.test} csrfToken={csrfToken} onAttempt={onAttempt} />}
    </div>
  </article>
}
