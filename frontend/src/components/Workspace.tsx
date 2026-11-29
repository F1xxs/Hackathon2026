import { lazy, Suspense, useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Icon } from '../Icons'
import { activities } from '../study-data'
import type { User } from '../api/types'
import SubjectEditor from '../subjects/SubjectEditor'
import SubjectCatalog from './SubjectCatalog'
import MaterialPicker from './MaterialPicker'
import type { Activity, Chat, Subject } from '../study-data'
import type { Subject as ApiSubject } from '../subjects/types'
import { asSubject } from '../api/mappers'
import { useWorkspace } from '../hooks/useWorkspace'
import Sidebar from './Sidebar'
import DeleteConfirmation from './DeleteConfirmation'
import UserSettings from './UserSettings'
import AssistantMessage from './AssistantMessage'
import TypingIndicator from './TypingIndicator'
import ProjectSelector from './ProjectSelector'
import ReconnectProject from './ReconnectProject'
import ProjectHints from '../watchdog/ProjectHints'
import { HintPromotion } from '../watchdog/HintPromotion'
import { keepFocusInDialog } from '../lib/dialog'
import { themePersona } from '../tutor/ThemePersona'

const AnalyticsPage = lazy(() => import('../statistics/StatisticsPage').then(module => ({ default: module.StatisticsPage })))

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
  const [hintPromotion] = useState(() => new HintPromotion())
  const settingsRef = useRef<HTMLDialogElement>(null)
  const [route, setRoute] = useState(() => window.location.hash.slice(1) || '/')
  const routeChatId = route.startsWith('/chat/') ? route.split('/')[2] : undefined
  const { deleteChat, deletingChatId, reloadMessages, toggleSaved, subjects, setSubjects, chats, setChats, projects, loading, messagesLoading, pending, waitingChatId, loadingLabel, updatingProject, error, projectError, send, updateProject } = useWorkspace(routeChatId, user.role, route)
  const [chatToDelete, setChatToDelete] = useState<Chat | null>(null)
  const [selectedProject, setSelectedProject] = useState('')
  const [editor, setEditor] = useState<Subject | 'new' | null>(null)
  const [subjectNotice, setSubjectNotice] = useState('')
  const [activity, setActivity] = useState<Activity | null>(null)
  const [reconnectId, setReconnectId] = useState('')
  const [subjectDrafts, setSubjectDrafts] = useState<Record<string, string>>({})
  const [search, setSearch] = useState('')
  const [sidebarHidden, setSidebarHidden] = useState(false)
  const desktopSearchRef = useRef<HTMLInputElement>(null)
  const mobileSearchRef = useRef<HTMLInputElement>(null)
  const mobileSidebarRef = useRef<HTMLDialogElement>(null)
  const composerRef = useRef<HTMLTextAreaElement>(null)
  const messageListRef = useRef<HTMLDivElement>(null)
  const routeParts = route.split('/')
  const activeChat = routeParts[1] === 'chat' ? chats.find(chat => chat.id === routeParts[2]) : undefined
  const subject = subjects.find(subject => subject.id === (activeChat?.subjectId ?? (routeParts[1] === 'subject' ? routeParts[2] : undefined)))
  const projectId = activeChat ? activeChat.connectionId ?? '' : selectedProject
  const disconnected = !!projectId && !projects.some(project => project.id === projectId && project.connected)
  const messages = activeChat?.messages ?? []
  const draft = activeChat?.draft ?? (subject ? subjectDrafts[subject.id] ?? '' : '')
  const hasConversation = messages.length > 0
  const replyPending = !!waitingChatId && waitingChatId === activeChat?.id
  const analytics = route === '/analytics'
  const isTeacher = user.role === 'teacher'

  useEffect(() => {
    console.info('[watchdog hints] workspace project=%s route=%s', projectId || '<none>', route)
  }, [projectId, route])

  useLayoutEffect(() => {
    return () => hintPromotion.invalidate()
  }, [hintPromotion, route, activeChat?.id, projectId, pending])

  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme
    try { localStorage.setItem('folio-theme', theme) } catch { /* The selected theme still works for this session. */ }
  }, [theme])

  useEffect(() => {
    const navigate = () => { hintPromotion.invalidate(); setRoute(window.location.hash.slice(1) || '/'); setActivity(null); setEditor(null); setReconnectId(''); mobileSidebarRef.current?.close() }
    window.addEventListener('hashchange', navigate)
    return () => window.removeEventListener('hashchange', navigate)
  }, [hintPromotion])

  useEffect(() => {
    const searchShortcut = (event: KeyboardEvent) => {
      if (settingsRef.current?.open || editor || activity) return
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        if (window.matchMedia('(max-width: 760px)').matches) { if (!mobileSidebarRef.current?.open) mobileSidebarRef.current?.showModal(); mobileSearchRef.current?.focus() }
        else { setSidebarHidden(false); requestAnimationFrame(() => desktopSearchRef.current?.focus()) }
      }
    }
    window.addEventListener('keydown', searchShortcut)
    return () => window.removeEventListener('keydown', searchShortcut)
  }, [editor, activity])

  useLayoutEffect(() => { const list = messageListRef.current; if (list) list.scrollTop = list.scrollHeight }, [route, messages.length, waitingChatId])

  useEffect(() => {
    if (!subject?.id || editor || activity || !window.matchMedia('(min-width: 761px)').matches) return
    const frame = requestAnimationFrame(() => composerRef.current?.focus({ preventScroll: true }))
    return () => cancelAnimationFrame(frame)
  }, [subject?.id, activeChat?.id, editor, activity])

  function setDraft(update: string | ((draft: string) => string)) {
    const nextDraft = (current: string) => typeof update === 'function' ? update(current) : update
    if (activeChat) setChats(current => current.map(chat => chat.id === activeChat.id ? { ...chat, draft: nextDraft(chat.draft ?? '') } : chat))
    else if (subject) setSubjectDrafts(current => ({ ...current, [subject.id]: nextDraft(current[subject.id] ?? '') }))
  }

  async function addHintToChat(loadContext: () => Promise<string | null>) {
    if (pending || !subject) return
    const applied = await hintPromotion.apply(async () => {
      const context = await loadContext()
      return (window.location.hash.slice(1) || '/') === route ? context : null
    }, setDraft)
    if (applied) requestAnimationFrame(() => composerRef.current?.focus())
  }

  async function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const text = draft.trim()
    if (!subject || !text || pending || messagesLoading) return
    hintPromotion.invalidate()
    const submittedComposer = composerRef.current
    const restoreFocus = event.currentTarget.contains(document.activeElement)
    if (await send(subject, text, projectId, activeChat)) {
      setSubjectDrafts(current => ({ ...current, [subject.id]: '' }))
    }
    // Clicking Send can move focus to its button, which is disabled during the request.
    // Restore only our own input; leave search fields and open dialogs alone.
    requestAnimationFrame(() => {
      if (!restoreFocus || !submittedComposer || composerRef.current !== submittedComposer ||
          submittedComposer.readOnly || document.querySelector('dialog[open]')) return
      if (document.activeElement === document.body || document.activeElement === submittedComposer) {
        submittedComposer.focus({ preventScroll: true })
      }
    })
  }

  function addSubject(row: ApiSubject) {
    setSubjects(current => current.some(subject => subject.id === row.id) ? current : [...current, asSubject(row)])
  }

  function changeProject(id: string) {
    if (!activeChat) {
      startProjectChat(id)
      return
    }
    if (disconnected && id) {
      setReconnectId(id)
      return
    }
    if (!projectId || !id) {
      void updateProject(activeChat, id || null)
      return
    }
    startProjectChat(id)
  }

  function startProjectChat(id: string) {
    hintPromotion.invalidate()
    setReconnectId('')
    setSelectedProject(id)
    if (activeChat && subject && id !== projectId) {
      setSubjectDrafts(current => ({ ...current, [subject.id]: '' }))
      window.location.hash = `/subject/${subject.id}`
    }
  }

  function chooseMaterial(material: string) {
    if (!activity || !subject) return
    setDraft(`${activity.request} based on ${material}.`)
    setActivity(null)
    requestAnimationFrame(() => composerRef.current?.focus())
  }

  function requestActivity(text: string) {
    if (!activity || !subject) return
    setDraft(`${activity.request}: ${text}`)
    setActivity(null)
    requestAnimationFrame(() => composerRef.current?.focus())
  }

  function startSubjectChat(target: Subject) {
    if (pending) return
    hintPromotion.invalidate()
    setSubjectDrafts(current => ({ ...current, [target.id]: '' }))
    setSelectedProject('')
    setSearch('')
    setActivity(null)
    setReconnectId('')
    mobileSidebarRef.current?.close()
    window.location.hash = `/subject/${target.id}`
    requestAnimationFrame(() => composerRef.current?.focus())
  }

  const openSubjectEditor = () => { mobileSidebarRef.current?.close(); setEditor('new') }
  const closeSidebar = () => mobileSidebarRef.current?.close()
  const sidebarProps = { onDelete: setChatToDelete, deletingChatId, pending, subjects, user, chats, activeId: activeChat?.id, activeSubjectId: subject?.id, search, onSearch: setSearch, onNavigate: closeSidebar, onSettings: () => settingsRef.current?.showModal(), onCreate: openSubjectEditor, onNewChat: startSubjectChat, analytics, catalogLoading: loading }

  if (loading) return <main className="auth-loading" role="status">Loading your workspace…</main>

  return <div className={`app-layout${sidebarHidden ? ' sidebar-hidden' : ''}`}
    onClickCapture={event => {
      if (!(event.target instanceof Element && event.target.closest('.theme-toggle'))) themePersona.interrupt()
    }}
    onKeyDownCapture={event => {
      if (!(event.target instanceof Element && event.target.closest('.theme-toggle') && (event.key === 'Enter' || event.key === ' '))) themePersona.interrupt()
    }}
    onInputCapture={() => themePersona.interrupt()}
  >
    <a className="skip-link" href="#main-content" onClick={event => { event.preventDefault(); document.getElementById('main-content')?.focus() }}>Skip to main content</a>
    <button type="button" className="icon-button desktop-sidebar-toggle" aria-label={sidebarHidden ? 'Show sidebar' : 'Hide sidebar'} aria-expanded={!sidebarHidden} aria-controls="desktop-sidebar" onClick={() => setSidebarHidden(current => !current)}><Icon name="chevronRight" /></button>
    <aside id="desktop-sidebar" className="sidebar" inert={sidebarHidden}><Sidebar {...sidebarProps} searchRef={desktopSearchRef} onCollapse={() => setSidebarHidden(true)} /></aside>
    <dialog className="mobile-sidebar-dialog" ref={mobileSidebarRef} aria-label="Subjects and conversations" onKeyDown={keepFocusInDialog} onClick={event => { if (event.target === event.currentTarget) closeSidebar() }}><div className="sidebar mobile-sidebar"><Sidebar {...sidebarProps} mobile searchRef={mobileSearchRef} onCollapse={closeSidebar} /></div></dialog>
    <main id="main-content" className="workspace" tabIndex={-1}>
      <header className="workspace-header">
        <button type="button" className="icon-button show-sidebar" aria-label="Show sidebar" onClick={() => mobileSidebarRef.current?.showModal()}><Icon name="chevronRight" /></button>
        <nav aria-label="Breadcrumb" className="breadcrumbs"><Icon name="book" /><a href="#/">My workspace</a><Icon name="chevronRight" />{analytics ? <span>Analytics</span> : subject ? <><a href={`#/subject/${subject.id}`}>{subject.title}</a><Icon name="chevronRight" /><span>{hasConversation ? 'Conversation' : 'New chat'}</span></> : <span>New chat</span>}</nav>
        <div className="header-actions">
        {isTeacher && subject && !analytics && <button type="button" className="manage-subject-button" onClick={() => setEditor(subject)}>Edit subject</button>}
        {subject && !analytics && <button type="button" className={`icon-button bookmark-button${activeChat?.saved ? ' is-saved' : ''}`} aria-label={activeChat?.saved ? 'Unpin chat' : 'Pin chat'} aria-pressed={!!activeChat?.saved} disabled={pending} onClick={() => void toggleSaved(subject, projectId, activeChat, draft)}><Icon name="bookmark" /></button>}
        <button type="button" className="icon-button theme-toggle" aria-label="Dark theme" aria-pressed={theme === 'dark'} title={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'} onClick={() => { themePersona.switchedTheme(); setTheme(current => current === 'light' ? 'dark' : 'light') }}>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            {theme === 'dark' ? <><circle cx="12" cy="12" r="4" /><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5" /></> : <path d="M20.9 13A9 9 0 0 1 11 3.1 9 9 0 1 0 20.9 13Z" />}
          </svg>
        </button>
        </div>
      </header>
      {subjectNotice && <p className="preview-notice" role="status">{subjectNotice}</p>}
      {analytics ? isTeacher ? <section className="analytics-view" aria-label="Teacher analytics"><Suspense fallback={<p role="status">Loading analytics…</p>}><AnalyticsPage csrfToken={csrfToken} /></Suspense></section>
        : <section className="subject-selection"><h1>Teacher access required</h1><p>Analytics is available to teachers.</p><a href="#/">Back to workspace</a></section>
        : !subject ? <SubjectCatalog subjects={subjects} user={user} csrfToken={csrfToken} error={error} onCreate={openSubjectEditor} onEdit={setEditor} onJoined={addSubject} /> : <>
        <div className={`chat-body${hasConversation ? ' has-conversation' : ''}`} ref={messageListRef}>
          {messagesLoading && <p className="preview-notice" role="status">Loading messages…</p>}
          {hasConversation ? <section className="conversation-content" aria-labelledby="conversation-title">
            <div className="conversation-title"><p><Icon name={subject.icon} /><span>{subject.title}</span></p><h1 id="conversation-title">{activeChat?.title}</h1></div>
            <div className="date-separator"><span>{dateFormat.format(messages[0].time)}</span></div>
            <div className="message-log" role="log" aria-label="Chat messages">{messages.map(message => message.role === 'assistant' ? <AssistantMessage key={message.localKey ?? message.id} entering={!!message.entering} message={message} chatId={activeChat!.id} csrfToken={csrfToken} onAttempt={() => reloadMessages(activeChat!.id)} /> : <article className={`user-message${message.entering ? ' message-enter' : ''}`} key={message.localKey ?? message.id} aria-label="Your message"><div className="message-meta"><span className="visually-hidden">You</span><time dateTime={new Date(message.time).toISOString()}>{timeFormat.format(message.time)}</time></div><p>{message.text}</p></article>)}{replyPending && <TypingIndicator label={loadingLabel} />}</div>
          </section> : <section className="chat-welcome" aria-labelledby="welcome-title"><h1 id="welcome-title">{subject.title}</h1><p>Ask a question, or choose a study activity.</p><div className="activity-grid">{activities.map(item => <button className="activity-card" disabled={pending} onClick={() => setActivity(item)} key={item.id}><span className="card-icon-row"><Icon name={item.icon} /><Icon name="arrowRight" /></span><strong>{item.title}</strong><span>{item.description}</span></button>)}</div></section>}
        </div>
        <footer className="composer-area">
          {reconnectId && activeChat && <ReconnectProject name={projects.find(project => project.id === reconnectId)?.name ?? 'selected project'} pending={pending}
            onConfirm={() => { void updateProject(activeChat, reconnectId).then(success => { if (success) setReconnectId('') }) }}
            onNewChat={() => startProjectChat(reconnectId)} onCancel={() => setReconnectId('')} />}

          {(error || projectError) && <p className="preview-notice" role="alert">{error || projectError}</p>}
          {updatingProject && <p className="preview-notice" role="status">Updating project…</p>}
          <form className="composer" onSubmit={event => void sendMessage(event)} aria-busy={replyPending}><label className="visually-hidden" htmlFor="message">Ask about {subject.title}</label><textarea ref={composerRef} id="message" name="message" rows={1} readOnly={replyPending || messagesLoading} aria-busy={replyPending || messagesLoading} autoComplete="off" placeholder={replyPending ? 'Waiting for a reply…' : messagesLoading ? 'Loading conversation…' : hasConversation ? 'Ask a follow-up question…' : `Ask about ${subject.title}…`} value={draft} onChange={event => setDraft(event.target.value)} onKeyDown={event => { if (pending || messagesLoading) return; if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); event.currentTarget.form?.requestSubmit() } }} /><div className="composer-controls"><ProjectSelector projects={projects} selected={projectId} pending={pending} onChange={changeProject} />{projectId && <ProjectHints key={projectId} projectId={projectId} projectName={projects.find(project => project.id === projectId)?.name} csrfToken={csrfToken} canAsk={!pending} onAddToChat={addHintToChat} />}<div className="composer-activities" role="group" aria-label="Study activities">{activities.map(item => <button type="button" key={item.id} className="icon-button composer-activity" aria-label={item.title} title={item.title} disabled={pending || messagesLoading} onClick={() => setActivity(item)}><Icon name={item.icon} /></button>)}</div><span className="subject-chip">{subject.title}</span><button className="send-button" type="submit" aria-label="Send message" disabled={!draft.trim() || pending || messagesLoading}><Icon name="arrowUp" /></button></div></form>
          <p className="composer-caption">{disconnected ? 'Project disconnected. You can keep chatting, but local files are unavailable.' : projectId ? 'The AI can read files in the selected project when needed. It cannot edit files or run commands.' : `Answers use ${subject.title} materials shared by your teacher.`}</p>
        </footer>
      </>}
      {subject && activity && <MaterialPicker key={`${subject.id}-${activity.id}`} subject={subject} activity={activity} onChoose={chooseMaterial} onRequest={requestActivity} onClose={() => setActivity(null)} />}
    </main>
    {chatToDelete && <DeleteConfirmation kind="chat" name={chatToDelete.title} description="This will remove the conversation from your history. Its questions and practice results are retained for teacher statistics." onConfirm={() => deleteChat(chatToDelete)} onCancel={() => setChatToDelete(null)} />}
    <UserSettings dialogRef={settingsRef} user={user} onLogout={onLogout} />
    {isTeacher && editor && <SubjectEditor key={editor === 'new' ? 'new' : editor.id} subject={editor === 'new' ? null : editor} csrfToken={csrfToken} onClose={() => setEditor(null)} onDeleted={id => {
      setSubjects(current => current.filter(item => item.id !== id))
      setChats(current => current.filter(item => item.subjectId !== id))
      setSubjectDrafts(current => Object.fromEntries(Object.entries(current).filter(([key]) => key !== id)))
      setEditor(null)
      setActivity(null)
      setSubjectNotice('Subject deleted for you and all enrolled students.')
      window.location.hash = '/'
    }} onSaved={value => {
      setSubjects(current => [...current.filter(item => item.id !== value.id), value].sort((a, b) => a.title.localeCompare(b.title)))
    }} />}
  </div>
}
