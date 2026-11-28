import { useState } from 'react'
import type { FormEvent } from 'react'
import { joinSubject } from '../subjects/api'
import type { Subject } from '../subjects/types'

export default function JoinSubjectForm({ csrfToken, onJoined }: { csrfToken: string; onJoined: (subject: Subject) => void }) {
  const [code, setCode] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!code.trim()) return
    setPending(true)
    setError('')
    try {
      const subject = await joinSubject(code.trim(), csrfToken)
      setCode('')
      onJoined(subject)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Unable to join that subject. Check the code and try again.')
    } finally {
      setPending(false)
    }
  }
  return <form className="onboarding-form" onSubmit={submit}>
    <label className="visually-hidden" htmlFor="join-code">Join code</label>
    <input id="join-code" name="join-code" autoComplete="off" placeholder="Enter a join code from your teacher" value={code} onChange={event => setCode(event.target.value)} disabled={pending} />
    <button type="submit" className="new-chat onboarding-submit" disabled={pending || !code.trim()}>{pending ? 'Joining…' : 'Join subject'}</button>
    {error && <p className="chat-error" role="alert">{error}</p>}
  </form>
}
