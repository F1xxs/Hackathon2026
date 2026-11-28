import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Icon } from '../Icons'
import { activities } from '../study-data'
import type { Activity } from '../study-data'
import type { User } from '../api/types'
import JoinSubjectForm from './JoinSubjectForm'
import CreateSubjectForm from './CreateSubjectForm'
import type { Subject as ApiSubject } from '../subjects/types'
import { useWorkspace } from '../hooks/useWorkspace'
import Sidebar from './Sidebar'
import UserSettings from './UserSettings'
import MaterialPicker from './MaterialPicker'
import AssistantMessage from './AssistantMessage'
import ProjectSelector from './ProjectSelector'
import { keepFocusInDialog } from '../lib/dialog'

const timeFormat = new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit' })
const dateFormat = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' })

type Theme = 'light' | 'dark'

function initialTheme(): Theme {
  try {
    const saved = localStorage.getItem('folio-theme')
    if (saved === 'light' || saved === 'dark') return saved
  } catch { /* Use the device preference when storage is unavailable. */ }
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

export default function Workspace({ user, csrfToken, onLogout }: { user: User; csrfToken: string; onLogout: () => Promise<void> }) {
  const [theme, setTheme] = useState<Theme>(initialTheme)
  const settingsRef = useRef<HTMLDialogElement>(null)
  const [route, setRoute] = useState(() => window.location.hash.slice(1) || '/')
  const routeChatId = route.startsWith('/chat/') ? route.split('/')[2] : undefined
  const { subjects, setSubjects, chats, setChats, projects, loading, messagesLoading, pending, error, projectError, send, createTest } = useWorkspace(routeChatId, user.role, csrfToken)
  const [selectedProject, setSelectedProject] = useState('')
  const [subjectDrafts, setSubjectDrafts] = useState<Record<string, string>>({})
  const [search, setSearch] = useState('')
  const [sidebarHidden, setSidebarHidden] = useState(false)
  const [activity, setActivity] = useState<Activity | 'materials' | null>(null)
  const [notice, setNotice] = useState('')
  const desktopSearchRef = useRef<HTMLInputElement>(null)
  const mobileSearchRef = useRef<HTMLInputElement>(null)
  const mobileSidebarRef = useRef<HTMLDialogElement>(null)
  const composerRef = useRef<HTMLTextAreaElement>(null)
  const messageListRef = useRef<HTMLDivElement>(null)
  const routeParts = route.split('/')
  const activeChat = routeParts[1] === 'chat' ? chats.find(chat => chat.id === routeParts[2]) : undefined
  const subject = subjects.find(subject => subject.id === (activeChat?.subjectId ?? (routeParts[1] === 'subject' ? routeParts[2] : undefined)))
  const projectId = activeChat ? activeChat.connectionId ?? '' : selectedProject
  const disconnected = !!projectId && !projects.some(project => project.id === projectId)
  const messages = activeChat?.messages ?? []
  const draft = activeChat?.draft ?? (subject ? subjectDrafts[subject.id] ?? '' : '')
  const hasConversation = messages.length > 0

  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme
    try { localStorage.setItem('folio-theme', theme) } catch { /* The selected theme still works for this session. */ }
  }, [theme])

  useEffect(() => {
    const navigate = () => { setRoute(window.location.hash.slice(1) || '/'); setActivity(null); setNotice(''); mobileSidebarRef.current?.close() }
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

  function setDraft(text: string) {
    if (activeChat) setChats(current => current.map(chat => chat.id === activeChat.id ? { ...chat, draft: text } : chat))
    else if (subject) setSubjectDrafts(current => ({ ...current, [subject.id]: text }))
  }

  async function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const text = draft.trim()
    if (!subject || !text || pending || disconnected) return
    if (await send(subject, text, projectId, activeChat)) {
      setSubjectDrafts(current => ({ ...current, [subject.id]: '' }))
    }
  }

  function addSubject(row: ApiSubject) {
    setSubjects(current => current.some(subject => subject.id === row.id) ? current : [...current, {
      id: row.id, title: row.name, description: `With ${row.teacher.display_name}`,
      icon: 'book', materialCount: 0, materials: [],
    }])
  }

  function changeProject(id: string) {
    setSelectedProject(id)
    if (activeChat && subject && id !== projectId) {
      setSubjectDrafts(current => ({ ...current, [subject.id]: '' }))
      window.location.hash = `/subject/${subject.id}`
    }
  }

  function chooseMaterial(material: string) {
    if (activity && activity !== 'materials') setDraft(`${activity.request} based on ${material}.`)
    else setDraft(`Help me understand ${material}.`)
    setActivity(null)
    requestAnimationFrame(() => composerRef.current?.focus())
  }

  const closeSidebar = () => mobileSidebarRef.current?.close()
  const sidebarProps = { subjects, user, chats, activeId: activeChat?.id, search, onSearch: setSearch, onNavigate: closeSidebar, onSettings: () => settingsRef.current?.showModal() }

  if (loading) return <main className="auth-loading" role="status">Loading your workspace…</main>

  return <div className={`app-layout${sidebarHidden ? ' sidebar-hidden' : ''}`}>
    <a className="skip-link" href="#main-content" onClick={event => { event.preventDefault(); document.getElementById('main-content')?.focus() }}>Skip to main content</a>
    <aside className="sidebar"><Sidebar {...sidebarProps} searchRef={desktopSearchRef} onCollapse={() => setSidebarHidden(true)} /></aside>
    <dialog className="mobile-sidebar-dialog" ref={mobileSidebarRef} aria-label="Subjects and conversations" onKeyDown={keepFocusInDialog} onClick={event => { if (event.target === event.currentTarget) closeSidebar() }}><div className="sidebar mobile-sidebar"><Sidebar {...sidebarProps} searchRef={mobileSearchRef} onCollapse={closeSidebar} /></div></dialog>
    <main id="main-content" className="workspace" tabIndex={-1}>
      <header className="workspace-header">
        <button className="icon-button show-sidebar" aria-label="Show sidebar" onClick={() => { if (window.matchMedia('(max-width: 760px)').matches) mobileSidebarRef.current?.showModal(); else setSidebarHidden(false) }}><Icon name="panel" /></button>
        <nav aria-label="Breadcrumb" className="breadcrumbs"><Icon name="book" /><a href="#/">My workspace</a><Icon name="chevronRight" />{subject ? <><a href={`#/subject/${subject.id}`}>{subject.title}</a><Icon name="chevronRight" /><span>{hasConversation ? 'Conversation' : 'New chat'}</span></> : <span>New chat</span>}</nav>
        <div className="header-actions">
        {activeChat && <button className={`icon-button bookmark-button${activeChat.saved ? ' is-saved' : ''}`} aria-label={activeChat.saved ? 'Unsave chat' : 'Save chat'} aria-pressed={!!activeChat.saved} onClick={() => setChats(current => current.map(chat => chat.id === activeChat.id ? { ...chat, saved: !chat.saved } : chat))}><Icon name="bookmark" /></button>}
        <button type="button" className="icon-button theme-toggle" aria-label="Dark theme" aria-pressed={theme === 'dark'} title={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'} onClick={() => setTheme(current => current === 'light' ? 'dark' : 'light')}>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            {theme === 'dark' ? <><circle cx="12" cy="12" r="4" /><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5" /></> : <path d="M20.9 13A9 9 0 0 1 11 3.1 9 9 0 1 0 20.9 13Z" />}
          </svg>
        </button>
        </div>
      </header>
      {!subject ? <section className="subject-selection" aria-labelledby="choose-subject-title"><h1 id="choose-subject-title">Choose a subject to start a chat</h1>{error && <p role="alert">{error}</p>}<p>Answers use the materials your teacher has shared for that subject.</p><div className="subject-grid">{subjects.map(item => <a className="subject-card" href={`#/subject/${item.id}`} key={item.id} aria-label={`Start a ${item.title} chat`}><span className="card-icon-row"><span className="card-icon"><Icon name="bookCard" /></span><Icon name="arrowCard" /></span><h2>{item.title}</h2><p>{item.description}</p></a>)}</div>{user.role === 'teacher' ? <CreateSubjectForm csrfToken={csrfToken} onCreated={addSubject} /> : <JoinSubjectForm csrfToken={csrfToken} onJoined={addSubject} />}</section> : <>
        <div className={`chat-body${hasConversation ? ' has-conversation' : ''}`} ref={messageListRef}>
          {messagesLoading && <p className="preview-notice" role="status">Loading messages…</p>}
          {hasConversation ? <section className="conversation-content" aria-labelledby="conversation-title">
            <div className="conversation-title"><p><Icon name={subject.icon} /><span>{subject.title}</span></p><h1 id="conversation-title">{activeChat?.title}</h1></div>
            <div className="date-separator"><span>{dateFormat.format(messages[0].time)}</span></div>
            <div className="message-log" role="log" aria-label="Chat messages">{messages.map(message => message.role === 'assistant' ? <AssistantMessage key={message.id} message={message} chatId={activeChat!.id} csrfToken={csrfToken} /> : <article className="user-message" key={message.id} aria-label="Your message"><div className="message-meta"><span className="visually-hidden">You</span><time dateTime={new Date(message.time).toISOString()}>{timeFormat.format(message.time)}</time></div><p>{message.text}</p></article>)}</div>
          </section> : <section className="chat-welcome" aria-labelledby="welcome-title"><h1 id="welcome-title">{subject.title}</h1><p>Ask a question, or choose a study activity.</p><div className="activity-grid">{activities.map(item => <button className="activity-card" disabled={pending || disconnected} onClick={() => { if (item.id === 'test') { void createTest(subject, projectId, activeChat); return } setDraft(`${item.request} for this subject.`) }} key={item.id}><span className="card-icon-row"><Icon name={item.icon} /><Icon name="arrowRight" /></span><strong>{item.title}</strong><span>{item.description}</span></button>)}</div></section>}
        </div>
        <footer className="composer-area">
          {activeChat && <button type="button" className="text-button" disabled={pending || disconnected} onClick={() => void createTest(subject, projectId, activeChat)}>{pending ? 'Creating test…' : 'Create a practice test'}</button>}
          <ProjectSelector projects={projects} selected={projectId} pending={pending} onChange={changeProject} />
          {(error || projectError) && <p className="preview-notice" role="alert">{error || projectError}</p>}
          {pending && <p className="preview-notice" role="status">{projectId ? 'Reviewing your project…' : 'Thinking…'}</p>}
          {notice && <p className="preview-notice" role="status">{notice}</p>}
          <form className="composer" onSubmit={event => void sendMessage(event)} aria-busy={pending}><label className="visually-hidden" htmlFor="message">Ask about {subject.title}</label><textarea ref={composerRef} id="message" name="message" rows={1} disabled={pending || messagesLoading} autoComplete="off" placeholder={hasConversation ? 'Ask a follow-up question…' : `Ask about ${subject.title}…`} value={draft} onChange={event => setDraft(event.target.value)} onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); event.currentTarget.form?.requestSubmit() } }} /><div className="composer-controls"><span className="subject-chip">{subject.title}</span><button className="send-button" type="submit" aria-label="Send message" disabled={!draft.trim() || pending || disconnected || messagesLoading}><Icon name="arrowUp" /></button></div></form>
          <p className="composer-caption">{projectId ? 'The AI can read files in the selected project. It cannot edit files or run commands.' : `Answers use ${subject.title} materials shared by your teacher.`}</p>
        </footer>
      </>}
      {subject && activity && <MaterialPicker key={`${subject.id}-${typeof activity === 'string' ? activity : activity.id}`} subject={subject} activity={activity} onChoose={chooseMaterial} onClose={() => setActivity(null)} />}
    </main>
    <UserSettings dialogRef={settingsRef} user={user} onLogout={onLogout} />
  </div>
}
