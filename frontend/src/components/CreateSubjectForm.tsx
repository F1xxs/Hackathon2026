import { useState } from 'react'
import type { FormEvent } from 'react'
import { createSubject } from '../subjects/api'
import type { Subject } from '../subjects/types'

export default function CreateSubjectForm({ csrfToken, onCreated }: { csrfToken: string; onCreated: (subject: Subject) => void }) {
  const [name, setName] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [createdCode, setCreatedCode] = useState<{ name: string; code: string } | null>(null)
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!name.trim()) return
    setPending(true)
    setError('')
    try {
      const subject = await createSubject(name.trim(), csrfToken)
      setCreatedCode({ name: subject.name, code: subject.join_code })
      setName('')
      onCreated(subject)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Unable to create that subject. Please try again.')
    } finally {
      setPending(false)
    }
  }
  return <>
    {createdCode && <p className="join-code-banner">“{createdCode.name}” created. Share this join code with students: <strong>{createdCode.code}</strong></p>}
    <form className="onboarding-form" onSubmit={submit}>
      <label className="visually-hidden" htmlFor="subject-name">Subject name</label>
      <input id="subject-name" name="subject-name" autoComplete="off" placeholder="New subject name" value={name} onChange={event => setName(event.target.value)} disabled={pending} />
      <button type="submit" className="new-chat onboarding-submit" disabled={pending || !name.trim()}>{pending ? 'Creating…' : 'Create subject'}</button>
      {error && <p className="chat-error" role="alert">{error}</p>}
    </form>
  </>
}
