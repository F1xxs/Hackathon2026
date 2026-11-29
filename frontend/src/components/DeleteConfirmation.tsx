import { useEffect, useId, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { keepFocusInDialog } from '../lib/dialog'
import './DeleteConfirmation.css'

export default function DeleteConfirmation({ kind, name, description, onConfirm, onCancel }: {
  kind: 'chat' | 'source' | 'statistics' | 'subject'
  name: string
  description: string
  onConfirm: () => Promise<boolean>
  onCancel: () => void
}) {
  const id = useId()
  const dialogRef = useRef<HTMLDialogElement>(null)
  const cancelRef = useRef<HTMLButtonElement>(null)
  const busy = useRef(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    const dialog = dialogRef.current
    dialog?.showModal()
    cancelRef.current?.focus()
    return () => { if (dialog?.open) dialog.close() }
  }, [])

  function cancel() {
    if (busy.current) return
    dialogRef.current?.close()
    onCancel()
  }

  async function confirm() {
    if (busy.current) return
    busy.current = true
    setPending(true)
    setError('')
    try {
      if (await onConfirm()) {
        dialogRef.current?.close()
        onCancel()
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : `Unable to delete this ${kind}. Please try again.`)
    } finally {
      busy.current = false
      setPending(false)
    }
  }

  // Keep this above the source editor and mobile sidebar in the modal stack.
  return createPortal(<dialog ref={dialogRef} className="delete-confirmation" aria-labelledby={`${id}-title`} aria-describedby={`${id}-name ${id}-description`} aria-busy={pending}
    onKeyDown={event => { event.stopPropagation(); keepFocusInDialog(event) }}
    onCancel={event => { event.preventDefault(); event.stopPropagation(); cancel() }}
    onClose={event => event.stopPropagation()}>
    <div className="delete-confirmation-content">
      <div className="delete-confirmation-header"><h2 id={`${id}-title`}>Delete {kind}?</h2><button type="button" className="icon-button dialog-close" aria-label="Close delete confirmation" disabled={pending} onClick={cancel}><span aria-hidden="true">×</span></button></div>
      <p id={`${id}-name`} className="delete-confirmation-name">{name}</p>
      <p id={`${id}-description`}>{description} This cannot be undone.</p>
      {error && <p className="delete-confirmation-error" role="alert">{error}</p>}
    </div>
    <footer className="delete-confirmation-actions">
      <button ref={cancelRef} type="button" className="text-button" disabled={pending} onClick={cancel}>Cancel</button>
      <button type="button" className="primary-button delete-confirmation-submit" disabled={pending} onClick={() => void confirm()}>{pending ? 'Deleting…' : `Delete ${kind}`}</button>
    </footer>
  </dialog>, document.body)
}
