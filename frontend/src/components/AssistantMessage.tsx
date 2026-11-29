import { useEffect, useRef, useState } from 'react'
import PracticeQuestionCard from './PracticeQuestionCard'
import MarkdownContent from '../chat/MarkdownContent'
import { BrandMark } from '../Icons'
import type { Message } from '../study-data'
import type { PublicQuestion } from '../tutor/types'

const WAVE_MIN_CHARS_PER_SEC = 135
const WAVE_MAX_MS = 1870 // long replies speed up to finish in about this time
const WAVE_LETTER_MS = 560 // one letter's rise-and-settle, matches markdown.css

/**
 * Plays the letter wave for a new reply, then returns to plain markdown so the
 * text reads and copies normally. The backend sends the whole reply at once.
 */
function useWave(length: number, animate: boolean): [number | undefined, boolean] {
  const [playing, setPlaying] = useState(() =>
    animate && !window.matchMedia('(prefers-reduced-motion: reduce)').matches)
  const msPerChar = Math.min(1000 / WAVE_MIN_CHARS_PER_SEC, WAVE_MAX_MS / Math.max(1, length))
  useEffect(() => {
    if (!playing) return
    const timer = window.setTimeout(() => setPlaying(false), length * msPerChar + WAVE_LETTER_MS)
    return () => window.clearTimeout(timer)
  }, [playing, length, msPerChar])
  return [playing ? msPerChar : undefined, !playing]
}

export default function AssistantMessage({ message, referencedQuestion, chatId, csrfToken, onAttempt, entering = false }: {
  message: Message; referencedQuestion?: PublicQuestion; chatId: string; csrfToken: string; onAttempt: () => void; entering?: boolean
}) {
  const text = message.test?.question_text ?? message.text
  const [waveMsPerChar, revealed] = useWave(text.length, entering)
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
