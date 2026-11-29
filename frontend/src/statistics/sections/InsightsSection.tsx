import { formatDateTime, formatNumber, formatRate } from '../format'
import type { InsightTopic, Insights } from '../types'
import { waveDuration } from '../wave'
import { WaveText } from './WaveText'

const statusMessages: Record<Exclude<Insights['status'], 'ready'>, string> = {
  pending: 'The summary is still being prepared. The other statistics are already up to date.',
  insufficient_data: 'There is not enough activity in this period for a useful summary yet.',
  failed: 'The summary could not be generated for this period. The other statistics are unaffected.',
}

type Tone = 'attention' | 'strong'

const groups: { tone: Tone; title: string; empty: string }[] = [
  { tone: 'attention', title: 'Needs attention', empty: 'No topic stands out as difficult.' },
  { tone: 'strong', title: 'Stronger understanding', empty: 'No topic stands out as clearly understood yet.' },
]

/**
 * Makes AI-written text readable without changing its meaning: topic IDs
 * become names, raw field dumps such as `cluster_question_count=3` are
 * dropped (the same numbers are shown as labels below), and 0–1 rates
 * become percentages.
 */
const fieldWords: Record<string, string> = {
  first_attempt_accuracy: 'first-try accuracy',
  graded_first_answers: 'graded first answers',
  cluster_question_count: 'similar questions',
  cluster_unique_students: 'students asking',
  unique_students_tested: 'students tested',
  question_cluster_ids: 'question groups',
}

function tidyAiText(text: string, topicNames: Map<string, string>): string {
  const percent = (value: string) => `${Math.round(Number(value) * 100)}%`
  return (
    text
      .replace(/\btopic_[A-Za-z0-9_-]+/g, (id) => topicNames.get(id) ?? id)
      // "name=value" dumps repeat numbers already shown as labels below.
      .replace(/[;,]?\s*\b[a-z]+(?:_[a-z]+)+\s*=\s*[\w.]+/g, '')
      // Remaining field names read as plain words.
      .replace(/\b[a-z]+(?:_[a-z]+)+\b/g, (name) => fieldWords[name] ?? name.replaceAll('_', ' '))
      // 0–1 rates next to "accuracy" become percentages.
      .replace(
        /\b(accuracy(?:\s+(?:was|of|is|at))?\s+)(0?\.\d+|1\.0+)\b/gi,
        (_, lead: string, value: string) => lead + percent(value),
      )
      .replace(/\((0?\.\d+|1\.0+),/g, (_, value: string) => `(${percent(value)},`)
      .replace(/\bnull (first-try|first-attempt) accuracy\b/gi, 'no first-try accuracy yet')
      .replace(/\s+([.,;])/g, '$1')
      .replace(/[;,]\s*\./g, '.')
      .replace(/\s{2,}/g, ' ')
      .trim()
  )
}

function count(value: number, singular: string, plural = `${singular}s`): string {
  return `${formatNumber(value)} ${value === 1 ? singular : plural}`
}

/** `animate` plays the arrival animation for a summary that just finished generating. */
export function InsightsSection({
  insights,
  topicNames,
  animate = false,
  onGenerateSuggestions,
  generating = false,
  generateError = '',
}: {
  insights: Insights
  topicNames: Map<string, string>
  animate?: boolean
  /** Asks the backend for a fresh summary right away. Omit to hide the retry action. */
  onGenerateSuggestions?: () => void
  generating?: boolean
  generateError?: string
}) {
  const tidy = (text: string) => tidyAiText(text, topicNames)
  const summary = insights.status === 'ready' && insights.summary ? tidy(insights.summary) : null
  // Topic cards rise in one after another once the summary text has landed.
  const cardsStart = summary && animate ? waveDuration(summary) : 0
  const reveal = (order: number) =>
    animate ? { className: 'stats-reveal', style: { animationDelay: `${cardsStart + order * 120}ms` } } : {}
  // Reveal order: each group's title, then its cards; the second group follows the first.
  const groupStart = (groupIndex: number) =>
    groupIndex === 0 ? 0 : topicsByTone[groups[0].tone].length + 1
  const topicsByTone: Record<Tone, InsightTopic[]> = {
    attention: insights.topics_needing_attention,
    strong: insights.topics_with_stronger_understanding,
  }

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

      {insights.status === 'pending' ? (
        <div className="stats-insights__loading" role="status">
          <span className="stats-typing-dots" aria-hidden="true">
            <span />
            <span />
            <span />
          </span>
          Lecly is preparing a summary of this period…
        </div>
      ) : (
        <p className={summary ? 'stats-insights__summary' : 'stats-muted'}>
          {summary ? (
            <WaveText text={summary} animate={animate} />
          ) : (
            statusMessages[insights.status === 'ready' ? 'insufficient_data' : insights.status]
          )}
        </p>
      )}

      {onGenerateSuggestions && (
        <div className="stats-insights__retry">
          <button
            type="button"
            className="text-button"
            disabled={generating || insights.status === 'pending'}
            onClick={onGenerateSuggestions}
          >
            {generating || insights.status === 'pending'
              ? 'Generating…'
              : summary
                ? 'Regenerate suggestions'
                : 'Generate suggestions'}
          </button>
          {generateError && <p className="chat-error" role="alert">{generateError}</p>}
        </div>
      )}

      {summary && (
        <div className="stats-insights__columns">
          {groups.map((group, groupIndex) => (
            <div key={group.tone} className={`stats-insight-group stats-insight-group--${group.tone}`}>
              <h3 {...reveal(groupStart(groupIndex))}>
                {group.title}
                <span className="stats-insight-group__count">{topicsByTone[group.tone].length}</span>
              </h3>
              {topicsByTone[group.tone].length === 0 ? (
                <p className="stats-muted stats-small">{group.empty}</p>
              ) : (
                topicsByTone[group.tone].map((topic, topicIndex) => (
                  <div key={topic.topic_id} {...reveal(groupStart(groupIndex) + 1 + topicIndex)}>
                    <InsightCard topic={topic} tidy={tidy} />
                  </div>
                ))
              )}
            </div>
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

function InsightCard({ topic, tidy }: { topic: InsightTopic; tidy: (text: string) => string }) {
  const { evidence } = topic
  return (
    <article className="stats-insight">
      <h4>{topic.topic_name}</h4>
      <p>{tidy(topic.observation)}</p>
      {topic.suggested_action && (
        <div className="stats-insight__action">
          <span>Suggested next step</span>
          <p>{tidy(topic.suggested_action)}</p>
        </div>
      )}
      <ul className="stats-insight__stats" aria-label="Evidence">
        {evidence.graded_first_answers > 0 && (
          <>
            <li className="stats-chip">{formatRate(evidence.first_attempt_accuracy)} first try</li>
            <li className="stats-chip">{count(evidence.graded_first_answers, 'graded answer')}</li>
          </>
        )}
        {evidence.cluster_unique_students ? (
          <li className="stats-chip">{count(evidence.cluster_unique_students, 'student')} asked</li>
        ) : null}
      </ul>
    </article>
  )
}
