import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent as ReactKeyboardEvent, RefObject } from 'react'
import { BrandMark, Icon } from './Icons'
import type { AuthSession, User } from './auth/api'
import { ApiError } from './api/client'
import { createSubject, joinSubject, listAllSubjects } from './subjects/api'
import type { Subject } from './subjects/types'
import {
  createChat, getTest, listChats, listMessages, newClientId, requestTest, sendMessage, submitAttempt,
} from './tutor/api'
import type { AnswerInput, Attempt, Chat, Message, PublicQuestion } from './tutor/types'
import './App.css'

const timeFormat = new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit' })
const dateFormat = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' })
const chatHref = (id: string) => `#/chat/${encodeURIComponent(id)}`

const promptDrafts = [
  { id: 'flashcards', title: 'Make flashcards', description: 'Revise the key ideas.', icon: 'layers' as const, draft: 'Make flashcards covering the key ideas for this subject.' },
  { id: 'summary', title: 'Create a summary', description: 'Get a clear overview.', icon: 'bookActivity' as const, draft: 'Summarize this subject so far.' },
]

function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message
  if (error instanceof Error) return error.message
  return fallback
}

function keepFocusInDialog(event: ReactKeyboardEvent<HTMLDialogElement>) {
  if (event.key !== 'Tab') return
  const items = Array.from(event.currentTarget.querySelectorAll<HTMLElement>(
    'button:not(:disabled), a[href], input:not(:disabled), textarea:not(:disabled)',
  )).filter(element => element.getClientRects().length > 0 && (!(element instanceof HTMLInputElement) || element.type !== 'radio' || element.checked))
  const first = items[0]
  const last = items.at(-1)
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault()
    last?.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first?.focus()
  }
}

function Sidebar({ subjects, chatsBySubject, activeId, search, onSearch, searchRef, onNavigate, onCollapse, onSettings, user }: {
  subjects: Subject[]; chatsBySubject: Record<string, Chat[]>; activeId?: string
  search: string; onSearch: (value: string) => void
  searchRef: RefObject<HTMLInputElement | null>; onNavigate: () => void; onCollapse: () => void; onSettings: () => void
  user: User
}) {
  const treeId = useId()
  const initials = user.display_name.trim().split(/\s+/).slice(0, 2).map(part => Array.from(part)[0]).join('').toLocaleUpperCase()
  const [collapsed, setCollapsed] = useState<string[]>([])
  const query = search.trim().toLowerCase()
  const groups = subjects.map(subject => ({
    subject,
    chats: (chatsBySubject[subject.id] ?? []).filter(chat => `${subject.name} ${chat.title}`.toLowerCase().includes(query)),
  }))
  return <>
    <div className="sidebar-brand">
      <a href="#/" className="wordmark" aria-label="Folio home" onClick={onNavigate}><BrandMark /><span translate="no">folio</span></a>
      <button className="icon-button collapse-button" aria-label="Hide sidebar" onClick={onCollapse}><Icon name="panel" /></button>
    </div>
    <a className="new-chat" href="#/" onClick={onNavigate}><Icon name="plus" />New study chat</a>
    <div className="chat-search"><Icon name="search" /><input ref={searchRef} aria-label="Search your chats" name="chat-search" autoComplete="off" placeholder="Search your chats" value={search} onChange={event => { onSearch(event.target.value); setCollapsed([]) }} />{search && <button type="button" className="search-clear" aria-label="Clear search" onClick={() => { onSearch(''); setCollapsed([]); searchRef.current?.focus() }}><span aria-hidden="true">×</span></button>}</div>
    <nav className="subject-nav" aria-label="Subjects and conversations">
      <p className="nav-label">Your subjects</p>
      {groups.filter(group => !query || group.chats.length > 0).map(({ subject, chats: items }) => {
        const expanded = !collapsed.includes(subject.id)
        return <section className="subject-group" key={subject.id}>
          <button className="subject-toggle" aria-expanded={expanded} aria-controls={`${treeId}-${subject.id}`} onClick={() => setCollapsed(current => current.includes(subject.id) ? current.filter(id => id !== subject.id) : [...current, subject.id])}>
            <span className="subject-name">{subject.name}</span><span className="subject-toggle-sign" aria-hidden="true">{expanded ? '−' : '+'}</span>
          </button>
          <ul id={`${treeId}-${subject.id}`} className="chat-list" hidden={!expanded}>{items.map(chat => <li key={chat.id}><a href={chatHref(chat.id)} className={chat.id === activeId ? 'chat-link is-active' : 'chat-link'} aria-current={chat.id === activeId ? 'page' : undefined} title={chat.title} onClick={onNavigate}><span>{chat.title}</span></a></li>)}</ul>
        </section>
      })}
      {query && groups.every(group => group.chats.length === 0) && <p className="search-empty">No chats match “{search}”. Try a subject name.</p>}
      {!query && subjects.length === 0 && <p className="search-empty">No subjects yet.</p>}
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

/** Teacher-only. Creating a subject returns a one-time join code to share with students. */
function CreateSubjectForm({ csrfToken, onCreated }: { csrfToken: string; onCreated: (subject: Subject) => void }) {
  const [name, setName] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [createdCode, setCreatedCode] = useState<{ name: string; code: string } | null>(null)
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!name.trim()) return
    setPending(true)
    setError('')
    try {
      const subject = await createSubject(name.trim(), csrfToken)
      setCreatedCode({ name: subject.name, code: subject.join_code })
      setName('')
      onCreated(subject)
    } catch (caught) {
      setError(errorMessage(caught, 'Unable to create that subject. Please try again.'))
    } finally {
      setPending(false)
    }
  }
  return <>
    {createdCode && <p className="join-code-banner">“{createdCode.name}” created. Share this join code with students: <strong>{createdCode.code}</strong></p>}
    <form className="onboarding-form" onSubmit={submit}>
      <label className="visually-hidden" htmlFor="subject-name">Subject name</label>
      <input id="subject-name" name="subject-name" autoComplete="off" placeholder="New subject name" value={name} onChange={event => setName(event.target.value)} disabled={pending} />
      <button type="submit" className="new-chat onboarding-submit" disabled={pending || !name.trim()}>{pending ? 'Creating…' : 'Create subject'}</button>
      {error && <p className="chat-error" role="alert">{error}</p>}
    </form>
  </>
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
      {attempt?.feedback && <p>{attempt.feedback}</p>}
      {attempt?.grading_status === 'pending' && <button type="button" className="text-button" onClick={refreshGrading}>Check grading</button>}
    </div>}
  </div>
}

function AssistantMessage({ chatId, message, csrfToken }: { chatId: string; message: Message; csrfToken: string }) {
  return <article className="assistant-message" aria-label="Folio reply">
    <div className="assistant-heading"><span className="assistant-mark"><BrandMark /></span><strong>Folio</strong><span>Your study companion</span></div>
    <div className="assistant-content">
      {message.content.split('\n').filter(Boolean).map((paragraph, index) => <p key={index}>{paragraph}</p>)}
      {message.test && <PracticeQuestionCard chatId={chatId} question={message.test} csrfToken={csrfToken} />}
    </div>
  </article>
}

function App({ session, onSignOut }: { session: AuthSession; onSignOut: () => Promise<void> }) {
  const { user } = session
  const csrfToken = session.session.csrf_token
  const [theme, setTheme] = useState<Theme>(initialTheme)
  const settingsRef = useRef<HTMLDialogElement>(null)
  const [subjects, setSubjects] = useState<Subject[] | null>(null)
  const [subjectsError, setSubjectsError] = useState('')
  const [chatsBySubject, setChatsBySubject] = useState<Record<string, Chat[]>>({})
  const [messagesByChat, setMessagesByChat] = useState<Record<string, Message[]>>({})
  const [messagesLoading, setMessagesLoading] = useState(false)
  const [messagesError, setMessagesError] = useState('')
  const [route, setRoute] = useState(() => window.location.hash.slice(1) || '/')
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  const [search, setSearch] = useState('')
  const [sidebarHidden, setSidebarHidden] = useState(false)
  const [sending, setSending] = useState(false)
  const [sendError, setSendError] = useState('')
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
  const draftKey = activeChat?.id ?? (subject ? `new:${subject.id}` : '')
  const draft = draftKey ? drafts[draftKey] ?? '' : ''
  const hasConversation = messages.length > 0

  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme
    try { localStorage.setItem('folio-theme', theme) } catch { /* The selected theme still works for this session. */ }
  }, [theme])

  useEffect(() => {
    const navigate = () => { setRoute(window.location.hash.slice(1) || '/'); setSendError(''); mobileSidebarRef.current?.close() }
    window.addEventListener('hashchange', navigate)
    return () => window.removeEventListener('hashchange', navigate)
  }, [])

  useEffect(() => {
    const searchShortcut = (event: KeyboardEvent) => {
      if (settingsRef.current?.open) return
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        if (window.matchMedia('(max-width: 760px)').matches) { if (!mobileSidebarRef.current?.open) mobileSidebarRef.current?.showModal(); mobileSearchRef.current?.focus() }
        else { setSidebarHidden(false); requestAnimationFrame(() => desktopSearchRef.current?.focus()) }
      }
    }
    window.addEventListener('keydown', searchShortcut)
    return () => window.removeEventListener('keydown', searchShortcut)
  }, [])

  useLayoutEffect(() => { const list = messageListRef.current; if (list) list.scrollTop = list.scrollHeight }, [route, messages.length])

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
  }, [])

  // Load messages for the active chat the first time it's opened.
  useEffect(() => {
    if (!activeChat || messagesByChat[activeChat.id]) return
    const controller = new AbortController()
    setMessagesLoading(true)
    setMessagesError('')
    listMessages(activeChat.id, controller.signal).then(loaded => {
      if (!controller.signal.aborted) setMessagesByChat(current => ({ ...current, [activeChat.id]: loaded }))
    }).catch(error => {
      if (!controller.signal.aborted) setMessagesError(errorMessage(error, 'Unable to load this conversation.'))
    }).finally(() => {
      if (!controller.signal.aborted) setMessagesLoading(false)
    })
    return () => controller.abort()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeChat?.id])

  function addSubject(created: Subject) {
    setSubjects(current => [...(current ?? []), created])
    setChatsBySubject(current => ({ ...current, [created.id]: [] }))
  }

  function setDraft(text: string) {
    if (draftKey) setDrafts(current => ({ ...current, [draftKey]: text }))
  }

  async function handleSend(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const text = draft.trim()
    if (!subject || !text || sending) return
    setSending(true)
    setSendError('')
    try {
      let chat = activeChat
      if (!chat) {
        chat = await createChat(subject.id, text.length > 60 ? `${text.slice(0, 59)}…` : text, csrfToken)
        setChatsBySubject(current => ({ ...current, [subject.id]: [...(current[subject.id] ?? []), chat!] }))
      }
      setDraft('')
      const result = await sendMessage(chat.id, text, newClientId(), csrfToken)
      setMessagesByChat(current => ({
        ...current,
        [chat!.id]: [...(current[chat!.id] ?? []), result.user_message, result.assistant_message],
      }))
      if (!activeChat) window.location.hash = `/chat/${chat.id}`
    } catch (error) {
      setSendError(errorMessage(error, 'The tutor could not respond. Please try again.'))
      setDraft(text)
    } finally {
      setSending(false)
    }
  }

  async function handleCreateTest() {
    if (!subject || sending) return
    setSending(true)
    setSendError('')
    try {
      let chat = activeChat
      if (!chat) {
        chat = await createChat(subject.id, 'Practice test', csrfToken)
        setChatsBySubject(current => ({ ...current, [subject.id]: [...(current[subject.id] ?? []), chat!] }))
      }
      const question = await requestTest(chat.id, { clientRequestId: newClientId() }, csrfToken)
      const asMessage: Message = {
        id: question.test_id, role: 'assistant', content: question.question_text,
        created_at: question.presented_at, test: question,
      }
      setMessagesByChat(current => ({ ...current, [chat!.id]: [...(current[chat!.id] ?? []), asMessage] }))
      if (!activeChat) window.location.hash = `/chat/${chat.id}`
    } catch (error) {
      setSendError(errorMessage(error, 'Unable to create a practice test right now. Please try again.'))
    } finally {
      setSending(false)
    }
  }

  const closeSidebar = () => mobileSidebarRef.current?.close()
  const sidebarProps = {
    subjects: subjects ?? [], chatsBySubject, activeId: activeChat?.id, search, onSearch: setSearch,
    onNavigate: closeSidebar, onSettings: () => settingsRef.current?.showModal(), user,
  }

  return <div className={`app-layout${sidebarHidden ? ' sidebar-hidden' : ''}`}>
    <a className="skip-link" href="#main-content" onClick={event => { event.preventDefault(); document.getElementById('main-content')?.focus() }}>Skip to main content</a>
    <aside className="sidebar"><Sidebar {...sidebarProps} searchRef={desktopSearchRef} onCollapse={() => setSidebarHidden(true)} /></aside>
    <dialog className="mobile-sidebar-dialog" ref={mobileSidebarRef} aria-label="Subjects and conversations" onKeyDown={keepFocusInDialog} onClick={event => { if (event.target === event.currentTarget) closeSidebar() }}><div className="sidebar mobile-sidebar"><Sidebar {...sidebarProps} searchRef={mobileSearchRef} onCollapse={closeSidebar} /></div></dialog>
    <main id="main-content" className="workspace" tabIndex={-1}>
      <header className="workspace-header">
        <button className="icon-button show-sidebar" aria-label="Show sidebar" onClick={() => { if (window.matchMedia('(max-width: 760px)').matches) mobileSidebarRef.current?.showModal(); else setSidebarHidden(false) }}><Icon name="panel" /></button>
        <nav aria-label="Breadcrumb" className="breadcrumbs"><Icon name="book" /><a href="#/">My workspace</a><Icon name="chevronRight" />{subject ? <><a href={`#/subject/${subject.id}`}>{subject.name}</a><Icon name="chevronRight" /><span>{hasConversation ? activeChat?.title : 'New chat'}</span></> : <span>New chat</span>}</nav>
        <div className="header-actions">
          <button type="button" className="icon-button theme-toggle" aria-label="Dark theme" aria-pressed={theme === 'dark'} title={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'} onClick={() => setTheme(current => current === 'light' ? 'dark' : 'light')}>
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              {theme === 'dark' ? <><circle cx="12" cy="12" r="4" /><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5" /></> : <path d="M20.9 13A9 9 0 0 1 11 3.1 9 9 0 1 0 20.9 13Z" />}
            </svg>
          </button>
        </div>
      </header>
      {!subject ? <section className="subject-selection" aria-labelledby="choose-subject-title">
        <h1 id="choose-subject-title">Choose a subject to start a chat</h1>
        <p>Answers use the materials your teacher has shared for that subject.</p>
        {subjectsError && <p className="chat-error" role="alert">{subjectsError}</p>}
        {subjects === null ? <p className="search-empty">Loading your subjects…</p> : <>
          {subjects.length > 0 && <div className="subject-grid">{subjects.map(item => <a className="subject-card" href={`#/subject/${item.id}`} key={item.id} aria-label={`Start a ${item.name} chat`}><span className="card-icon-row"><span className="card-icon"><Icon name="bookCard" /></span><Icon name="arrowCard" /></span><h2>{item.name}</h2><p>Taught by {item.teacher.display_name}</p></a>)}</div>}
          {user.role === 'teacher'
            ? <CreateSubjectForm csrfToken={csrfToken} onCreated={addSubject} />
            : <JoinSubjectForm csrfToken={csrfToken} onJoined={addSubject} />}
        </>}
      </section> : <>
        <div className={`chat-body${hasConversation ? ' has-conversation' : ''}`} ref={messageListRef}>
          {messagesLoading ? <p className="search-empty">Loading conversation…</p>
            : messagesError ? <p className="chat-error" role="alert">{messagesError}</p>
            : hasConversation ? <section className="conversation-content" aria-labelledby="conversation-title">
              <div className="conversation-title"><p><Icon name="bookCard" /><span>{subject.name}</span></p><h1 id="conversation-title">{activeChat?.title}</h1></div>
              <div className="date-separator"><span>{dateFormat.format(new Date(messages[0].created_at))}</span></div>
              <div className="message-log" role="log" aria-label="Chat messages">{messages.map(message => message.role === 'assistant'
                ? <AssistantMessage key={message.id} chatId={activeChat!.id} message={message} csrfToken={csrfToken} />
                : <article className="user-message" key={message.id} aria-label="Your message"><div className="message-meta"><span className="visually-hidden">You</span><time dateTime={message.created_at}>{timeFormat.format(new Date(message.created_at))}</time></div><p>{message.content}</p></article>)}</div>
            </section> : <section className="chat-welcome" aria-labelledby="welcome-title"><h1 id="welcome-title">{subject.name}</h1><p>Ask a question, or try a quick prompt.</p><div className="activity-grid">
              <button className="activity-card" onClick={handleCreateTest} disabled={sending}><span className="card-icon-row"><Icon name="test" /><Icon name="arrowRight" /></span><strong>Create a test</strong><span>Check your understanding.</span></button>
              {promptDrafts.map(item => <button className="activity-card" onClick={() => setDraft(item.draft)} key={item.id}><span className="card-icon-row"><Icon name={item.icon} /><Icon name="arrowRight" /></span><strong>{item.title}</strong><span>{item.description}</span></button>)}
            </div></section>}
        </div>
        <footer className="composer-area">
          {sendError && <p className="preview-notice chat-error" role="alert">{sendError}</p>}
          <form className="composer" onSubmit={handleSend}><label className="visually-hidden" htmlFor="message">Ask about {subject.name}</label><textarea ref={composerRef} id="message" name="message" rows={1} autoComplete="off" placeholder={hasConversation ? 'Ask a follow-up question…' : `Ask about ${subject.name}…`} value={draft} disabled={sending} onChange={event => setDraft(event.target.value)} onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); event.currentTarget.form?.requestSubmit() } }} /><div className="composer-controls"><span className="subject-chip">{subject.name}</span><button className="send-button" type="submit" aria-label="Send message" disabled={!draft.trim() || sending}><Icon name="arrowUp" /></button></div></form>
          <p className="composer-caption">{sending ? 'Folio is thinking…' : hasConversation ? 'Answers use the subject’s materials when relevant.' : `Answers use ${subject.name} materials shared by your teacher.`}</p>
        </footer>
      </>}
    </main>
    <UserSettings dialogRef={settingsRef} user={user} onSignOut={onSignOut} />
  </div>
}

export default App
