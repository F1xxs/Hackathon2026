import type { TopicCount } from '../types'

interface TopicFilterProps {
  id: string
  topics: TopicCount[]
  value: string
  onChange: (topicId: string) => void
}

export function TopicFilter({ id, topics, value, onChange }: TopicFilterProps) {
  return (
    <label className="stats-select" htmlFor={id}>
      <span>Topic</span>
      <select id={id} value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">All topics</option>
        {topics.map((topic) => (
          <option key={topic.topic_id} value={topic.topic_id}>
            {topic.name}
          </option>
        ))}
      </select>
    </label>
  )
}

export function ListStatus({
  status,
  isEmpty,
  emptyText,
  onRetry,
}: {
  status: 'loading' | 'ready' | 'loadingMore' | 'error'
  isEmpty: boolean
  emptyText: string
  onRetry: () => void
}) {
  if (status === 'loading') {
    return (
      <p className="stats-muted" role="status">
        Loading…
      </p>
    )
  }
  if (status === 'error') {
    return (
      <p role="alert">
        This list could not be loaded.{' '}
        <button type="button" className="stats-link-button" onClick={onRetry}>
          Try again
        </button>
      </p>
    )
  }
  if (isEmpty) return <p className="stats-muted">{emptyText}</p>
  return null
}
