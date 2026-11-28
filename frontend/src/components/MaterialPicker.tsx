import { useEffect, useRef, useState } from 'react'
import { Icon } from '../Icons'
import { keepFocusInDialog } from '../lib/dialog'
import type { Activity, Subject } from '../study-data'
import { listMaterials } from '../subjects/api'
import type { SourceFile } from '../subjects/api'

export default function MaterialPicker({ subject, activity, onChoose, onClose }: {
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
      <div className="dialog-top"><p><strong>{browse ? 'Teacher materials' : activity.title}</strong><span>/ {subject.title}</span></p><button className="text-button" onClick={onClose}>Cancel</button></div>
      <h2 id="material-question">{browse ? `${subject.title} materials` : activity.question}</h2>
      {loading && <p className="material-picker-status" role="status">Loading materials…</p>}
      {error && <p className="editor-error" role="alert">{error}</p>}
      {!loading && !error && ready.length === 0 && <p className="material-picker-status">{files.some(file => file.status === 'queued' || file.status === 'processing') ? 'Your materials are still processing. Try again shortly.' : 'No ready materials yet. Your teacher needs to add source files for this subject.'}</p>}
      {(!loading && (error || ready.length === 0)) && <button className="text-button" onClick={() => { setLoading(true); setError(''); setAttempt(value => value + 1) }}>Try again</button>}
      {!loading && !error && ready.length > 0 && <div className="material-options">
        {[...ready.map(file => file.title), `All ${subject.title} materials`].map((material, index) => <button className="material-option" key={index} onClick={() => onChoose(material)}>
          <Icon name="fileChoice" /><span><strong>{material}</strong><small>{index === ready.length ? 'Use everything shared for this subject' : 'Teacher material'}</small></span><Icon name="chevronChoice" />
        </button>)}
      </div>}
    </div>
  </dialog>
}
