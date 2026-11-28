import { useState } from 'react'
import { fetchTestQuestions } from '../api'
import { formatNumber, formatRate } from '../format'
import type { QuestionStats, StatsQuery, TopicCount } from '../types'
import { usePagedList } from '../usePagedList'
import { ListStatus, TopicFilter } from './TopicFilter'

interface TestQuestionsSectionProps {
  query: StatsQuery
  topics: TopicCount[]
  topicNames: Map<string, string>
}

export function TestQuestionsSection({ query, topics, topicNames }: TestQuestionsSectionProps) {
  const [topicId, setTopicId] = useState('')
  const list = usePagedList(fetchTestQuestions, query, topicId)

  return (
    <section className="stats-card stats-wide" aria-labelledby="questions-title">
      <div className="stats-section-head">
        <h2 id="questions-title" className="stats-card__title">
          Test questions
        </h2>
        <TopicFilter id="questions-topic" topics={topics} value={topicId} onChange={setTopicId} />
      </div>

      <ListStatus
        status={list.status}
        isEmpty={list.items.length === 0}
        emptyText="No test questions were shown for this topic in the period."
        onRetry={list.retry}
      />

      {list.status !== 'loading' && list.items.length > 0 && (
        <div className="stats-table-wrap">
          <table className="stats-table">
            <thead>
              <tr>
                <th scope="col">Question</th>
                <th scope="col">Topic</th>
                <th scope="col">Source</th>
                <th scope="col" className="stats-num">Students</th>
                <th scope="col" className="stats-num">First try</th>
                <th scope="col" className="stats-num">After retry</th>
              </tr>
            </thead>
            <tbody>
              {list.items.map((question) => (
                <tr key={`${question.question_id}-v${question.question_version}`}>
                  <td className="stats-table__question">{question.question_text}</td>
                  <td>{topicNames.get(question.topic_id) ?? question.topic_id}</td>
                  <td>{describeSource(question)}</td>
                  <td className="stats-num">
                    {formatNumber(question.answered_students)}
                    <span className="stats-muted"> / {formatNumber(question.unique_students_tested)}</span>
                  </td>
                  <td className="stats-num">{formatRate(question.first_attempt.accuracy)}</td>
                  <td className="stats-num">{describeRetry(question)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {list.hasMore && list.status !== 'loading' && (
        <button
          type="button"
          className="manage-subject-button stats-more"
          onClick={list.loadMore}
          disabled={list.status === 'loadingMore'}
        >
          {list.status === 'loadingMore' ? 'Loading…' : 'Show more questions'}
        </button>
      )}
      <p className="stats-muted stats-small">
        Students shows how many answered out of how many were shown the question.
      </p>
    </section>
  )
}

function describeSource({ source, grading_method }: QuestionStats): string {
  const origin = source.type === 'course_material' ? (source.title ?? 'Course material') : 'AI generated'
  return grading_method === 'ai' ? `${origin}, graded by AI` : origin
}

function describeRetry({ retry }: QuestionStats): string {
  if (retry.students_retried === 0) return '—'
  return `${formatNumber(retry.students_correct_after_retry)} of ${formatNumber(retry.students_retried)}`
}
