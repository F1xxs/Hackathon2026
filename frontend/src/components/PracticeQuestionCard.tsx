import { useEffect, useState } from 'react'
import MarkdownContent from '../chat/MarkdownContent'
import SourceIllustration from '../chat/SourceIllustration'
import { useTextReveal } from '../chat/useTextReveal'
import type { FormEvent } from 'react'
import { explainAttempt, getTest, submitAttempt, newClientId } from '../tutor/api'
import type { AnswerInput, Attempt, PublicQuestion } from '../tutor/types'

function answerOf(question: PublicQuestion, selectedOptionId: string, text: string): AnswerInput | null {
  if (question.answer_type === 'single_choice') return selectedOptionId ? { selectedOptionId } : null
  return text.trim() ? { text: text.trim() } : null
}

function resultLabel(result: Attempt['result']): string {
  if (result === 'correct') return 'Correct'
  if (result === 'incorrect') return 'Not quite'
  if (result === 'partially_correct') return 'Partially correct'
  return 'Grading…'
}

/** Renders a practice question embedded in a chat message and handles submitting an attempt. */
export default function PracticeQuestionCard({ chatId, question, csrfToken, onAttempt }: { chatId: string; question: PublicQuestion; csrfToken: string; onAttempt: () => void }) {
  const [selectedOptionId, setSelectedOptionId] = useState('')
  const [text, setText] = useState('')
  const [attempt, setAttempt] = useState<Attempt | null>(null)
  const [pending, setPending] = useState(false)
  const [newFeedback, setNewFeedback] = useState(false)
  const [feedbackWave] = useTextReveal(attempt?.feedback?.length ?? 0, newFeedback)
  const [error, setError] = useState('')
  const [explaining, setExplaining] = useState(false)
  const [explained, setExplained] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    getTest(chatId, question.test_id, controller.signal).then(detail => {
      if (!controller.signal.aborted) setAttempt(detail.attempts.at(-1) ?? null)
    }).catch(() => { /* No prior attempt is the common case; nothing to show. */ })
    return () => controller.abort()
  }, [chatId, question.test_id])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const answer = answerOf(question, selectedOptionId, text)
    if (!answer) return
    setPending(true)
    setError('')
    try {
      const result = await submitAttempt(chatId, question.test_id, newClientId(), answer, csrfToken)
      setAttempt(result)
      setNewFeedback(!!result.feedback)
      onAttempt()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Unable to submit your answer. Please try again.')
    } finally {
      setPending(false)
    }
  }

  async function refreshGrading() {
    try {
      const detail = await getTest(chatId, question.test_id)
      const latest = detail.attempts.at(-1) ?? null
      setAttempt(latest)
      setNewFeedback(!!latest?.feedback)
      onAttempt()
    } catch { /* Keep showing the current state; the user can try again. */ }
  }

  async function explain() {
    if (!attempt || explaining) return
    setExplaining(true)
    setError('')
    try {
      await explainAttempt(chatId, attempt.test_id, attempt.attempt_id, csrfToken)
      setExplained(true)
      onAttempt()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Unable to get an explanation right now. Please try again.')
    } finally {
      setExplaining(false)
    }
  }

  const answered = Boolean(attempt)
  // Once answered, the same inputs stay in place (disabled, pre-filled with
  // what was actually submitted) instead of swapping to a different layout —
  // the question box stays visually consistent before and after grading.
  const shownOptionId = answered ? attempt?.answer.selected_option_id ?? '' : selectedOptionId
  const shownText = answered ? attempt?.answer.text ?? '' : text
  return <div className="question-card">
    <p className="question-kind">{question.source.type === 'course_material' ? 'From your materials' : 'Practice question'}</p>
    {question.image_urls?.map(url => <SourceIllustration key={url} src={url} alt="Context for this practice question" />)}
    <form onSubmit={submit}>
      {question.answer_type === 'single_choice' ? <div className="question-options" role="radiogroup" aria-label="Answer options">
        {question.options.map(option => <label className="question-option" key={option.id}>
          <input type="radio" name="option" value={option.id} checked={shownOptionId === option.id} disabled={answered} onChange={() => setSelectedOptionId(option.id)} />
          <span>{option.text}</span>
        </label>)}
      </div> : <textarea className="question-text-answer" rows={3} placeholder="Type your answer…" value={shownText} disabled={answered} onChange={event => setText(event.target.value)} />}
      {!answered && <button type="submit" className="new-chat question-submit" disabled={pending || !answerOf(question, selectedOptionId, text)}>{pending ? 'Submitting…' : 'Submit answer'}</button>}
      {!answered && error && <p className="chat-error" role="alert">{error}</p>}
    </form>
    {answered && <div className={`question-result question-result-${attempt?.result ?? 'pending'}`}>
      <strong>{resultLabel(attempt?.result ?? null)}</strong>
      {attempt?.feedback && <MarkdownContent waveMsPerChar={feedbackWave}>{attempt.feedback}</MarkdownContent>}
      {attempt?.grading_status === 'pending' && <button type="button" className="text-button" onClick={refreshGrading}>Check grading</button>}
      {attempt?.grading_status === 'completed' && attempt.result !== 'correct' && !explained &&
        <button type="button" className="text-button" disabled={explaining} onClick={() => void explain()}>{explaining ? 'Asking…' : 'Explain'}</button>}
      {error && <p className="chat-error" role="alert">{error}</p>}
    </div>}
  </div>
}
