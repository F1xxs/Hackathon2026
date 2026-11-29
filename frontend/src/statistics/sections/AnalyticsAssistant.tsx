import { useEffect, useRef, useState, type FormEvent } from 'react'
import MarkdownContent from '../../chat/MarkdownContent'
import { askAnalyticsAssistant, type AssistantTurn } from '../api'
import { inclusiveEndDate } from '../dateRange'
import type { Period } from '../types'
import { waveDuration, waveStep } from '../wave'

const SUGGESTIONS = [
  'What should I revisit in the next lecture?',
  'Which topics are students struggling with?',
  'Summarise this period in three points.',
  'Which test questions were the hardest?',
]

type Turn = AssistantTurn & { id: string; live?: boolean }

interface AnalyticsAssistantProps {
  subjectId: string
  subjectName: string
  period: Period
  csrfToken: string
}

/**
 * Chat with an AI assistant about the statistics on this page. It answers from
 * the subject's aggregated data for the selected period; nothing is stored.
 */
export function AnalyticsAssistant({ subjectId, subjectName, period, csrfToken }: AnalyticsAssistantProps) {
  const [open, setOpen] = useState(false)
  // The panel plays its closing animation before it is removed.
  const [closing, setClosing] = useState(false)
  const [turns, setTurns] = useState<Turn[]>([])
  const [draft, setDraft] = useState('')
  const [waiting, setWaiting] = useState(false)
  const [error, setError] = useState('')
  const listRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const launcherRef = useRef<HTMLButtonElement>(null)
  const panelRef = useRef<HTMLElement>(null)
  const request = useRef<AbortController | null>(null)

  useEffect(() => () => request.current?.abort(), [])
  useEffect(() => {
    if (open) inputRef.current?.focus()
  }, [open])
  // Follow the conversation; a new answer is shown from its first line.
  const lastRole = turns.at(-1)?.role
  useEffect(() => {
    const list = listRef.current
    if (!list) return
    const answers = list.querySelectorAll<HTMLElement>('.stats-assistant-answer')
    const answer = lastRole === 'assistant' && !waiting ? answers[answers.length - 1] : undefined
    list.scrollTop = answer ? answer.offsetTop - 12 : list.scrollHeight
  }, [turns.length, waiting, lastRole])

  function close() {
    if (closing) return
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) finishClosing()
    else setClosing(true)
  }

  // A click anywhere outside the open panel closes it.
  useEffect(() => {
    if (!open || closing) return
    const closeOutside = (event: PointerEvent) => {
      if (panelRef.current?.contains(event.target as Node)) return
      // Focus stays where the teacher clicked, so there is no need to return it.
      if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) setOpen(false)
      else setClosing(true)
    }
    document.addEventListener('pointerdown', closeOutside)
    return () => document.removeEventListener('pointerdown', closeOutside)
  }, [open, closing])

  // Fallback for when no animation frame runs (background tab): close anyway.
  useEffect(() => {
    if (!closing) return
    const timer = window.setTimeout(finishClosing, 300)
    return () => window.clearTimeout(timer)
  }, [closing])

  function finishClosing() {
    setClosing(false)
    setOpen(false)
    requestAnimationFrame(() => launcherRef.current?.focus())
  }

  async function ask(text: string) {
    const question = text.trim()
    if (!question || waiting) return
    const history = [...turns, { id: crypto.randomUUID(), role: 'user' as const, content: question, live: true }]
    setTurns(history)
    setDraft('')
    setError('')
    setWaiting(true)
    request.current?.abort()
    const controller = new AbortController()
    request.current = controller
    try {
      const reply = await askAnalyticsAssistant(
        subjectId,
        period,
        history.slice(-20).map(({ role, content }) => ({ role, content })),
        csrfToken,
        controller.signal,
      )
      setTurns(current => [...current, { id: crypto.randomUUID(), role: 'assistant', content: reply, live: true }])
    } catch (caught) {
      if (controller.signal.aborted) return
      // Put the question back so it can be sent again.
      setTurns(current => current.filter(turn => turn !== history[history.length - 1]))
      setDraft(question)
      setError(caught instanceof Error ? caught.message : 'The assistant could not answer. Try again.')
    } finally {
      if (!controller.signal.aborted) setWaiting(false)
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    void ask(draft)
  }

  if (!open) {
    return (
      <button
        ref={launcherRef}
        type="button"
        className="stats-assistant-launcher"
        aria-expanded={false}
        aria-controls="analytics-assistant"
        onClick={() => setOpen(true)}
      >
        <SparkIcon />
        Ask about this data
      </button>
    )
  }

  return (
    <aside
      ref={panelRef}
      id="analytics-assistant"
      className={`stats-assistant-panel${closing ? ' is-closing' : ''}`}
      aria-labelledby="analytics-assistant-title"
      onKeyDown={event => { if (event.key === 'Escape') close() }}
      onAnimationEnd={event => {
        // Child animations (letters, messages) bubble here; only the panel's own exit counts.
        if (closing && event.target === event.currentTarget) finishClosing()
      }}
    >
      <header className="stats-assistant-panel__head">
        <span className="stats-assistant-panel__mark" aria-hidden="true"><SparkIcon /></span>
        <div>
          <h2 id="analytics-assistant-title">Analytics assistant</h2>
          <p>{subjectName}, {periodLabel(period)}</p>
        </div>
        <button type="button" className="stats-assistant-panel__close" aria-label="Close assistant" onClick={close}>×</button>
      </header>

      <div className="stats-assistant-panel__log" ref={listRef} role="log" aria-label="Assistant conversation">
        {turns.length === 0 && (
          <div className="stats-assistant-panel__intro">
            <p>Ask about this page’s statistics. Answers use aggregated data for the selected period, never individual students.</p>
            <ul>
              {SUGGESTIONS.map(suggestion => (
                <li key={suggestion}>
                  <button type="button" className="stats-assistant-suggestion" onClick={() => void ask(suggestion)}>{suggestion}</button>
                </li>
              ))}
            </ul>
          </div>
        )}
        {turns.map(turn =>
          turn.role === 'user' ? (
            <p key={turn.id} className={`stats-assistant-question${turn.live ? ' stats-reveal' : ''}`}>{turn.content}</p>
          ) : (
            <AssistantAnswer key={turn.id} text={turn.content} animate={!!turn.live} />
          ),
        )}
        {waiting && (
          <p className="stats-assistant-thinking stats-reveal" role="status">
            <span className="stats-typing-dots" aria-hidden="true"><span /><span /><span /></span>
            Looking at the statistics…
          </p>
        )}
      </div>

      {error && <p className="stats-assistant-panel__error" role="alert">{error}</p>}
      <form className="stats-assistant-panel__form" onSubmit={submit}>
        <label className="visually-hidden" htmlFor="analytics-assistant-input">Ask about the statistics</label>
        <textarea
          ref={inputRef}
          id="analytics-assistant-input"
          rows={1}
          value={draft}
          maxLength={4000}
          placeholder="Ask about topics, tests or weeks…"
          onChange={event => setDraft(event.target.value)}
          onKeyDown={event => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault()
              event.currentTarget.form?.requestSubmit()
            }
          }}
        />
        <button type="submit" className="stats-assistant-panel__send" aria-label="Send question" disabled={!draft.trim() || waiting}>
          <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 13V3M3.5 7.5 8 3l4.5 4.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
        </button>
      </form>
    </aside>
  )
}

/** A reply that enters with the same letter wave as tutor replies in the chat. */
function AssistantAnswer({ text, animate }: { text: string; animate: boolean }) {
  const [playing, setPlaying] = useState(
    () => animate && !window.matchMedia('(prefers-reduced-motion: reduce)').matches,
  )
  useEffect(() => {
    if (!playing) return
    const timer = window.setTimeout(() => setPlaying(false), waveDuration(text))
    return () => window.clearTimeout(timer)
  }, [playing, text])
  return (
    <div className={`stats-assistant-answer${animate ? ' stats-reveal' : ''}`} aria-busy={playing}>
      <MarkdownContent waveMsPerChar={playing ? waveStep(text.length) : undefined}>{text}</MarkdownContent>
    </div>
  )
}

function SparkIcon() {
  return (
    <svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true">
      <path d="M10 2.5l1.7 4.3 4.3 1.7-4.3 1.7L10 14.5l-1.7-4.3L4 8.5l4.3-1.7z" fill="currentColor" />
      <circle cx="15.5" cy="15" r="1.6" fill="currentColor" />
    </svg>
  )
}

/** "31 Oct – 29 Nov" for the selected dates (the period end is exclusive). */
function periodLabel(period: Period): string {
  const format = (date: Date) => date.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })
  return `${format(new Date(period.from))} – ${format(new Date(`${inclusiveEndDate(period)}T00:00:00`))}`
}
