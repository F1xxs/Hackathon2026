import { formatNumber } from '../format'
import type { Topics } from '../types'

export function TopicsSection({ topics }: { topics: Topics }) {
  const sorted = [...topics.items].sort(
    (a, b) => b.prompt_count - a.prompt_count || a.topic_id.localeCompare(b.topic_id),
  )
  const max = Math.max(1, ...sorted.map((topic) => topic.prompt_count))

  return (
    <section className="stats-card stats-topics" aria-labelledby="topics-title">
      <h2 id="topics-title" className="stats-card__title">
        Most asked topics
      </h2>
      <p className="stats-muted stats-small">Student prompts per topic, as classified by AI.</p>

      {sorted.length === 0 ? (
        <p className="stats-muted">No prompts have been classified in this period.</p>
      ) : (
        <ol className="stats-bars">
          {sorted.map((topic) => (
            <li key={topic.topic_id} className="stats-bars__row">
              <span className="stats-bars__label">{topic.name}</span>
              <span className="stats-bars__track" aria-hidden="true">
                <span
                  className="stats-bars__fill"
                  style={{ width: `${(topic.prompt_count / max) * 100}%` }}
                />
              </span>
              <span className="stats-bars__value">
                {formatNumber(topic.prompt_count)}
                <span className="stats-muted"> from {formatNumber(topic.unique_students)} students</span>
              </span>
            </li>
          ))}
        </ol>
      )}

      <ul className="stats-footnotes stats-small">
        <li>
          {formatNumber(topics.analyzed_student_prompts)} of{' '}
          {formatNumber(topics.total_student_prompts)} prompts analysed
        </li>
        {topics.unclassified_student_prompts > 0 && (
          <li>{formatNumber(topics.unclassified_student_prompts)} without a clear topic</li>
        )}
        {topics.pending_student_prompts > 0 && (
          <li>{formatNumber(topics.pending_student_prompts)} still being analysed</li>
        )}
      </ul>
    </section>
  )
}
