import { lazy, Suspense, useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import type { FormEvent, RefObject } from 'react'
import { BrandMark, Icon } from './Icons'
import MarkdownContent from './chat/MarkdownContent'
import type { AuthSession, User } from './auth/api'
import { ApiError } from './api/client'
import { joinSubject, listAllSubjects, listMaterials } from './subjects/api'
import type { Subject } from './subjects/types'
import {
  createChat, getTest, listChats, listMessages, newClientId, requestTest, sendMessage, submitAttempt,
} from './tutor/api'
import type { AnswerInput, Attempt, Chat, Message, PublicQuestion } from './tutor/types'
import { keepFocusInDialog } from './dialog'
import SubjectEditor from './subjects/SubjectEditor'
import type { Subject as EditorSubject, Activity } from './study-data'
import { activities } from './study-data'
import type { SourceFile } from './subjects/api'
import './App.css'

const AnalyticsPage = lazy(() => import('./statistics/StatisticsPage').then(module => ({ default: module.StatisticsPage })))
type WorkspaceChat = Chat & { saved?: boolean }

const timeFormat = new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit' })
const dateFormat = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' })
const chatHref = (id: string) => `#/chat/${encodeURIComponent(id)}`

function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message
  if (error instanceof Error) return error.message
  return fallback
}

function Sidebar({ chatsBySubject, activeId, activeSubjectId, search, onSearch, searchRef, onNavigate, onCollapse, onSettings, user, subjects, onCreate, analytics, catalogLoading }: {
  chatsBySubject: Record<string, WorkspaceChat[]>; activeId?: string; activeSubjectId?: string; search: string; onSearch: (value: string) => void
  searchRef: RefObject<HTMLInputElement | null>; onNavigate: () => void; onCollapse: () => void; onSettings: () => void
  user: User
  subjects: Subject[]; onCreate: () => void; analytics: boolean; catalogLoading: boolean
}) {
  const treeId = useId()
  const initials = user.display_name.trim().split(/\s+/).slice(0, 2).map(part => Array.from(part)[0]).join('').toLocaleUpperCase()
  const [collapsed, setCollapsed] = useState<string[]>([])
  const query = search.trim().toLowerCase()
  const groups = subjects.map(subject => ({ subject, chats: (chatsBySubject[subject.id] ?? []).filter(chat => `${subject.name} ${chat.title}`.toLowerCase().includes(query)) }))
  const pinned = groups.flatMap(group => group.chats.filter(chat => chat.saved))
  const hasPins = Object.values(chatsBySubject).some(items => items.some(chat => chat.saved))
  const pinsExpanded = !collapsed.includes('pinned')
  return <>
    <div className="sidebar-brand">
      <a href="#/" className="wordmark" aria-label="Lecly home" onClick={onNavigate}><BrandMark /><span translate="no">Lecly</span></a>
      <button className="icon-button collapse-button" aria-label="Hide sidebar" onClick={onCollapse}><Icon name="panel" /></button>
    </div>
    {user.role === 'teacher' && <a className={`new-chat analytics-link${analytics ? ' is-active' : ''}`} href="#/analytics" aria-current={analytics ? 'page' : undefined} onClick={onNavigate}><Icon name="layers" />Analytics</a>}
    <button type="button" className={`new-chat new-chat-link${!analytics && !activeId ? ' is-active' : ''}`} aria-current={!analytics && !activeId ? 'page' : undefined} disabled={catalogLoading || subjects.length === 0} onClick={() => { window.location.hash = '/'; onNavigate() }}><Icon name="plus" />New study chat</button>
    <div className="chat-search"><Icon name="search" /><input ref={searchRef} aria-label="Search your chats" name="chat-search" autoComplete="off" placeholder="Search your chats" value={search} onChange={event => { onSearch(event.target.value); setCollapsed([]) }} />{search && <button type="button" className="search-clear" aria-label="Clear search" onClick={() => { onSearch(''); setCollapsed([]); searchRef.current?.focus() }}><span aria-hidden="true">×</span></button>}</div>
    <nav className="subject-nav" aria-label="Subjects and conversations">
      <section className="pinned-chats" aria-labelledby={`${treeId}-pinned`}>
        <button className="subject-toggle" id={`${treeId}-pinned`} aria-expanded={pinsExpanded} aria-controls={`${treeId}-pinned-list`} onClick={() => setCollapsed(current => current.includes('pinned') ? current.filter(id => id !== 'pinned') : [...current, 'pinned'])}>
          <Icon name="bookmark" /><span className="subject-name">Pinned chats</span><span className="subject-toggle-sign" aria-hidden="true">{pinsExpanded ? '−' : '+'}</span>
        </button>
        <div id={`${treeId}-pinned-list`} hidden={!pinsExpanded}>
          {pinned.length > 0 ? <ul className="chat-list">{pinned.map(chat => <li key={chat.id}>
            <a href={chatHref(chat.id)} className={`chat-link${chat.id === activeId ? ' is-active' : ''}`} aria-current={chat.id === activeId ? 'page' : undefined} title={chat.title} onClick={onNavigate}><span>{chat.title}</span></a>
          </li>)}</ul> : <p className="pinned-empty">{hasPins && query ? 'No pinned chats match your search.' : 'Use the bookmark in a chat to pin it here.'}</p>}
        </div>
      </section>
      <div className="nav-subject-heading"><p className="nav-label">Your subjects</p>{user.role === 'teacher' && <button className="icon-button" aria-label="Create subject" disabled={catalogLoading} onClick={onCreate}><Icon name="plus" /></button>}</div>
      {groups.filter(group => !query || group.chats.length > 0 || group.subject.name.toLowerCase().includes(query)).map(({ subject, chats: items }) => {
        const expanded = !collapsed.includes(subject.id)
        return <section className="subject-group" key={subject.id}>
          <div className="subject-row">
            <a className={`subject-link${subject.id === activeSubjectId ? (activeId ? ' is-current' : ' is-active') : ''}`} href={`#/subject/${subject.id}`} aria-current={subject.id === activeSubjectId && !activeId ? 'page' : undefined} onClick={() => {
              // A second click on the open subject folds its chats; otherwise opening it unfolds them.
              const reopening = subject.id === activeSubjectId && !activeId
              setCollapsed(current => reopening && !current.includes(subject.id) ? [...current, subject.id] : current.filter(id => id !== subject.id))
              onNavigate()
            }}><span className="subject-name">{subject.name}</span></a>
            <button className="subject-toggle-button" aria-expanded={expanded} aria-controls={`${treeId}-${subject.id}`} aria-label={`${expanded ? 'Hide' : 'Show'} ${subject.name} chats`} onClick={() => setCollapsed(current => current.includes(subject.id) ? current.filter(id => id !== subject.id) : [...current, subject.id])}>
              <span className="subject-toggle-sign" aria-hidden="true">{expanded ? '−' : '+'}</span>
            </button>
          </div>
          <ul id={`${treeId}-${subject.id}`} className="chat-list" hidden={!expanded}>{items.map(chat => <li key={chat.id}><a href={chatHref(chat.id)} className={chat.id === activeId ? 'chat-link is-active' : 'chat-link'} aria-current={chat.id === activeId ? 'page' : undefined} title={chat.title} onClick={onNavigate}><span>{chat.title}</span></a></li>)}</ul>
        </section>
      })}
      {query && groups.every(group => group.chats.length === 0 && !group.subject.name.toLowerCase().includes(query)) && <p className="search-empty">No chats match “{search}”. Try a subject name.</p>}
    </nav>
    <button type="button" className="account" onClick={onSettings} aria-haspopup="dialog"><span className="avatar">{initials}</span><span className="account-info"><strong>{user.display_name}</strong><span>Settings</span></span></button>
  </>
}

type Theme = 'light' | 'dark'

function initialTheme(): Theme {
  try {
    const saved = localStorage.getItem('folio-theme')
    if (saved === 'light' || saved === 'dark') return saved
  } catch { /* Use the device preference when storage is unavailable. */ }
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

function UserSettings({ dialogRef, user, onSignOut }: { dialogRef: RefObject<HTMLDialogElement | null>; user: User; onSignOut: () => Promise<void> }) {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  async function signOut() {
    setPending(true)
    setError('')
    try { await onSignOut() } catch (caught) {
      setError(errorMessage(caught, 'Unable to sign out. Please try again.'))
      setPending(false)
    }
  }
  return <dialog ref={dialogRef} className="settings-dialog" aria-labelledby="settings-title" onKeyDown={keepFocusInDialog} onClick={event => { if (event.target === event.currentTarget) dialogRef.current?.close() }}>
    <div className="settings-panel">
      <div className="dialog-top"><h2 id="settings-title">Settings</h2><button type="button" className="text-button" onClick={() => dialogRef.current?.close()}>Close</button></div>
      <section className="settings-content" aria-labelledby="account-settings-title">
        <h3 id="account-settings-title">Account</h3>
        <dl className="account-details"><div><dt>Name</dt><dd>{user.display_name}</dd></div><div><dt>Email</dt><dd>{user.email}</dd></div><div><dt>Role</dt><dd>{user.role === 'teacher' ? 'Teacher' : 'Student'}</dd></div></dl>
        {error && <p className="auth-error-summary" role="alert">{error}</p>}
        <button type="button" className="auth-submit settings-signout" disabled={pending} onClick={signOut}>{pending ? 'Signing out…' : 'Sign out'}</button>
      </section>
    </div>
  </dialog>
}

/** Student-only. Shown on the "choose a subject" screen when the student has no subjects yet, or wants to add more. */
function JoinSubjectForm({ csrfToken, onJoined }: { csrfToken: string; onJoined: (subject: Subject) => void }) {
  const [code, setCode] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!code.trim()) return
    setPending(true)
    setError('')
    try {
      const subject = await joinSubject(code.trim(), csrfToken)
      setCode('')
      onJoined(subject)
    } catch (caught) {
      setError(errorMessage(caught, 'Unable to join that subject. Check the code and try again.'))
    } finally {
      setPending(false)
    }
  }
  return <form className="onboarding-form" onSubmit={submit}>
    <label className="visually-hidden" htmlFor="join-code">Join code</label>
    <input id="join-code" name="join-code" autoComplete="off" placeholder="Enter a join code from your teacher" value={code} onChange={event => setCode(event.target.value)} disabled={pending} />
    <button type="submit" className="new-chat onboarding-submit" disabled={pending || !code.trim()}>{pending ? 'Joining…' : 'Join subject'}</button>
    {error && <p className="chat-error" role="alert">{error}</p>}
  </form>
}

function MaterialPicker({ subject, activity, onChoose, onClose }: {
  subject: Subject; activity: Activity | 'materials'; onChoose: (material: string) => void; onClose: () => void
}) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const [files, setFiles] = useState<SourceFile[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    listMaterials(subject.id, controller.signal).then(items => {
      if (!controller.signal.aborted) setFiles(items)
    }).catch(caught => {
      if (!controller.signal.aborted) setError(caught instanceof Error ? caught.message : 'Unable to load materials.')
    }).finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [subject.id, attempt])
  useEffect(() => {
    const dialog = dialogRef.current
    dialog?.showModal()
    return () => { if (dialog?.open) dialog.close() }
  }, [])
  const browse = activity === 'materials'
  const ready = files.filter(file => file.status === 'ready' && file.kind !== 'link')
  return <dialog ref={dialogRef} className="material-dialog" aria-labelledby="material-question" onKeyDown={keepFocusInDialog} onClose={() => { if (!dialogRef.current?.open) onClose() }} onClick={event => { if (event.target === event.currentTarget) onClose() }}>
    <div className="material-panel">
      <div className="dialog-top"><p><strong>{browse ? 'Teacher materials' : activity.title}</strong><span>/ {subject.name}</span></p><button className="text-button" onClick={onClose}>Cancel</button></div>
      <h2 id="material-question">{browse ? `${subject.name} materials` : activity.question}</h2>
      {loading && <p className="material-picker-status" role="status">Loading materials…</p>}
      {error && <p className="editor-error" role="alert">{error}</p>}
      {!loading && !error && ready.length === 0 && <p className="material-picker-status">{files.some(file => file.status === 'queued' || file.status === 'processing') ? 'Your materials are still processing. Try again shortly.' : 'No ready materials yet. Your teacher needs to add source files for this subject.'}</p>}
      {(!loading && (error || ready.length === 0)) && <button className="text-button" onClick={() => { setLoading(true); setError(''); setAttempt(value => value + 1) }}>Try again</button>}
      {!loading && !error && ready.length > 0 && <div className="material-options">
        {[...ready.map(file => file.title), `All ${subject.name} materials`].map((material, index) => <button className="material-option" key={index} onClick={() => onChoose(material)}>
          <Icon name="fileChoice" /><span><strong>{material}</strong><small>{index === ready.length ? 'Use everything shared for this subject' : 'Teacher material'}</small></span><Icon name="chevronChoice" />
        </button>)}
      </div>}
    </div>
  </dialog>
}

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
function PracticeQuestionCard({ chatId, question, csrfToken }: { chatId: string; question: PublicQuestion; csrfToken: string }) {
  const [selectedOptionId, setSelectedOptionId] = useState('')
  const [text, setText] = useState('')
  const [attempt, setAttempt] = useState<Attempt | null>(null)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')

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
      setAttempt(await submitAttempt(chatId, question.test_id, newClientId(), answer, csrfToken))
    } catch (caught) {
      setError(errorMessage(caught, 'Unable to submit your answer. Please try again.'))
    } finally {
      setPending(false)
    }
  }

  async function refreshGrading() {
    try {
      const detail = await getTest(chatId, question.test_id)
      setAttempt(detail.attempts.at(-1) ?? null)
    } catch { /* Keep showing the current state; the user can try again. */ }
  }

  const answered = Boolean(attempt)
  return <div className="question-card">
    <p className="question-kind">{question.source.type === 'course_material' ? 'From your materials' : 'Practice question'}</p>
    {!answered ? <form onSubmit={submit}>
      {question.answer_type === 'single_choice' ? <div className="question-options" role="radiogroup" aria-label="Answer options">
        {question.options.map(option => <label className="question-option" key={option.id}>
          <input type="radio" name="option" value={option.id} checked={selectedOptionId === option.id} onChange={() => setSelectedOptionId(option.id)} />
          <span>{option.text}</span>
        </label>)}
      </div> : <textarea className="question-text-answer" rows={3} placeholder="Type your answer…" value={text} onChange={event => setText(event.target.value)} />}
      <button type="submit" className="new-chat question-submit" disabled={pending || !answerOf(question, selectedOptionId, text)}>{pending ? 'Submitting…' : 'Submit answer'}</button>
      {error && <p className="chat-error" role="alert">{error}</p>}
    </form> : <div className={`question-result question-result-${attempt?.result ?? 'pending'}`}>
      <strong>{resultLabel(attempt?.result ?? null)}</strong>
      {attempt?.feedback && <MarkdownContent>{attempt.feedback}</MarkdownContent>}
      {attempt?.grading_status === 'pending' && <button type="button" className="text-button" onClick={refreshGrading}>Check grading</button>}
    </div>}
  </div>
}

/** A message the student just sent, shown before the server confirms it. */
type LocalMessage = Message & { localKey?: string }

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

function AssistantMessage({ chatId, message, csrfToken, entering = false }: {
  chatId: string; message: Message; csrfToken: string; entering?: boolean
}) {
  const [waveMsPerChar, revealed] = useWave(message.content.length, entering)
  const articleRef = useRef<HTMLElement>(null)
  // A reply taller than the chat starts from its first line instead of its end.
  useEffect(() => {
    const article = articleRef.current
    const list = article?.closest('.chat-body')
    if (entering && article && list && article.offsetHeight > list.clientHeight * 0.8) article.scrollIntoView({ block: 'start', behavior: 'smooth' })
  }, [entering])
  return <article ref={articleRef} className={`assistant-message${entering ? ' message-enter' : ''}`} aria-label="Lecly reply" aria-busy={!revealed}>
    <div className="assistant-heading"><span className="assistant-mark"><BrandMark /></span><strong>Lecly</strong><span>Your study companion</span></div>
    <div className="assistant-content">
      <MarkdownContent waveMsPerChar={waveMsPerChar}>{message.content}</MarkdownContent>
      {revealed && message.test && <div className={entering ? 'message-enter' : undefined}><PracticeQuestionCard chatId={chatId} question={message.test} csrfToken={csrfToken} /></div>}
    </div>
  </article>
}

function TypingIndicator() {
  return <article className="assistant-message message-enter" aria-label="Lecly is writing" role="status">
    <div className="assistant-heading"><span className="assistant-mark"><BrandMark /></span><strong>Lecly</strong><span>Thinking…</span></div>
    <div className="assistant-content"><span className="typing-dots" aria-hidden="true"><span /><span /><span /></span></div>
  </article>
}

function App({ session, onSignOut }: { session: AuthSession; onSignOut: () => Promise<void> }) {
  const { user } = session
  const csrfToken = session.session.csrf_token
  const [theme, setTheme] = useState<Theme>(initialTheme)
  const settingsRef = useRef<HTMLDialogElement>(null)
  const [subjects, setSubjects] = useState<Subject[] | null>(null)
  const [subjectsError, setSubjectsError] = useState('')
  const [catalogAttempt, setCatalogAttempt] = useState(0)
  const [editor, setEditor] = useState<EditorSubject | 'new' | null>(null)
  const [activity, setActivity] = useState<Activity | null>(null)
  const pendingSend = useRef<{ chatId: string; text: string; id: string } | null>(null)
  const [chatsBySubject, setChatsBySubject] = useState<Record<string, WorkspaceChat[]>>({})
  const [messagesByChat, setMessagesByChat] = useState<Record<string, Message[]>>({})
  const [messagesError, setMessagesError] = useState('')
  const [route, setRoute] = useState(() => window.location.hash.slice(1) || '/')
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  const [search, setSearch] = useState('')
  const [sidebarHidden, setSidebarHidden] = useState(false)
  const [sending, setSending] = useState(false)
  const [sendError, setSendError] = useState('')
  const [waitingChatId, setWaitingChatId] = useState<string | null>(null)
  // Only messages added during this visit animate in; loaded history appears at once.
  const [liveMessageKeys, setLiveMessageKeys] = useState<ReadonlySet<string>>(() => new Set())
  const markLive = (key: string) => setLiveMessageKeys(current => new Set(current).add(key))
  const desktopSearchRef = useRef<HTMLInputElement>(null)
  const mobileSearchRef = useRef<HTMLInputElement>(null)
  const mobileSidebarRef = useRef<HTMLDialogElement>(null)
  const composerRef = useRef<HTMLTextAreaElement>(null)
  const messageListRef = useRef<HTMLDivElement>(null)

  const routeParts = route.split('/')
  const activeChatId = routeParts[1] === 'chat' ? routeParts[2] : undefined
  const allChats = Object.values(chatsBySubject).flat()
  const activeChat = activeChatId ? allChats.find(chat => chat.id === activeChatId) : undefined
  const subject = (subjects ?? []).find(item => item.id === (activeChat?.subject_id ?? (routeParts[1] === 'subject' ? routeParts[2] : undefined)))
  const messages = activeChat ? messagesByChat[activeChat.id] ?? [] : []
  const messagesLoading = !!activeChat && !messagesByChat[activeChat.id] && !messagesError
  const draftKey = activeChat?.id ?? (subject ? `new:${subject.id}` : '')
  const draft = draftKey ? drafts[draftKey] ?? '' : ''
  const hasConversation = messages.length > 0
  const isTeacher = user.role === 'teacher'
  const analytics = route === '/analytics'
  const catalogLoading = subjects === null
  const editorSubject = (item: Subject): EditorSubject => ({ id: item.id, title: item.name, description: '', icon: 'book', materialCount: 0, materials: [] })

  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme
    try { localStorage.setItem('folio-theme', theme) } catch { /* The selected theme still works for this session. */ }
  }, [theme])

  useEffect(() => {
    const navigate = () => { setRoute(window.location.hash.slice(1) || '/'); setSendError(''); setMessagesError(''); setEditor(null); setActivity(null); mobileSidebarRef.current?.close() }
    window.addEventListener('hashchange', navigate)
    return () => window.removeEventListener('hashchange', navigate)
  }, [])

  useEffect(() => {
    const searchShortcut = (event: KeyboardEvent) => {
      if (settingsRef.current?.open || document.querySelector('.subject-editor[open]') || activity) return
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        if (window.matchMedia('(max-width: 760px)').matches) { if (!mobileSidebarRef.current?.open) mobileSidebarRef.current?.showModal(); mobileSearchRef.current?.focus() }
        else { setSidebarHidden(false); requestAnimationFrame(() => desktopSearchRef.current?.focus()) }
      }
    }
    window.addEventListener('keydown', searchShortcut)
    return () => window.removeEventListener('keydown', searchShortcut)
  }, [activity])

  useLayoutEffect(() => { const list = messageListRef.current; if (list) list.scrollTop = list.scrollHeight }, [route, messages.length, waitingChatId])

  useEffect(() => {
    if (!subject?.id || editor || activity || !window.matchMedia('(min-width: 761px)').matches) return
    // Wait until dialog cleanup and the subject's composer have both settled.
    const frame = requestAnimationFrame(() => composerRef.current?.focus({ preventScroll: true }))
    return () => cancelAnimationFrame(frame)
  }, [subject?.id, activeChatId, editor, activity])

  // Load the user's subjects once, then eagerly load every subject's chats
  // (small lists in practice) so sidebar search works across all of them.
  useEffect(() => {
    const controller = new AbortController()
    listAllSubjects(controller.signal).then(async loaded => {
      if (controller.signal.aborted) return
      setSubjects(loaded)
      const entries = await Promise.all(loaded.map(async item => {
        try { return [item.id, await listChats(item.id, controller.signal)] as const } catch { return [item.id, []] as const }
      }))
      if (!controller.signal.aborted) setChatsBySubject(Object.fromEntries(entries))
    }).catch(error => {
      if (!controller.signal.aborted) setSubjectsError(errorMessage(error, 'Unable to load your subjects.'))
    })
    return () => controller.abort()
  }, [catalogAttempt])

  // Load messages for the active chat the first time it's opened.
  useEffect(() => {
    if (!activeChat || messagesByChat[activeChat.id]) return
    const controller = new AbortController()
    listMessages(activeChat.id, controller.signal).then(loaded => {
      if (!controller.signal.aborted) setMessagesByChat(current => ({ ...current, [activeChat.id]: loaded }))
    }).catch(error => {
      if (!controller.signal.aborted) setMessagesError(errorMessage(error, 'Unable to load this conversation.'))
    })
    return () => controller.abort()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeChat?.id])

  function addSubject(created: Subject) {
    setSubjects(current => [...(current ?? []).filter(item => item.id !== created.id), created])
    setChatsBySubject(current => ({ ...current, [created.id]: [] }))
  }

  function setDraft(text: string) {
    if (draftKey) setDrafts(current => ({ ...current, [draftKey]: text }))
  }

  async function ensureChat(title: string): Promise<WorkspaceChat> {
    if (activeChat) return activeChat
    const created = await createChat(subject!.id, title, csrfToken)
    setChatsBySubject(current => ({ ...current, [created.subject_id]: [...(current[created.subject_id] ?? []), created] }))
    setMessagesByChat(current => ({ ...current, [created.id]: [] }))
    setDrafts(current => ({ ...current, [created.id]: draft, [draftKey]: '' }))
    window.location.hash = `/chat/${created.id}`
    return created
  }

  async function handleSend(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const text = draft.trim()
    if (!subject || !text || sending) return
    setSending(true)
    setSendError('')
    let shown: { chatId: string; localKey: string } | null = null
    try {
      const title = text.length > 60 ? `${text.slice(0, 59)}…` : text
      const chat = await ensureChat(title)
      if (pendingSend.current?.chatId !== chat.id || pendingSend.current.text !== text) pendingSend.current = { chatId: chat.id, text, id: newClientId() }
      // Show the student's message right away; the reply follows when the tutor answers.
      const localKey = newClientId()
      const optimistic: LocalMessage = { id: localKey, localKey, role: 'user', content: text, created_at: new Date().toISOString(), test: null }
      markLive(localKey)
      shown = { chatId: chat.id, localKey }
      setMessagesByChat(current => ({ ...current, [chat.id]: [...(current[chat.id] ?? []), optimistic] }))
      setDrafts(current => ({ ...current, [chat.id]: '' }))
      setWaitingChatId(chat.id)
      const result = await sendMessage(chat.id, text, pendingSend.current.id, csrfToken)
      markLive(result.assistant_message.id)
      setMessagesByChat(current => ({ ...current, [chat.id]: [
        ...(current[chat.id] ?? []).map(item => (item as LocalMessage).localKey === localKey ? { ...result.user_message, localKey } : item),
        result.assistant_message,
      ] }))
      pendingSend.current = null
    } catch (error) {
      if (shown) {
        const { chatId, localKey } = shown
        setMessagesByChat(current => ({ ...current, [chatId]: (current[chatId] ?? []).filter(item => (item as LocalMessage).localKey !== localKey) }))
        setDrafts(current => ({ ...current, [chatId]: text }))
      }
      setSendError(errorMessage(error, 'The tutor could not respond. Please try again.'))
    } finally {
      setWaitingChatId(null)
      setSending(false)
    }
  }

  async function handleCreateTest() {
    if (!subject || sending) return
    setSending(true)
    setSendError('')
    try {
      const chat = await ensureChat('Practice test')
      const question = await requestTest(chat.id, { clientRequestId: newClientId() }, csrfToken)
      const message: Message = { id: question.test_id, role: 'assistant', content: question.question_text, created_at: question.presented_at, test: question }
      setMessagesByChat(current => ({ ...current, [chat.id]: [...(current[chat.id] ?? []), message] }))
    } catch (error) { setSendError(errorMessage(error, 'Unable to create a practice test right now. Please try again.')) }
    finally { setSending(false) }
  }

  async function toggleSaved() {
    if (!subject || sending) return
    setSending(true)
    setSendError('')
    try {
      const chat = await ensureChat(`New ${subject.name} chat`)
      setChatsBySubject(current => ({ ...current, [subject.id]: current[subject.id].map(item => item.id === chat.id ? { ...item, saved: !item.saved } : item) }))
    } catch (error) { setSendError(errorMessage(error, 'Unable to pin this chat. Please try again.')) }
    finally { setSending(false) }
  }

  function chooseMaterial(material: string) {
    if (!activity) return
    if (activity.id === 'test') void handleCreateTest()
    else setDraft(`${activity.request} based on ${material}.`)
    setActivity(null)
    requestAnimationFrame(() => composerRef.current?.focus())
  }

  const closeSidebar = () => mobileSidebarRef.current?.close()
  const openSubjectEditor = () => { closeSidebar(); setEditor('new') }
  const sidebarProps = {
    subjects: subjects ?? [], chatsBySubject, activeId: activeChat?.id, activeSubjectId: analytics ? undefined : subject?.id, search, onSearch: setSearch,
    onNavigate: closeSidebar, onSettings: () => settingsRef.current?.showModal(), user, onCreate: openSubjectEditor, analytics, catalogLoading,
  }

  return <div className={`app-layout${sidebarHidden ? ' sidebar-hidden' : ''}`}>
    <a className="skip-link" href="#main-content" onClick={event => { event.preventDefault(); document.getElementById('main-content')?.focus() }}>Skip to main content</a>
    <aside className="sidebar"><Sidebar {...sidebarProps} searchRef={desktopSearchRef} onCollapse={() => setSidebarHidden(true)} /></aside>
    <dialog className="mobile-sidebar-dialog" ref={mobileSidebarRef} aria-label="Subjects and conversations" onKeyDown={keepFocusInDialog} onClick={event => { if (event.target === event.currentTarget) closeSidebar() }}><div className="sidebar mobile-sidebar"><Sidebar {...sidebarProps} searchRef={mobileSearchRef} onCollapse={closeSidebar} /></div></dialog>
    <main id="main-content" className="workspace" tabIndex={-1}>
      <header className="workspace-header">
        <button className="icon-button show-sidebar" aria-label="Show sidebar" onClick={() => { if (window.matchMedia('(max-width: 760px)').matches) mobileSidebarRef.current?.showModal(); else setSidebarHidden(false) }}><Icon name="panel" /></button>
        <nav aria-label="Breadcrumb" className="breadcrumbs"><Icon name="book" /><a href="#/">My workspace</a><Icon name="chevronRight" />{analytics ? <span>Analytics</span> : subject ? <><a href={`#/subject/${subject.id}`}>{subject.name}</a><Icon name="chevronRight" /><span>{hasConversation ? activeChat?.id === 'photosynthesis' ? 'Photosynthesis' : 'Conversation' : 'New chat'}</span></> : <span>New chat</span>}</nav>
        <div className="header-actions">
        {isTeacher && subject && !analytics && <button className="manage-subject-button" onClick={() => setEditor(editorSubject(subject))}>Edit subject</button>}
        {subject && !analytics && <button className={`icon-button bookmark-button${activeChat?.saved ? ' is-saved' : ''}`} aria-label={activeChat?.saved ? 'Unpin chat' : 'Pin chat'} title={activeChat?.saved ? 'Unpin chat' : 'Pin chat'} aria-pressed={!!activeChat?.saved} disabled={sending} onClick={() => void toggleSaved()}><Icon name="bookmark" /></button>}
        <button type="button" className="icon-button theme-toggle" aria-label="Dark theme" aria-pressed={theme === 'dark'} title={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'} onClick={() => setTheme(current => current === 'light' ? 'dark' : 'light')}>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            {theme === 'dark' ? <><circle cx="12" cy="12" r="4" /><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5" /></> : <path d="M20.9 13A9 9 0 0 1 11 3.1 9 9 0 1 0 20.9 13Z" />}
          </svg>
        </button>
        </div>
      </header>
      {analytics ? isTeacher ? <section className="analytics-view" aria-label="Teacher analytics"><Suspense fallback={<p className="catalog-state" role="status">Loading analytics…</p>}><AnalyticsPage /></Suspense></section> : <section className="subject-selection"><div className="catalog-state"><h1>Teacher access required</h1><p>Analytics is available to teachers.</p><a href="#/" className="primary-button">Back to workspace</a></div></section> : !subject ? <section className="subject-selection" aria-labelledby="choose-subject-title">
        <div className="subject-selection-heading"><div><h1 id="choose-subject-title">Choose a subject to start a chat</h1><p>{isTeacher ? 'Manage your subjects and their source materials.' : 'Answers use the materials your teacher has shared for that subject.'}</p></div>{isTeacher && <button className="primary-button" disabled={catalogLoading} onClick={openSubjectEditor}><Icon name="plus" />Create subject</button>}</div>
        {catalogLoading && <p className="catalog-state" role="status">Loading your subjects…</p>}
        {subjectsError && <div className="catalog-state" role="alert"><p className="catalog-error">{subjectsError}</p><button className="primary-button" onClick={() => { setSubjects(null); setSubjectsError(''); setCatalogAttempt(value => value + 1) }}>Try again</button></div>}
        {!catalogLoading && !subjectsError && (subjects ?? []).length === 0 && <div className="catalog-state"><h2>{isTeacher ? 'Create your first subject' : 'No subjects yet'}</h2><p>{isTeacher ? 'Add a subject, then upload the materials students will study.' : 'Your subjects will appear when your teacher enrolls you.'}</p></div>}
        <div className="subject-grid">{(subjects ?? []).map(item => <article className={`subject-tile${isTeacher ? ' is-managed' : ''}`} key={item.id}><a className="subject-card" href={`#/subject/${item.id}`} aria-label={`Start a ${item.name} chat`}><span className="card-icon-row"><span className="card-icon"><Icon name="bookCard" /></span><Icon name="arrowCard" /></span><h2>{item.name}</h2><p>{isTeacher ? 'Materials you share with your students' : `Taught by ${item.teacher.display_name}`}</p></a>{isTeacher && <button className="subject-edit-button" aria-label={`Edit ${item.name}`} onClick={() => setEditor(editorSubject(item))}>Edit subject</button>}</article>)}</div>
        {!isTeacher && subjects !== null && <JoinSubjectForm csrfToken={csrfToken} onJoined={addSubject} />}
      </section> : <>
        <div className={`chat-body${hasConversation ? ' has-conversation' : ''}`} ref={messageListRef}>
          {messagesLoading ? <p className="search-empty">Loading conversation…</p>
            : messagesError ? <p className="chat-error" role="alert">{messagesError}</p>
            : hasConversation ? <section className="conversation-content" aria-labelledby="conversation-title">
              <div className="conversation-title"><p><Icon name="bookCard" /><span>{subject.name}</span></p><h1 id="conversation-title">{activeChat?.title}</h1></div>
              <div className="date-separator"><span>{dateFormat.format(new Date(messages[0].created_at))}</span></div>
              <div className="message-log" role="log" aria-label="Chat messages">{messages.map(message => {
                const key = (message as LocalMessage).localKey ?? message.id
                const entering = liveMessageKeys.has(key)
                return message.role === 'assistant'
                ? <AssistantMessage key={key} chatId={activeChat!.id} message={message} csrfToken={csrfToken} entering={entering} />
                : <article className={`user-message${entering ? ' message-enter' : ''}`} key={key} aria-label="Your message"><div className="message-meta"><span className="visually-hidden">You</span><time dateTime={message.created_at}>{timeFormat.format(new Date(message.created_at))}</time></div><p>{message.content}</p></article>
              })}{waitingChatId === activeChat?.id && <TypingIndicator />}</div>
            </section> : <section className="chat-welcome" aria-labelledby="welcome-title"><h1 id="welcome-title">{subject.name}</h1><p>Ask a question, or try a quick prompt.</p><div className="activity-grid">
              {activities.map(item => <button className="activity-card" disabled={sending} onClick={() => setActivity(item)} key={item.id}><span className="card-icon-row"><Icon name={item.icon} /><Icon name="arrowRight" /></span><strong>{item.title}</strong><span>{item.description}</span></button>)}
            </div></section>}
        </div>
        <footer className="composer-area">
          {sendError && <p className="preview-notice chat-error" role="alert">{sendError}</p>}
          <form className="composer" onSubmit={handleSend}><label className="visually-hidden" htmlFor="message">Ask about {subject.name}</label><textarea ref={composerRef} id="message" name="message" rows={1} autoComplete="off" placeholder={hasConversation ? 'Ask a follow-up question…' : `Ask about ${subject.name}…`} value={draft} disabled={sending} onChange={event => setDraft(event.target.value)} onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); event.currentTarget.form?.requestSubmit() } }} /><div className="composer-controls"><span className="subject-chip">{subject.name}</span><button className="send-button" type="submit" aria-label="Send message" disabled={!draft.trim() || sending}><Icon name="arrowUp" /></button></div></form>
          <p className="composer-caption">{sending ? 'Lecly is thinking…' : hasConversation ? 'Answers use the subject’s materials when relevant.' : `Answers use ${subject.name} materials shared by your teacher.`}</p>
        </footer>
      </>}
      {subject && activity && <MaterialPicker key={`${subject.id}-${activity.id}`} subject={subject} activity={activity} onChoose={chooseMaterial} onClose={() => setActivity(null)} />}
    </main>
    <UserSettings dialogRef={settingsRef} user={user} onSignOut={onSignOut} />
    {isTeacher && editor && <SubjectEditor subject={editor === 'new' ? null : editor} csrfToken={csrfToken} onClose={() => setEditor(null)} onSaved={value => {
      setSubjectsError('')
      setSubjects(current => {
        const existing = current?.find(item => item.id === value.id)
        const updated: Subject = { id: value.id, name: value.title, teacher: existing?.teacher ?? { id: user.id, display_name: user.display_name } }
        return [...(current ?? []).filter(item => item.id !== value.id), updated].sort((a, b) => a.name.localeCompare(b.name))
      })
    }} />}
  </div>
}

export default App
