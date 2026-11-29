import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { keepFocusInDialog } from '../lib/dialog'
import { Icon } from '../Icons'
import DeleteConfirmation from '../components/DeleteConfirmation'
import type { Subject } from '../study-data'
import { deleteSubject, getJoinCode, listMaterials, previewLink, removeMaterial, saveSubject, uploadMaterials } from './api'
import type { LinkPreview, SourceFile } from './api'
import './subjects.css'
import MaterialReviewDetails from './MaterialReviews'
import { useMaterialReviews } from './materialReviewState'
import { websiteSourceFile } from './websiteSource'
import { Illustration } from '../chat/SourceIllustration'

type LinkDraft = { id: string; title: string; url: string; preview?: LinkPreview | { status: 'checking' } }
const newLink = (): LinkDraft => ({ id: crypto.randomUUID(), title: '', url: '' })
function validSourceUrl(value: string): boolean {
  try { const url = new URL(value.trim()); return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password } catch { return false }
}
function sourceFile(title: string, content: string): File {
  return new File([content], `${title.replace(/[^\p{L}\p{N} _-]/gu, '').slice(0, 100) || 'Study source'}.txt`, { type: 'text/plain' })
}

export default function SubjectEditor({ subject, csrfToken, onSaved, onDeleted, onClose }: {
  subject: Subject | null
  csrfToken: string
  onSaved: (subject: Subject) => void
  onDeleted: (id: string) => void
  onClose: () => void
}) {
  const [saved, setSaved] = useState(subject)
  const [name, setName] = useState(subject?.title ?? '')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [mode, setMode] = useState<'files' | 'text' | 'links'>('files')
  const [files, setFiles] = useState<File[]>([])
  const [textTitle, setTextTitle] = useState('')
  const [text, setText] = useState('')
  const [links, setLinks] = useState<LinkDraft[]>(() => [newLink()])
  const [materials, setMaterials] = useState<SourceFile[]>([])
  const [loading, setLoading] = useState(!!subject)
  const [materialsError, setMaterialsError] = useState('')
  const [removingId, setRemovingId] = useState<string | null>(null)
  const [sourceToDelete, setSourceToDelete] = useState<SourceFile | null>(null)
  const [confirmSubjectDeletion, setConfirmSubjectDeletion] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const dialogRef = useRef<HTMLDialogElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const nameRef = useRef<HTMLInputElement>(null)
  const linkChecks = useRef(new Map<string, AbortController>())
  const savedId = saved?.id
  const reviewActions = useMaterialReviews(savedId, materials, csrfToken, () => setAttempt(value => value + 1), attempt)
  const pendingLinks = links.filter(link => link.title.trim() || link.url.trim())
  const checkingLinks = links.some(link => link.preview?.status === 'checking')
  const dirty = name.trim() !== saved?.title || files.length > 0 || !!text.trim() || !!textTitle.trim() || pendingLinks.length > 0

  useEffect(() => {
    const controllers = linkChecks.current
    return () => { controllers.forEach(controller => controller.abort()) }
  }, [])

  // The create response includes the join code; for an existing subject, fetch it.
  const hasJoinCode = !!saved?.joinCode
  useEffect(() => {
    if (!savedId || hasJoinCode) return
    const controller = new AbortController()
    getJoinCode(savedId, controller.signal)
      .then(code => { if (code) setSaved(current => current?.id === savedId ? { ...current, joinCode: code } : current) })
      .catch(() => { /* The editor still works without the code; it is only informational. */ })
    return () => controller.abort()
  }, [savedId, hasJoinCode])

  useEffect(() => {
    const dialog = dialogRef.current
    dialog?.showModal()
    return () => { if (dialog?.open) dialog.close() }
  }, [])

  useEffect(() => {
    if (!savedId) return
    const controller = new AbortController()
    listMaterials(savedId, controller.signal).then(items => {
      if (!controller.signal.aborted) setMaterials(items)
    }).catch(caught => {
      if (!controller.signal.aborted) setMaterialsError(caught instanceof Error ? caught.message : 'Unable to load sources.')
    }).finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [savedId, attempt])

  const processing = materials.some(item => item.status === 'queued' || item.status === 'processing')
  useEffect(() => {
    if (!processing) return
    const timer = setInterval(() => { setMaterialsError(''); setAttempt(value => value + 1) }, 5000)
    return () => clearInterval(timer)
  }, [processing])

  function changeLink(id: string, field: 'title' | 'url', value: string) {
    if (field === 'url') { linkChecks.current.get(id)?.abort(); linkChecks.current.delete(id) }
    setLinks(current => current.map(link => link.id === id ? { ...link, [field]: value, ...(field === 'url' ? { preview: undefined } : {}) } : link))
  }

  function removeLink(id: string) {
    linkChecks.current.get(id)?.abort()
    linkChecks.current.delete(id)
    setLinks(current => { const remaining = current.filter(link => link.id !== id); return remaining.length ? remaining : [newLink()] })
  }

  async function extractLink(link: LinkDraft) {
    if (!validSourceUrl(link.url)) {
      setLinks(current => current.map(item => item.id === link.id ? { ...item, preview: { status: 'failed', message: 'Enter a valid http:// or https:// address without login credentials.' } } : item))
      return
    }
    linkChecks.current.get(link.id)?.abort()
    const controller = new AbortController()
    linkChecks.current.set(link.id, controller)
    setLinks(current => current.map(item => item.id === link.id ? { ...item, preview: { status: 'checking' } } : item))
    try {
      const result = await previewLink(link.url.trim(), csrfToken, controller.signal)
      if (!controller.signal.aborted) setLinks(current => current.map(item => item.id === link.id ? { ...item, title: item.title || (result.status === 'success' ? result.title : ''), preview: result } : item))
    } catch { /* Editing/removing a URL cancels its stale preview. */ }
    finally { if (linkChecks.current.get(link.id) === controller) linkChecks.current.delete(link.id) }
  }

  function closeEditor() {
    if (pending || removingId) return
    // Restore the native dialog's focus before React removes its DOM node.
    dialogRef.current?.close()
    onClose()
  }

  async function removeSource(item: SourceFile) {
    if (!saved || pending || removingId || loading || (item.status !== 'failed' && item.status !== 'ready')) return false
    setRemovingId(item.id)
    try {
      await removeMaterial(saved.id, item.id, csrfToken)
      setMaterials(current => current.filter(source => source.id !== item.id))
      // Cancel any stale list request and reload the authoritative source list.
      setAttempt(current => current + 1)
      return true
    } finally { setRemovingId(null) }
  }

  async function removeSubject() {
    if (!saved || pending || removingId) return false
    setPending(true)
    try {
      await deleteSubject(saved.id, csrfToken)
      dialogRef.current?.close()
      onDeleted(saved.id)
      return true
    } finally { setPending(false) }
  }

  async function save(event: FormEvent) {
    event.preventDefault()
    if (pending || checkingLinks || removingId) return
    setError('')
    setNotice('')
    if (!name.trim()) { setError('Enter a subject name.'); nameRef.current?.focus(); return }
    if (name.trim().length > 30) { setError('Use no more than 30 characters for the subject name.'); nameRef.current?.focus(); return }
    if ((text.trim() || textTitle.trim()) && (!text.trim() || !textTitle.trim())) {
      setMode('text'); setError('Add both a title and some text for your notes.'); return
    }
    for (const link of pendingLinks) {
      if (!validSourceUrl(link.url)) { setMode('links'); setError('Give each website source a valid http:// or https:// address.'); return }
    }
    setPending(true)
    let subjectSaved = false
    try {
      const value = !saved || name.trim() !== saved.title ? await saveSubject(saved?.id, name.trim(), csrfToken) : saved
      const updated = { ...value, joinCode: saved?.joinCode ?? value.joinCode }
      setSaved(updated)
      setName(value.title)
      subjectSaved = true
      onSaved(updated)
      const failures: string[] = []
      const noteFile = text.trim() ? sourceFile(textTitle.trim(), text.trim()) : null
      const websiteFiles = pendingLinks.flatMap(link => link.preview?.status === 'success'
        ? [{ link, file: websiteSourceFile(link.title.trim() || new URL(link.url).hostname, link.url.trim(), link.preview.content, link.preview.images) }]
        : [])
      const attachments = [...files, ...(noteFile ? [noteFile] : []), ...websiteFiles.map(item => item.file)]
      // All source types go in one upload batch, independent of the visible tab.
      if (attachments.length > 0) {
        try {
          const results = await uploadMaterials(value.id, attachments, csrfToken)
          const succeeded = (index: number) => !!results[index]?.document && !results[index]?.error
          setFiles(files.filter((_, index) => !succeeded(index)))
          if (inputRef.current) inputRef.current.value = ''
          if (noteFile && succeeded(files.length)) { setText(''); setTextTitle('') }
          const imported = new Set(websiteFiles.filter((_, index) => succeeded(files.length + (noteFile ? 1 : 0) + index)).map(item => item.link.id))
          setLinks(current => { const remaining = current.filter(link => !imported.has(link.id)); return remaining.length ? remaining : [newLink()] })
          attachments.forEach((file, index) => { if (!succeeded(index)) failures.push(`${file.name}: ${results[index]?.error || 'Unable to save this source.'}`) })
        } catch (caught) { failures.push(caught instanceof Error ? caught.message : 'Unable to upload sources.') }
      }
      const notExtracted = pendingLinks.filter(link => link.preview?.status !== 'success')
      if (notExtracted.length > 0) failures.push(`${notExtracted.length} website source(s) were not imported. Extract their content first. Files and pasted notes are saved independently.`)
      setLoading(true)
      setMaterialsError('')
      setAttempt(current => current + 1)
      if (failures.length > 0) setError(`The subject was saved, but some sources were not added. ${failures.join(' ')} Your unsaved sources are still here to retry or remove.`)
      else {
        setMode('files')
        setNotice(saved ? 'Changes saved. New sources will be available after processing.' : 'Subject created. Share the join code below with your students.')
      }
    } catch (caught) {
      setError(`${subjectSaved ? 'The subject was saved. ' : ''}${caught instanceof Error ? caught.message : 'Unable to save the subject. Please try again.'}`)
    } finally { setPending(false) }
  }

  return <dialog ref={dialogRef} className="subject-editor" aria-labelledby="subject-editor-title" onKeyDown={keepFocusInDialog} onCancel={event => { if (pending || removingId) event.preventDefault() }} onClose={() => { if (!dialogRef.current?.open) onClose() }}>
    <form className="subject-editor-form" onSubmit={save} onChange={() => { setNotice(''); setError('') }}>
      <header className="subject-editor-header">
        <div><h2 id="subject-editor-title">{subject ? 'Edit subject' : 'Create a subject'}</h2><p className="editor-description">Add source content to the subject’s knowledge base.</p></div>
        <button className="icon-button dialog-close" type="button" aria-label="Close subject editor" disabled={pending || !!removingId} onClick={closeEditor}><span aria-hidden="true">×</span></button>
      </header>
      <div className="subject-editor-content">
        {error && <p className="editor-error editor-feedback" role="alert">{error}</p>}
        {notice && <p className="editor-notice" role="status">{notice}</p>}
        {saved?.joinCode && <p className="join-code-banner">Share this join code with students: <strong>{saved.joinCode}</strong></p>}
        <fieldset className="editor-fields" disabled={pending}>
          <label htmlFor="subject-name">Subject name</label>
          <input ref={nameRef} id="subject-name" name="subject-name" value={name} maxLength={30} autoComplete="off" onChange={event => setName(event.target.value)} required placeholder="e.g. Biology" />
          <section className="subject-sources" aria-labelledby="source-files-title">
            <h3 id="source-files-title">Knowledge sources</h3>
            <p className="editor-description">Combine files, pasted text and website content in one submission.</p>
            <div className="source-mode" role="group" aria-label="Source type">
              <button type="button" aria-pressed={mode === 'files'} onClick={() => setMode('files')}>Files{files.length > 0 ? ` (${files.length})` : ''}</button>
              <button type="button" aria-pressed={mode === 'text'} onClick={() => setMode('text')}>Paste text{text.trim() ? ' (1)' : ''}</button>
              <button type="button" aria-pressed={mode === 'links'} onClick={() => setMode('links')}>Website sources{pendingLinks.length > 0 ? ` (${pendingLinks.length})` : ''}</button>
            </div>
            <div className="source-entry" hidden={mode !== 'files'}>
              <label htmlFor="source-files">Choose files</label>
              <input ref={inputRef} id="source-files" name="files" type="file" multiple accept=".pdf,.docx,.txt,.md,.csv,.json,.html,.htm,.png,.jpg,.jpeg,.webp" onChange={event => { const selected = Array.from(event.currentTarget.files ?? []); setFiles(current => [...current, ...selected]); event.currentTarget.value = '' }} aria-describedby="source-file-types" />
              <p id="source-file-types" className="editor-description">PDF, DOCX, TXT, Markdown, CSV, JSON, HTML, PNG, JPEG or WebP files.</p>
              {files.length > 0 && <ul className="pending-sources" aria-label="Files to add">{files.map((file, index) => <li key={`${file.name}-${index}`}><span>{file.name}</span><button className="text-button" type="button" aria-label={`Remove ${file.name}`} onClick={() => setFiles(current => current.filter((_, i) => i !== index))}>Remove</button></li>)}</ul>}
            </div>
            <div className="source-entry" hidden={mode !== 'text'}>
              <label htmlFor="notes-title">Notes title</label>
              <input id="notes-title" value={textTitle} maxLength={100} onChange={event => setTextTitle(event.target.value)} placeholder="e.g. Introduction to cells" />
              <label htmlFor="source-text">Paste your notes</label>
              <textarea id="source-text" value={text} rows={6} maxLength={200000} onChange={event => setText(event.target.value)} placeholder="Paste lecture notes, explanations or exercises…" />
              <p className="editor-description">Your text is saved as a TXT study source when you submit.</p>
            </div>
            <div className="source-entry" hidden={mode !== 'links'}>
              <p className="editor-description">Extract the main text and illustrations from web pages. Images keep their captions, section headings and nearby text for future study. Preview the result, then submit to import it.</p>
              {links.map((link, index) => <div className="link-entry" key={link.id}>
                <div className="link-entry-heading"><h4>Website {index + 1}</h4><button className="text-button" type="button" aria-label={`Remove website ${index + 1}`} onClick={() => removeLink(link.id)}>Remove</button></div>
                <label htmlFor={`link-title-${link.id}`}>Source name <span className="field-optional">(optional)</span></label><input id={`link-title-${link.id}`} maxLength={500} value={link.title} onChange={event => changeLink(link.id, 'title', event.target.value)} placeholder="e.g. Cell biology" />
                <label htmlFor={`link-url-${link.id}`}>Page URL</label><input id={`link-url-${link.id}`} inputMode="url" maxLength={2083} value={link.url} onChange={event => changeLink(link.id, 'url', event.target.value)} placeholder="https://…" />
                <div className="link-extract-actions"><button className="manage-subject-button" type="button" disabled={!link.url.trim() || link.preview?.status === 'checking'} onClick={() => void extractLink(link)}>{link.preview?.status === 'checking' ? 'Extracting…' : 'Extract content'}</button>
                  {link.preview && <span className={`link-extract-status ${link.preview.status}`} role="status">{({ checking: 'Checking page…', success: 'Content extracted', failed: 'Extraction failed', unavailable: 'Import unavailable' })[link.preview.status]}</span>}
                </div>
                {link.preview?.status === 'success' ? <details className="link-preview"><summary>Preview extracted content ({link.preview.content.length.toLocaleString()} characters, {link.preview.images?.length ?? 0} images)</summary><pre>{link.preview.content}</pre>{link.preview.images?.map((image, index) => <figure className="website-image-preview" key={`${image.source_url}-${index}`}><Illustration src={`data:${image.media_type};base64,${image.data_base64}`} alt={image.alt || image.caption || 'Website illustration'} /><figcaption>{image.heading && <strong>{image.heading}</strong>}{(image.caption || image.alt) && <span>{image.caption || image.alt}</span>}<p>{image.context}</p></figcaption></figure>)}{link.preview.warnings?.map(message => <p className="editor-description" key={message}>{message}</p>)}</details>
                  : link.preview && link.preview.status !== 'checking' && <p className="editor-description link-extract-message">{link.preview.message}</p>}
              </div>)}
              <button className="manage-subject-button" type="button" disabled={links.length >= 100} onClick={() => setLinks(current => [...current, newLink()])}>Add another website</button>
            </div>
          </section>
        </fieldset>
        {saved && <section className="saved-sources" aria-labelledby="saved-sources-title">
          <div className="source-list-heading"><h3 id="saved-sources-title">Saved sources</h3><button className="text-button" type="button" disabled={loading || pending || !!removingId} onClick={() => { setLoading(true); setMaterialsError(''); setAttempt(value => value + 1) }}>Refresh</button></div>
          <p className="editor-description">Open a source’s correctness review below to see findings and apply suggested corrections.</p>
          {reviewActions.notice && <p role="status">{reviewActions.notice}</p>}
          {reviewActions.error && <p className="editor-error" role="alert">{reviewActions.error}</p>}
          {loading && materials.length === 0 && <p role="status">Loading sources…</p>}
          {materialsError && <p className="editor-error" role="alert">{materialsError}</p>}
          {!loading && !materialsError && materials.length === 0 && <p className="source-empty">No saved sources yet.</p>}
          <ul className="source-list">{materials.map(item => <li key={item.id}><Icon name="fileChoice" /><div><strong>{item.filename ?? item.title}</strong>{item.kind === 'link' && <small>Link metadata only — page content has not been imported.</small>}{item.error && <p className="editor-error">Processing failed. This source is saved but is not available to the tutor yet.</p>}</div><span className={`source-status ${item.status}`}>{item.kind === 'link' ? 'Not imported' : ({ ready: 'Ready', queued: 'Queued', processing: 'Processing', failed: 'Failed' })[item.status]}</span>{(item.status === 'failed' || item.status === 'ready') && <button type="button" className="icon-button remove-source" disabled={pending || loading || !!removingId} aria-label={`${removingId === item.id ? 'Removing' : 'Delete source'} ${item.filename ?? item.title}`} title="Delete source" onClick={() => setSourceToDelete(item)}><span aria-hidden="true">{removingId === item.id ? '…' : '×'}</span></button>}<MaterialReviewDetails material={item} actions={reviewActions} /></li>)}</ul>
        </section>}
        {saved && <section className="subject-delete-section" aria-labelledby="delete-subject-title">
          <div><h3 id="delete-subject-title">Delete subject</h3><p className="editor-description">Permanently remove this subject and its data for every enrolled student.</p></div>
          <button className="text-button subject-delete-button" type="button" disabled={pending || !!removingId} onClick={() => setConfirmSubjectDeletion(true)}>Delete subject</button>
        </section>}
      </div>
      <footer className="subject-editor-footer"><p className="editor-description">{dirty ? 'Changes are saved only when you submit.' : 'All changes saved.'}</p><div><button className="text-button" type="button" disabled={pending || !!removingId} onClick={closeEditor}>{notice && !dirty ? 'Done' : 'Cancel'}</button><button className="primary-button" type="submit" disabled={pending || checkingLinks || !!removingId || (!!saved && !dirty)}>{pending ? 'Saving…' : saved ? 'Save changes' : 'Create subject'}</button></div></footer>
    </form>
    {sourceToDelete && <DeleteConfirmation kind="source" name={sourceToDelete.filename ?? sourceToDelete.title} description="This will permanently delete this knowledge source. It will no longer be available to the tutor or students in this subject." onConfirm={() => removeSource(sourceToDelete)} onCancel={() => setSourceToDelete(null)} />}
    {confirmSubjectDeletion && saved && <DeleteConfirmation kind="subject" name={saved.title}
      description="This permanently deletes all materials, uploaded files, chats (including previously deleted chats), practice attempts and teacher statistics for this subject. All students will be unenrolled and the join code will stop working. User accounts and other subjects are kept."
      onConfirm={removeSubject} onCancel={() => setConfirmSubjectDeletion(false)} />}
  </dialog>
}
