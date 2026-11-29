import { useId, useState } from 'react'
import type { RefObject } from 'react'
import { BrandMark, Icon } from '../Icons'
import type { Chat, Subject } from '../study-data'
import type { User } from '../api/types'

const chatHref = (id: string) => `#/chat/${encodeURIComponent(id)}`

export default function Sidebar({ chats, activeId, activeSubjectId, search, onSearch, searchRef, onNavigate, onCollapse, onSettings, user, subjects, onCreate, analytics, catalogLoading, onDelete, deletingChatId, pending, mobile = false }: {
  chats: Chat[]; activeId?: string; activeSubjectId?: string; search: string; onSearch: (value: string) => void
  searchRef: RefObject<HTMLInputElement | null>; onNavigate: () => void; onCollapse: () => void; onSettings: () => void
  user: User; mobile?: boolean
  onDelete: (chat: Chat) => void; deletingChatId: string | null; pending: boolean
  subjects: Subject[]; onCreate: () => void; analytics: boolean; catalogLoading: boolean
}) {
  const treeId = useId()
  const initials = user.display_name.trim().split(/\s+/).slice(0, 2).map(part => Array.from(part)[0]).join('').toLocaleUpperCase()
  const [collapsed, setCollapsed] = useState<string[]>([])
  const query = search.trim().toLowerCase()
  const groups = subjects.map(subject => ({ subject, chats: chats.filter(chat => chat.subjectId === subject.id).filter(chat => `${subject.title} ${chat.title}`.toLowerCase().includes(query)) }))
  const pinned = groups.flatMap(group => group.chats.filter(chat => chat.saved))
  const hasPins = chats.some(chat => chat.saved)
  const pinsExpanded = !collapsed.includes('pinned')
  const deleteButton = (chat: Chat) => <button type="button" className="icon-button delete-chat" disabled={pending} aria-label={`${deletingChatId === chat.id ? 'Deleting' : 'Delete chat'} ${chat.title}`} title="Delete chat" onClick={() => void onDelete(chat)}>
    {deletingChatId === chat.id ? <span aria-hidden="true">…</span> : <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M3 6h18M9 6V4h6v2M5 6l1 14h12l1-14M10 10v6M14 10v6" /></svg>}
  </button>
  return <>
    <div className="sidebar-brand">
      <a href="#/" className="wordmark" aria-label="Lecly home" onClick={onNavigate}><BrandMark /><span translate="no">Lecly</span></a>
      <button type="button" className={`icon-button collapse-button${mobile ? ' dialog-close' : ''}`} aria-label={mobile ? 'Close navigation' : 'Hide sidebar'} onClick={onCollapse}>{mobile ? <span aria-hidden="true">×</span> : <Icon name="panel" />}</button>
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
            <a href={chatHref(chat.id)} className={`chat-link${chat.id === activeId ? ' is-active' : ''}`} aria-current={chat.id === activeId ? 'page' : undefined} title={chat.title} onClick={onNavigate}><span>{chat.title}</span></a>{deleteButton(chat)}
          </li>)}</ul> : <p className="pinned-empty">{hasPins && query ? 'No pinned chats match your search.' : 'Use the bookmark in a chat to pin it here.'}</p>}
        </div>
      </section>
      <div className="nav-subject-heading"><p className="nav-label">Your subjects</p>{user.role === 'teacher' && <button className="icon-button" aria-label="Create subject" disabled={catalogLoading} onClick={onCreate}><Icon name="plus" /></button>}</div>
      {groups.filter(group => !query || group.chats.length > 0 || group.subject.title.toLowerCase().includes(query)).map(({ subject, chats: items }) => {
        const expanded = !collapsed.includes(subject.id)
        return <section className="subject-group" key={subject.id}>
          <div className="subject-row">
            <a className={`subject-link${subject.id === activeSubjectId ? (activeId ? ' is-current' : ' is-active') : ''}`} href={`#/subject/${subject.id}`} aria-current={subject.id === activeSubjectId && !activeId ? 'page' : undefined} onClick={() => {
              // A second click on the open subject folds its chats; otherwise opening it unfolds them.
              const reopening = subject.id === activeSubjectId && !activeId
              setCollapsed(current => reopening && !current.includes(subject.id) ? [...current, subject.id] : current.filter(id => id !== subject.id))
              onNavigate()
            }}><span className="subject-name">{subject.title}</span></a>
            <button className="subject-toggle-button" aria-expanded={expanded} aria-controls={`${treeId}-${subject.id}`} aria-label={`${expanded ? 'Hide' : 'Show'} ${subject.title} chats`} onClick={() => setCollapsed(current => current.includes(subject.id) ? current.filter(id => id !== subject.id) : [...current, subject.id])}>
              <span className="subject-toggle-sign" aria-hidden="true">{expanded ? '−' : '+'}</span>
            </button>
          </div>
          <ul id={`${treeId}-${subject.id}`} className="chat-list" hidden={!expanded}>{items.map(chat => <li key={chat.id}><a href={chatHref(chat.id)} className={chat.id === activeId ? 'chat-link is-active' : 'chat-link'} aria-current={chat.id === activeId ? 'page' : undefined} title={chat.title} onClick={onNavigate}><span>{chat.title}</span></a>{deleteButton(chat)}</li>)}</ul>
        </section>
      })}
      {query && groups.every(group => group.chats.length === 0 && !group.subject.title.toLowerCase().includes(query)) && <p className="search-empty">No chats match “{search}”. Try a subject name.</p>}
    </nav>
    <button type="button" className="account" onClick={onSettings} aria-haspopup="dialog"><span className="avatar">{initials}</span><span className="account-info"><strong>{user.display_name}</strong><span>Settings</span></span></button>
  </>
}
