import { formatDateTime, formatNumber, formatRate } from '../format'
import type { InsightTopic, Insights } from '../types'

const statusMessages: Record<Exclude<Insights['status'], 'ready'>, string> = {
  pending: 'The summary is still being prepared. The other statistics are already up to date.',
  insufficient_data: 'There is not enough activity in this period for a useful summary yet.',
  failed: 'The summary could not be generated for this period. The other statistics are unaffected.',
}

export function InsightsSection({ insights }: { insights: Insights }) {
  const ready = insights.status === 'ready' && insights.summary
  const topics = [
    ...insights.topics_needing_attention.map((topic) => ({ topic, tone: 'attention' as const })),
    ...insights.topics_with_stronger_understanding.map((topic) => ({ topic, tone: 'strong' as const })),
  ]

  return (
    <section className="stats-card stats-insights" aria-labelledby="insights-title">
      <div className="stats-section-head">
        <h2 id="insights-title" className="stats-card__title">
          AI teaching summary
        </h2>
        {insights.generated_at && (
          <span className="stats-muted stats-small">
            Generated {formatDateTime(insights.generated_at)}
          </span>
        )}
      </div>

      <p
        className={ready ? 'stats-insights__summary' : 'stats-muted'}
        role={insights.status === 'pending' ? 'status' : undefined}
      >
        {ready
          ? insights.summary
          : statusMessages[insights.status === 'ready' ? 'insufficient_data' : insights.status]}
      </p>

      {ready && topics.length > 0 && (
        <div className="stats-insights__grid">
          {topics.map(({ topic, tone }) => (
            <InsightCard key={`${tone}-${topic.topic_id}`} topic={topic} tone={tone} />
          ))}
        </div>
      )}

      {insights.limitations.length > 0 && (
        <details className="stats-insights__limits">
          <summary>How to read this summary</summary>
          <ul>
            {insights.limitations.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </details>
      )}
    </section>
  )
}

function InsightCard({ topic, tone }: { topic: InsightTopic; tone: 'attention' | 'strong' }) {
  return (
    <article className={`stats-insight stats-insight--${tone}`}>
      <h3>
        {topic.topic_name}
        <span className="stats-insight__label">
          {tone === 'attention' ? 'needs attention' : 'stronger understanding'}
        </span>
      </h3>
      <p>{topic.observation}</p>
      {topic.suggested_action && (
        <p className="stats-insight__action">
          <strong>Suggestion:</strong> {topic.suggested_action}
        </p>
      )}
      <ul className="stats-insight__evidence">
        {topic.evidence.cluster_question_count ? (
          <li>
            {formatNumber(topic.evidence.cluster_question_count)} similar questions from{' '}
            {formatNumber(topic.evidence.cluster_unique_students ?? 0)} students
          </li>
        ) : null}
        {topic.evidence.graded_first_answers > 0 && (
          <li>
            {formatRate(topic.evidence.first_attempt_accuracy)} first-try accuracy,{' '}
            {formatNumber(topic.evidence.graded_first_answers)} graded answers
          </li>
        )}
      </ul>
    </article>
  )
}
