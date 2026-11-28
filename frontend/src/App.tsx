import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent as ReactKeyboardEvent, RefObject } from 'react'
import { BrandMark, Icon } from './Icons'
import { activities, initialChats, subjects } from './study-data'
import type { Activity, Chat, Message, Subject } from './study-data'
import type { User } from './auth/api'
import './App.css'

const timeFormat = new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit' })
const dateFormat = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' })
const chatHref = (id: string) => `#/chat/${encodeURIComponent(id)}`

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

function Sidebar({ chats, activeId, search, onSearch, searchRef, onNavigate, onCollapse, onSettings, user }: {
  chats: Chat[]; activeId?: string; search: string; onSearch: (value: string) => void
  searchRef: RefObject<HTMLInputElement | null>; onNavigate: () => void; onCollapse: () => void; onSettings: () => void
  user: User
}) {
  const treeId = useId()
  const initials = user.display_name.trim().split(/\s+/).slice(0, 2).map(part => Array.from(part)[0]).join('').toLocaleUpperCase()
  const [collapsed, setCollapsed] = useState<string[]>([])
  const query = search.trim().toLowerCase()
  const groups = subjects.map(subject => ({ subject, chats: chats.filter(chat => chat.subjectId === subject.id && `${subject.title} ${chat.title}`.toLowerCase().includes(query)) }))
  const pinned = groups.flatMap(group => group.chats.filter(chat => chat.saved))
  const hasPins = chats.some(chat => chat.saved)
  const pinsExpanded = !collapsed.includes('pinned')
  return <>
    <div className="sidebar-brand">
      <a href="#/" className="wordmark" aria-label="Folio home" onClick={onNavigate}><BrandMark /><span translate="no">folio</span></a>
      <button className="icon-button collapse-button" aria-label="Hide sidebar" onClick={onCollapse}><Icon name="panel" /></button>
    </div>
    <a className="new-chat" href="#/" onClick={onNavigate}><Icon name="plus" />New study chat</a>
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
      <p className="nav-label">Your subjects</p>
      {groups.filter(group => !query || group.chats.length > 0).map(({ subject, chats: items }) => {
        const expanded = !collapsed.includes(subject.id)
        return <section className="subject-group" key={subject.id}>
          <button className="subject-toggle" aria-expanded={expanded} aria-controls={`${treeId}-${subject.id}`} onClick={() => setCollapsed(current => current.includes(subject.id) ? current.filter(id => id !== subject.id) : [...current, subject.id])}>
            <span className="subject-name">{subject.title}</span><span className="subject-toggle-sign" aria-hidden="true">{expanded ? '−' : '+'}</span>
          </button>
          <ul id={`${treeId}-${subject.id}`} className="chat-list" hidden={!expanded}>{items.map(chat => <li key={chat.id}><a href={chatHref(chat.id)} className={chat.id === activeId ? 'chat-link is-active' : 'chat-link'} aria-current={chat.id === activeId ? 'page' : undefined} title={chat.title} onClick={onNavigate}><span>{chat.title}</span></a></li>)}</ul>
        </section>
      })}
      {query && groups.every(group => group.chats.length === 0) && <p className="search-empty">No chats match “{search}”. Try a subject name.</p>}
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
      setError(caught instanceof Error ? caught.message : 'Unable to sign out. Please try again.')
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

function MaterialPicker({ subject, activity, onChoose, onClose }: {
  subject: Subject; activity: Activity | 'materials'; onChoose: (material: string) => void; onClose: () => void
}) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = dialogRef.current
    dialog?.showModal()
    return () => { if (dialog?.open) dialog.close() }
  }, [])
  const browse = activity === 'materials'
  return <dialog ref={dialogRef} className="material-dialog" aria-labelledby="material-question" onKeyDown={keepFocusInDialog} onClose={() => { if (!dialogRef.current?.open) onClose() }} onClick={event => { if (event.target === event.currentTarget) onClose() }}>
    <div className="material-panel">
      <div className="dialog-top"><p><strong>{browse ? 'Teacher materials' : activity.title}</strong><span>/ {subject.title}</span></p><button className="text-button" onClick={onClose}>Cancel</button></div>
      <h2 id="material-question">{browse ? `${subject.title} materials` : activity.question}</h2>
      <div className="material-options">
        {[...subject.materials, `All ${subject.title} materials`].map((material, index) => <button className="material-option" key={material} onClick={() => onChoose(material)}>
          <Icon name="fileChoice" /><span><strong>{material}</strong><small>{index === subject.materials.length ? 'Use everything shared for this subject' : 'Teacher material'}</small></span><Icon name="chevronChoice" />
        </button>)}
      </div>
    </div>
  </dialog>
}

function AssistantMessage({ message }: { message: Message }) {
  return <article className="assistant-message" aria-label="Folio sample answer">
    <div className="assistant-heading"><span className="assistant-mark"><BrandMark /></span><strong>Folio</strong><span>Your study companion</span></div>
    <div className="assistant-content"><p>{message.text}</p>
      {message.example === 'photosynthesis' && <>
        <div className="equation"><strong>The big picture</strong><p>Sunlight + water + carbon dioxide <span aria-label="becomes">→</span> glucose + oxygen</p></div>
        <div className="explanation-steps">{[
          ['Capture sunlight', 'Chlorophyll in the leaves absorbs light energy.'],
          ['Make plant food', 'That energy helps turn water and CO₂ into glucose.'],
          ['Release oxygen', 'Oxygen is released into the air as a by-product.'],
        ].map(([title, description], index) => <div key={title}><h2><span>{index + 1}</span>{title}</h2><p>{description}</p></div>)}</div>
        <div className="takeaway"><strong>One thing to remember</strong><p>Plants turn light energy into chemical energy stored in glucose.</p></div>
        <div className="answer-source"><span><Icon name="fileSource" />Biology notes · p. 12</span><small>From your teacher’s materials</small></div>
      </>}
    </div>
  </article>
}

function App({ user, onSignOut }: { user: User; onSignOut: () => Promise<void> }) {
  const [theme, setTheme] = useState<Theme>(initialTheme)
  const settingsRef = useRef<HTMLDialogElement>(null)
  const [chats, setChats] = useState(initialChats)
  const [route, setRoute] = useState(() => window.location.hash.slice(1) || '/')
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

  function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const text = draft.trim()
    if (!subject || !text) return
    const message: Message = { id: crypto.randomUUID(), role: 'user', text, time: Date.now() }
    if (activeChat) setChats(current => current.map(chat => chat.id === activeChat.id ? { ...chat, draft: '', messages: [...chat.messages, message] } : chat))
    else {
      const id = crypto.randomUUID()
      setChats(current => [...current, { id, subjectId: subject.id, title: text.length > 45 ? `${text.slice(0, 44)}…` : text, draft: '', messages: [message] }])
      setSubjectDrafts(current => ({ ...current, [subject.id]: '' }))
      window.location.hash = `/chat/${id}`
    }
    setNotice('Message added. AI answers and study generation are not connected in this preview.')
  }

  function chooseMaterial(material: string) {
    if (activity && activity !== 'materials') setDraft(`${activity.request} based on ${material}.`)
    else setDraft(`Help me understand ${material}.`)
    setActivity(null)
    requestAnimationFrame(() => composerRef.current?.focus())
  }

  const closeSidebar = () => mobileSidebarRef.current?.close()
  const toggleSaved = (id: string) => setChats(current => current.map(chat => chat.id === id ? { ...chat, saved: !chat.saved } : chat))
  const sidebarProps = { chats, activeId: activeChat?.id, search, onSearch: setSearch, onNavigate: closeSidebar, onSettings: () => settingsRef.current?.showModal(), user }

  return <div className={`app-layout${sidebarHidden ? ' sidebar-hidden' : ''}`}>
    <a className="skip-link" href="#main-content" onClick={event => { event.preventDefault(); document.getElementById('main-content')?.focus() }}>Skip to main content</a>
    <aside className="sidebar"><Sidebar {...sidebarProps} searchRef={desktopSearchRef} onCollapse={() => setSidebarHidden(true)} /></aside>
    <dialog className="mobile-sidebar-dialog" ref={mobileSidebarRef} aria-label="Subjects and conversations" onKeyDown={keepFocusInDialog} onClick={event => { if (event.target === event.currentTarget) closeSidebar() }}><div className="sidebar mobile-sidebar"><Sidebar {...sidebarProps} searchRef={mobileSearchRef} onCollapse={closeSidebar} /></div></dialog>
    <main id="main-content" className="workspace" tabIndex={-1}>
      <header className="workspace-header">
        <button className="icon-button show-sidebar" aria-label="Show sidebar" onClick={() => { if (window.matchMedia('(max-width: 760px)').matches) mobileSidebarRef.current?.showModal(); else setSidebarHidden(false) }}><Icon name="panel" /></button>
        <nav aria-label="Breadcrumb" className="breadcrumbs"><Icon name="book" /><a href="#/">My workspace</a><Icon name="chevronRight" />{subject ? <><a href={`#/subject/${subject.id}`}>{subject.title}</a><Icon name="chevronRight" /><span>{hasConversation ? activeChat?.id === 'photosynthesis' ? 'Photosynthesis' : 'Conversation' : 'New chat'}</span></> : <span>New chat</span>}</nav>
        <div className="header-actions">
        {activeChat && <button className={`icon-button bookmark-button${activeChat.saved ? ' is-saved' : ''}`} aria-label={activeChat.saved ? 'Unpin chat' : 'Pin chat'} title={activeChat.saved ? 'Unpin chat' : 'Pin chat'} aria-pressed={!!activeChat.saved} onClick={() => toggleSaved(activeChat.id)}><Icon name="bookmark" /></button>}
        <button type="button" className="icon-button theme-toggle" aria-label="Dark theme" aria-pressed={theme === 'dark'} title={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'} onClick={() => setTheme(current => current === 'light' ? 'dark' : 'light')}>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            {theme === 'dark' ? <><circle cx="12" cy="12" r="4" /><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5" /></> : <path d="M20.9 13A9 9 0 0 1 11 3.1 9 9 0 1 0 20.9 13Z" />}
          </svg>
        </button>
        </div>
      </header>
      {!subject ? <section className="subject-selection" aria-labelledby="choose-subject-title"><h1 id="choose-subject-title">Choose a subject to start a chat</h1><p>Answers use the materials your teacher has shared for that subject.</p><div className="subject-grid">{subjects.map(item => <a className="subject-card" href={`#/subject/${item.id}`} key={item.id} aria-label={`Start a ${item.title} chat`}><span className="card-icon-row"><span className="card-icon"><Icon name="bookCard" /></span><Icon name="arrowCard" /></span><h2>{item.title}</h2><p>{item.description}</p></a>)}</div></section> : <>
        <div className={`chat-body${hasConversation ? ' has-conversation' : ''}`} ref={messageListRef}>
          {hasConversation ? <section className="conversation-content" aria-labelledby="conversation-title">
            <div className="conversation-title"><p><Icon name={subject.icon} /><span>{subject.title}</span>{activeChat?.id === 'photosynthesis' && <span className="topic-name">/ Plant biology</span>}</p><h1 id="conversation-title">{activeChat?.id === 'photosynthesis' ? 'Making sense of photosynthesis' : activeChat?.title}</h1></div>
            <div className="date-separator"><span>{dateFormat.format(messages[0].time)}</span></div>
            <div className="message-log" role="log" aria-label="Chat messages">{messages.map(message => message.role === 'assistant' ? <AssistantMessage key={message.id} message={message} /> : <article className="user-message" key={message.id} aria-label="Your message"><div className="message-meta"><span className="visually-hidden">You</span><time dateTime={new Date(message.time).toISOString()}>{timeFormat.format(message.time)}</time></div><p>{message.text}</p></article>)}</div>
          </section> : <section className="chat-welcome" aria-labelledby="welcome-title"><h1 id="welcome-title">{subject.title}</h1><p>Ask a question, or choose a study activity.</p><div className="activity-grid">{activities.map(item => <button className="activity-card" onClick={() => setActivity(item)} key={item.id}><span className="card-icon-row"><Icon name={item.icon} /><Icon name="arrowRight" /></span><strong>{item.title}</strong><span>{item.description}</span></button>)}</div></section>}
        </div>
        <footer className="composer-area">
          {notice && <p className="preview-notice" role="status">{notice}</p>}
          <form className="composer" onSubmit={sendMessage}><label className="visually-hidden" htmlFor="message">Ask about {subject.title}</label><textarea ref={composerRef} id="message" name="message" rows={1} autoComplete="off" placeholder={hasConversation ? 'Ask a follow-up question…' : `Ask about ${subject.title}…`} value={draft} onChange={event => setDraft(event.target.value)} onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); event.currentTarget.form?.requestSubmit() } }} /><div className="composer-controls"><span className="subject-chip">{subject.title}</span><button className="send-button" type="submit" aria-label="Send message" disabled={!draft.trim()}><Icon name="arrowUp" /></button></div></form>
          <p className="composer-caption">{hasConversation ? 'Preview workspace. AI answers are not connected yet.' : `Answers use ${subject.title} materials shared by your teacher.`}</p>
        </footer>
      </>}
      {subject && activity && <MaterialPicker key={`${subject.id}-${typeof activity === 'string' ? activity : activity.id}`} subject={subject} activity={activity} onChoose={chooseMaterial} onClose={() => setActivity(null)} />}
    </main>
    <UserSettings dialogRef={settingsRef} user={user} onSignOut={onSignOut} />
  </div>
}

export default App
