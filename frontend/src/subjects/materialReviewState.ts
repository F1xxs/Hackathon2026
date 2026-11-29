import { useEffect, useState } from 'react'
import { apiRequest } from '../api/client'
import type { SourceFile } from './api'

export type Severity = 'insignificant' | 'minor' | 'moderate' | 'serious' | 'critical'
type Issue = { severity: Severity; quote: string; explanation: string; correction: string; replacement: string; certainty: 'likely_error' | 'needs_verification' }
type Section = { verification_warning: string | null; ordinal: number; page: number | null; analysis: string; issues: Issue[] }
type Review = { document_id: string; status: 'waiting' | 'queued' | 'processing' | 'completed' | 'failed' | 'unavailable'; sections: Section[]; error: string | null; updated_at: string; total_passages: number; applied_corrections: number; applied_changes: { quote: string; replacement: string }[] }
export function useMaterialReviews(subjectId: string | undefined, materials: SourceFile[], csrfToken: string, onApplied: () => void, refreshKey: number) {
  const [reviews, setReviews] = useState<Review[]>([])
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [applying, setApplying] = useState(false)
  const [notice, setNotice] = useState('')
  const [retrying, setRetrying] = useState<string | null>(null)
  const shouldPoll = materials.some(material =>
    material.status === 'queued' || material.status === 'processing' || !reviews.some(review => review.document_id === material.id),
  ) || reviews.some(review => ['waiting', 'queued', 'processing'].includes(review.status))
  useEffect(() => {
    if (!subjectId) return
    const endpoint = `/api/subjects/${encodeURIComponent(subjectId)}/material-reviews`
    const controller = new AbortController()
    let loading = false
    async function load() {
      if (loading) return
      loading = true
      try {
        const data = await apiRequest<Review[]>(endpoint, { signal: controller.signal })
        if (!controller.signal.aborted) { setReviews(data); setError('') }
      } catch (caught) {
        if (!controller.signal.aborted) setError(caught instanceof Error ? caught.message : 'Could not load material reviews.')
      } finally { loading = false }
    }
    void load()
    const timer = shouldPoll ? setInterval(() => { void load() }, 5000) : undefined
    return () => { controller.abort(); if (timer !== undefined) clearInterval(timer) }
  }, [subjectId, attempt, shouldPoll, refreshKey])

  async function apply(review: Review, ordinal: number, issueIndex: number) {
    if (!subjectId) return
    setApplying(true)
    setError('')
    try {
      await apiRequest(`/api/subjects/${encodeURIComponent(subjectId)}/materials/${encodeURIComponent(review.document_id)}/review/apply`, {
        method: 'POST', csrfToken,
        body: { review_updated_at: review.updated_at, ordinal, issue_index: issueIndex },
      })
      setReviews(current => current.map(item => item.document_id === review.document_id ? { ...item, status: 'waiting', sections: [] } : item))
      onApplied()
      setNotice('Correction saved. The updated study text is being indexed and will receive a fresh review.')
      setAttempt(value => value + 1)
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Could not apply correction.') }
    finally { setApplying(false) }
  }

  async function retry(id: string) {
    if (!subjectId) return
    setRetrying(id)
    try {
      await apiRequest(`/api/subjects/${encodeURIComponent(subjectId)}/materials/${encodeURIComponent(id)}/review/retry`, { method: 'POST', csrfToken })
      setAttempt(value => value + 1)
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'Could not retry review.') }
    finally { setRetrying(null) }
  }

  return { reviews, error, notice, retrying, applying, apply, retry }
}

