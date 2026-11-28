import { useEffect, useRef } from 'react'
import { Icon } from '../Icons'
import type { Activity, Subject } from '../study-data'
import { keepFocusInDialog } from '../lib/dialog'

export default function MaterialPicker({ subject, activity, onChoose, onClose }: {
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
