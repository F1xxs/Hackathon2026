import { useCallback, useEffect, useId, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import type { Project } from '../api/types'
import './ProjectSelector.css'

function FolderIcon() {
  return <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z" /></svg>
}

export default function ProjectSelector({ projects, selected, pending, onChange }: {
  projects: Project[]; selected: string; pending: boolean; onChange: (id: string) => void
}) {
  const menuId = useId()
  const hintId = useId()
  const triggerRef = useRef<HTMLButtonElement>(null)
  const menuRef = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)
  const current = projects.find(project => project.id === selected)
  const disconnected = !!selected && !current?.connected
  const options = [
    { id: '', name: 'No project attached', connected: false },
    ...(selected && !current ? [{ id: selected, name: 'Disconnected project', connected: false }] : []),
    ...[...projects].sort((a, b) => Number(b.connected) - Number(a.connected)),
  ]

  const positionMenu = useCallback(() => {
    const trigger = triggerRef.current
    const menu = menuRef.current
    if (!trigger || !menu) return
    const rect = trigger.getBoundingClientRect()
    const width = Math.min(380, window.innerWidth - 32)
    const above = rect.top >= window.innerHeight - rect.bottom
    const available = (above ? rect.top : window.innerHeight - rect.bottom) - 16
    Object.assign(menu.style, {
      width: `${width}px`, left: `${Math.max(16, Math.min(rect.left, window.innerWidth - width - 16))}px`,
      top: above ? 'auto' : `${rect.bottom + 8}px`, bottom: above ? `${window.innerHeight - rect.top + 8}px` : 'auto',
      maxHeight: `${Math.min(400, Math.max(100, available))}px`,
    })
  }, [])

  useEffect(() => {
    if (!open) return
    window.addEventListener('resize', positionMenu)
    return () => window.removeEventListener('resize', positionMenu)
  }, [open, positionMenu])

  useEffect(() => { if (pending) menuRef.current?.hidePopover() }, [pending])

  function focusMenu(last = false) {
    const items = menuRef.current?.querySelectorAll<HTMLButtonElement>('[role="menuitemradio"]')
    if (items?.length) (last ? items[items.length - 1] : Array.from(items).find(item => item.getAttribute('aria-checked') === 'true') ?? items[0]).focus()
  }

  function openMenu(last = false) {
    if (pending) return
    positionMenu()
    menuRef.current?.showPopover()
    focusMenu(last)
  }

  function choose(id: string) {
    menuRef.current?.hidePopover()
    triggerRef.current?.focus({ preventScroll: true })
    if (id !== selected) onChange(id)
  }

  function menuKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const items = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="menuitemradio"]'))
    const currentIndex = items.indexOf(document.activeElement as HTMLButtonElement)
    let next: number | undefined
    if (event.key === 'ArrowDown') next = (currentIndex + 1) % items.length
    if (event.key === 'ArrowUp') next = (currentIndex - 1 + items.length) % items.length
    if (event.key === 'Home') next = 0
    if (event.key === 'End') next = items.length - 1
    if (event.key.length === 1 && event.key.trim() && !event.ctrlKey && !event.metaKey && !event.altKey) {
      const ordered = [...items.slice(currentIndex + 1), ...items.slice(0, currentIndex + 1)]
      const match = ordered.find(item => item.dataset.name?.toLocaleLowerCase().startsWith(event.key.toLocaleLowerCase()))
      if (match) next = items.indexOf(match)
    }
    if (next !== undefined) { event.preventDefault(); items[next]?.focus() }
    if (event.key === 'Escape' || event.key === 'Tab') {
      if (event.key === 'Escape') event.preventDefault()
      menuRef.current?.hidePopover()
      triggerRef.current?.focus({ preventScroll: true })
    }
  }

  return <div className="project-selector">
    <button ref={triggerRef} type="button" className={`project-attachment${selected ? ' has-project' : ''}`} disabled={pending} popoverTarget={menuId}
      aria-label={`Local project: ${current?.name ?? (selected ? 'Disconnected project' : 'No project attached')}${selected ? disconnected ? ', offline' : ', connected' : ''}`}
      aria-haspopup="menu" aria-controls={menuId} aria-expanded={open} aria-describedby={hintId}
      onClick={event => { event.preventDefault(); if (menuRef.current?.matches(':popover-open')) menuRef.current.hidePopover(); else openMenu() }}
      onKeyDown={event => { if (event.key === 'ArrowDown' || event.key === 'ArrowUp') { event.preventDefault(); openMenu(event.key === 'ArrowUp') } }}>
      <FolderIcon /><span className="project-attachment-name">{current?.name ?? (selected ? 'Disconnected project' : 'Attach project')}</span>
      {selected && <span className={`project-connection ${disconnected ? 'is-offline' : 'is-online'}`}><span aria-hidden="true" />{disconnected ? 'Offline' : 'Connected'}</span>}
      <svg className="project-chevron" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="m7 10 5 5 5-5" /></svg>
    </button>
    <span id={hintId} className="visually-hidden">{disconnected ? 'File access unavailable. You can keep chatting.' : selected ? 'Read-only file access' : 'Optional · Read files from your project'}</span>
    <div ref={menuRef} id={menuId} popover="auto" className="project-picker" role="menu" aria-label="Local projects" onKeyDown={menuKeyDown}
      onToggle={event => setOpen(event.currentTarget.matches(':popover-open'))}>
      <div className="project-picker-heading"><strong>Local projects</strong><span>Read-only</span></div>
      <div className="project-picker-options" role="group" aria-label="Choose a project">
        {options.map(project => {
          const checked = project.id === selected
          const duplicateName = project.id && projects.filter(item => item.name === project.name).length > 1
          return <button key={project.id || 'none'} type="button" role="menuitemradio" aria-checked={checked} tabIndex={-1} data-name={project.name}
            className={`project-option${checked ? ' is-selected' : ''}`} onClick={() => choose(project.id)} title={project.name}>
            <span className="project-option-icon"><FolderIcon /></span>
            <span className="project-option-copy"><strong>{project.name}</strong>{!project.id ? <small>Use subject materials only</small> : duplicateName ? <small>Project {project.id.slice(0, 8)}</small> : null}</span>
            {project.id && <span className={`project-connection ${project.connected ? 'is-online' : 'is-offline'}`}><span aria-hidden="true" />{project.connected ? 'Connected' : 'Offline'}</span>}
            <span className="project-option-check" aria-hidden="true">{checked && <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="m5 12 4 4 10-10" /></svg>}</span>
          </button>
        })}
      </div>
      <p className="project-picker-hint">{projects.length ? 'Changing projects starts a new chat. Offline chats can be reconnected.' : 'No projects connected yet. Connect one from your terminal to use its files here.'}</p>
    </div>
  </div>
}
