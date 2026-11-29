import type { SourceFile } from './api'
import type { Severity, useMaterialReviews } from './materialReviewState'

const severityOrder: Severity[] = ['critical', 'serious', 'moderate', 'minor', 'insignificant']
const labels = { waiting: 'Waiting for source processing', queued: 'Review queued', processing: 'Reviewing…', completed: 'Review complete', failed: 'Review failed', unavailable: 'Review unavailable — import readable content first' }

export default function MaterialReviewDetails({ material, actions }: { material: SourceFile; actions: ReturnType<typeof useMaterialReviews> }) {
  const { reviews, retrying, applying, apply, retry } = actions
  const review = reviews.find(item => item.document_id === material.id)
  const warnings = review?.sections.filter(section => section.verification_warning) ?? []
  const issues = (review?.sections ?? []).flatMap(section => section.issues.map((issue, issueIndex) => ({ ...issue, issueIndex, ordinal: section.ordinal, page: section.page }))).sort((a, b) => severityOrder.indexOf(a.severity) - severityOrder.indexOf(b.severity))
  return <details className="material-review" key={material.id}>
    <summary><strong>Correctness review</strong><span>{review ? labels[review.status] : 'Loading review…'}{issues.length > 0 ? ` · ${issues.length} finding${issues.length === 1 ? '' : 's'} · Highest: ${issues[0].severity}` : ''}{warnings.length ? ' · Some feedback needs verification' : ''}</span></summary>
    <p className="editor-description">Automatic feedback on extracted text. AI can miss errors or flag valid claims; references are not independently verified.</p>
    <p className="editor-description">Severity: insignificant (typos), minor (imprecision), moderate (confusion), serious (wrong concepts), critical (fundamental misconceptions or dangerous instructions).</p>
    {warnings.map(section => <p className="review-verification-warning" key={section.ordinal}>Passage {section.ordinal + 1}: {section.verification_warning}</p>)}
    {review && review.applied_corrections > 0 && <p>{review.applied_corrections} correction(s) saved in the study text. The uploaded original is preserved.</p>}
    {!!review?.applied_changes?.length && <details><summary>Applied changes ({review.applied_changes.length})</summary>{review.applied_changes.map((change, index) => <div key={index}><p><strong>Previous text</strong></p><blockquote>{change.quote}</blockquote><p><strong>Replacement</strong></p><blockquote>{change.replacement}</blockquote></div>)}</details>}
    {review?.status === 'failed' && <><p className="editor-error">{review.error}</p><button type="button" className="text-button" disabled={retrying !== null} onClick={() => void retry(material.id)}>{retrying === material.id ? 'Retrying…' : 'Retry review'}</button></>}
    {review && ['queued', 'processing'].includes(review.status) && <p role="status">Reviewing all extracted passages. {review.sections.length} of {review.total_passages} reviewed.</p>}
    {issues.map((issue, index) => <article className="material-review-issue" key={`${issue.ordinal}-${index}`}>
      <p><strong className={`review-severity ${issue.severity}`}>{issue.severity}</strong> · {issue.certainty === 'needs_verification' ? 'Needs verification' : 'Likely error'} · {issue.page ? `Page ${issue.page}, ` : ''}Passage {issue.ordinal + 1}</p>
      <p><strong>Current text</strong></p><blockquote>{issue.quote}</blockquote><p>{issue.explanation}</p>
      <p><strong>Replace with</strong></p><blockquote>{issue.replacement}</blockquote>
      <p><strong>Why this change:</strong> {issue.correction}</p>
      <p className="editor-description">Applies this exact replacement to every matching occurrence in this source’s extracted study text, then reindexes it for students. The uploaded original and its layout stay unchanged.</p>
      {review?.status === 'completed' && <button type="button" className="manage-subject-button" disabled={applying || issue.quote === issue.replacement} onClick={() => void apply(review, issue.ordinal, issue.issueIndex)}>{applying ? 'Applying…' : 'Apply correction'}</button>}
    </article>)}
    {review?.status === 'completed' && issues.length === 0 && warnings.length === 0 && <p>No specific issues identified in the extracted text. This does not guarantee the material is error-free.</p>}
    {!!review?.sections.length && <details><summary>Passage analysis ({review.sections.length})</summary>{review.sections.map(section => <div key={section.ordinal}><h4>{section.page ? `Page ${section.page} · ` : ''}Passage {section.ordinal + 1}</h4><p>{section.analysis}</p></div>)}</details>}
  </details>
}
