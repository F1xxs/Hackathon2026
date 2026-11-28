import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { keepFocusInDialog } from '../dialog'
import { Icon } from '../Icons'
import type { Subject } from '../study-data'
import { listMaterials, saveSubject, uploadMaterials } from './api'
import type { SourceFile, UploadResult } from './api'
import './subjects.css'

export default function SubjectEditor({ subject, csrfToken, onSaved, onClose }: {
  subject: Subject | null
  csrfToken: string
  onSaved: (subject: Subject) => void
  onClose: () => void
}) {
  const [saved, setSaved] = useState(subject)
  const [name, setName] = useState(subject?.title ?? '')
  const [pending, setPending] = useState<'save' | 'upload' | null>(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [materials, setMaterials] = useState<SourceFile[]>([])
  const [loading, setLoading] = useState(!!subject)
  const [materialsError, setMaterialsError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [files, setFiles] = useState<File[]>([])
  const [results, setResults] = useState<UploadResult[]>([])
  const dialogRef = useRef<HTMLDialogElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const nameRef = useRef<HTMLInputElement>(null)
  const savedId = saved?.id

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
      if (!controller.signal.aborted) setMaterialsError(caught instanceof Error ? caught.message : 'Unable to load source files.')
    }).finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [savedId, attempt])

  const processing = materials.some(item => item.status === 'queued' || item.status === 'processing')
  useEffect(() => {
    if (!processing) return
    const timer = setInterval(() => { setLoading(true); setMaterialsError(''); setAttempt(value => value + 1) }, 5000)
    return () => clearInterval(timer)
  }, [processing])

  async function save(event: FormEvent) {
    event.preventDefault()
    if (pending) return
    if (!name.trim()) { setError('Enter a subject name.'); nameRef.current?.focus(); return }
    setPending('save')
    setError('')
    setNotice('')
    try {
      const value = await saveSubject(saved?.id, name.trim(), csrfToken)
      if (!saved) setLoading(true)
      setSaved({ ...value, joinCode: saved?.joinCode ?? value.joinCode })
      setName(value.title)
      setNotice(saved ? 'Subject saved.' : 'Subject created. You can add source files below.')
      onSaved(value)
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Unable to save the subject.') }
    finally { setPending(null) }
  }

  async function upload(event: FormEvent) {
    event.preventDefault()
    if (!saved || pending || files.length === 0) return
    setPending('upload')
    setError('')
    setNotice('')
    setResults([])
    try {
      const response = await uploadMaterials(saved.id, files, csrfToken)
      setResults(response)
      setFiles([])
      if (inputRef.current) inputRef.current.value = ''
      setNotice(response.some(item => item.error) ? 'Some files could not be added. Check the results below.' : 'Files added. They will be available after processing.')
      setLoading(true)
      setMaterialsError('')
      setAttempt(value => value + 1)
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Unable to upload files. Please try again.') }
    finally { setPending(null) }
  }

  return <dialog ref={dialogRef} className="subject-editor" aria-labelledby="subject-editor-title" onKeyDown={keepFocusInDialog} onCancel={event => { if (pending) event.preventDefault() }} onClose={() => { if (!dialogRef.current?.open) onClose() }} onClick={event => { if (event.target === event.currentTarget && !pending) onClose() }}>
    <div className="subject-editor-panel">
      <div className="dialog-top"><h2 id="subject-editor-title">{saved ? 'Edit subject' : 'Create a subject'}</h2><button className="text-button" type="button" disabled={!!pending} onClick={onClose}>Close</button></div>
      <p className="editor-description">Manage the subject and the materials shared with its students.</p>
      {saved?.joinCode && <p className="join-code-banner">Share this join code with students: <strong>{saved.joinCode}</strong></p>}
      {error && <p className="editor-error" role="alert">{error}</p>}
      {notice && <p className="editor-notice" role="status">{notice}</p>}
      <form className="subject-name-form" onSubmit={save}>
        <label htmlFor="subject-name">Subject name</label>
        <div><input ref={nameRef} id="subject-name" name="subject-name" value={name} maxLength={200} autoComplete="off" disabled={!!pending} onChange={event => setName(event.target.value)} required /><button className="primary-button" disabled={!!pending}>{pending === 'save' ? 'Saving…' : saved ? 'Save name' : 'Create subject'}</button></div>
      </form>
      {saved && <section className="subject-sources" aria-labelledby="source-files-title">
        <h3 id="source-files-title">Source files</h3>
        <p className="editor-description">Add lecture notes, readings or exercises for this subject.</p>
        <form className="upload-form" onSubmit={upload}>
          <label htmlFor="source-files">Choose source files</label>
          <input ref={inputRef} id="source-files" name="files" type="file" multiple accept=".pdf,.docx,.txt,.md,.csv,.json,.html,.htm" disabled={!!pending} onChange={event => setFiles(Array.from(event.target.files ?? []))} aria-describedby="source-file-types" />
          <p id="source-file-types" className="editor-description">PDF, DOCX, text, Markdown, CSV, JSON or HTML.</p>
          <button className="primary-button" disabled={!!pending || files.length === 0}>{pending === 'upload' ? 'Uploading…' : 'Upload files'}</button>
        </form>
        {results.length > 0 && <ul className="upload-results" aria-label="Upload results">{results.map((item, index) => <li key={index} className={item.error ? 'has-error' : ''}><strong>{item.filename}</strong><span>{item.error ?? (item.duplicate ? 'Already added to this subject.' : 'Added for processing.')}</span></li>)}</ul>}
        <div className="source-list-heading"><h4>Current files</h4><button className="text-button" type="button" disabled={loading || !!pending} onClick={() => { setLoading(true); setMaterialsError(''); setAttempt(value => value + 1) }}>Refresh</button></div>
        {loading && materials.length === 0 && <p role="status">Loading files…</p>}
        {materialsError && <p className="editor-error" role="alert">{materialsError}</p>}
        {!loading && !materialsError && materials.length === 0 && <p className="source-empty">No source files yet. Add the first file above.</p>}
        <ul className="source-list">{materials.map(item => <li key={item.id}><Icon name="fileChoice" /><div><strong>{item.filename ?? item.title}</strong>{item.error && <p className="editor-error">{item.error}</p>}</div><span className={`source-status ${item.status}`}>{({ ready: 'Ready', queued: 'Queued', processing: 'Processing', failed: 'Failed' })[item.status]}</span></li>)}</ul>
      </section>}
    </div>
  </dialog>
}
