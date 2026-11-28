import { formatNumber, formatRate } from '../format'
import type { FirstAttempt, Tests } from '../types'

const outcomes: { key: keyof Omit<FirstAttempt, 'accuracy'>; label: string; tone: string }[] = [
  { key: 'correct_count', label: 'Correct', tone: 'good' },
  { key: 'partially_correct_count', label: 'Partly correct', tone: 'warning' },
  { key: 'incorrect_count', label: 'Incorrect', tone: 'critical' },
  { key: 'ungraded_count', label: 'Not graded yet', tone: 'neutral' },
]

export function TestsSection({ tests }: { tests: Tests }) {
  const { summary } = tests
  const first = summary.first_attempt
  const answered = outcomes.reduce((sum, outcome) => sum + first[outcome.key], 0)
  const byTopic = [...tests.by_topic].sort(
    (a, b) => (a.first_attempt.accuracy ?? 2) - (b.first_attempt.accuracy ?? 2),
  )

  return (
    <section className="stats-card stats-wide stats-tests" aria-labelledby="tests-title">
      <h2 id="tests-title" className="stats-card__title">
        Test results
      </h2>

      {summary.presented_count === 0 ? (
        <p className="stats-muted">No test questions were shown to students in this period.</p>
      ) : (
        <>
          <div className="stats-tests__headline">
            <p className="stats-tests__accuracy">{formatRate(first.accuracy)}</p>
            <p>
              correct on the first try
              <span className="stats-muted stats-small">
                {' '}
                {formatNumber(summary.answered_count)} of {formatNumber(summary.presented_count)}{' '}
                questions answered by {formatNumber(summary.unique_students_tested)} students
              </span>
            </p>
          </div>

          {answered > 0 && (
            <>
              <div className="stats-stack" aria-hidden="true">
                {outcomes
                  .filter((outcome) => first[outcome.key] > 0)
                  .map((outcome) => (
                    <span
                      key={outcome.key}
                      className={`stats-stack__part stats-tone--${outcome.tone}`}
                      style={{ flexGrow: first[outcome.key] }}
                    />
                  ))}
              </div>
              <ul className="stats-legend">
                {outcomes.map((outcome) => (
                  <li key={outcome.key}>
                    <span className={`stats-legend__swatch stats-tone--${outcome.tone}`} />
                    {outcome.label} <strong>{formatNumber(first[outcome.key])}</strong>
                  </li>
                ))}
              </ul>
            </>
          )}

          <h3 className="stats-subtitle">First-try accuracy by topic</h3>
          <ol className="stats-bars">
            {byTopic.map((topic) => (
              <li key={topic.topic_id} className="stats-bars__row">
                <span className="stats-bars__label">{topic.topic_name}</span>
                <span className="stats-bars__track" aria-hidden="true">
                  {topic.first_attempt.accuracy !== null && (
                    <span
                      className="stats-bars__fill"
                      style={{ width: `${topic.first_attempt.accuracy * 100}%` }}
                    />
                  )}
                </span>
                <span className="stats-bars__value">
                  {topic.first_attempt.accuracy === null ? (
                    <span className="stats-muted">No graded answers</span>
                  ) : (
                    <>
                      {formatRate(topic.first_attempt.accuracy)}
                      <span className="stats-muted">
                        {' '}
                        of {formatNumber(topic.answered_count)} answers
                      </span>
                    </>
                  )}
                </span>
              </li>
            ))}
          </ol>
          <p className="stats-muted stats-small">
            Only each student’s first answer to a question counts. Partly correct answers count
            as not correct.
          </p>
        </>
      )}
    </section>
  )
}
