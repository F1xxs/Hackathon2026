import { useId, useState } from 'react'
import type { RefObject } from 'react'
import { BrandMark, Icon } from '../Icons'
import type { Chat, Subject } from '../study-data'
import type { User } from '../api/types'

const chatHref = (id: string) => `#/chat/${encodeURIComponent(id)}`

export default function Sidebar({ subjects, user, chats, activeId, search, onSearch, searchRef, onNavigate, onCollapse, onSettings }: {
  subjects: Subject[]; user: User; chats: Chat[]; activeId?: string; search: string; onSearch: (value: string) => void
  searchRef: RefObject<HTMLInputElement | null>; onNavigate: () => void; onCollapse: () => void; onSettings: () => void
}) {
  const treeId = useId()
  const [collapsed, setCollapsed] = useState<string[]>([])
  const query = search.trim().toLowerCase()
  const groups = subjects.map(subject => ({ subject, chats: chats.filter(chat => chat.subjectId === subject.id && `${subject.title} ${chat.title}`.toLowerCase().includes(query)) }))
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
            <span className="subject-name">{subject.title}</span><span className="subject-toggle-sign" aria-hidden="true">{expanded ? '−' : '+'}</span>
          </button>
          <ul id={`${treeId}-${subject.id}`} className="chat-list" hidden={!expanded}>{items.map(chat => <li key={chat.id}><a href={chatHref(chat.id)} className={chat.id === activeId ? 'chat-link is-active' : 'chat-link'} aria-current={chat.id === activeId ? 'page' : undefined} title={chat.title} onClick={onNavigate}><span>{chat.title}</span></a></li>)}</ul>
        </section>
      })}
      {query && groups.every(group => group.chats.length === 0) && <p className="search-empty">No chats match “{search}”. Try a subject name.</p>}
    </nav>
    <button type="button" className="account" onClick={onSettings} aria-haspopup="dialog"><span className="avatar">{user.display_name.slice(0, 2).toUpperCase()}</span><span className="account-info"><strong>{user.display_name}</strong><span>Settings</span></span></button>
  </>
}
