import { useState } from 'react'
import { fetchQuestionClusters } from '../api'
import { formatNumber } from '../format'
import type { Page, QuestionCluster, StatsQuery, TopicCount } from '../types'
import { usePagedList } from '../usePagedList'
import { ListStatus, TopicFilter } from './TopicFilter'

interface ClustersSectionProps {
  query: StatsQuery
  initialPage: Page<QuestionCluster>
  topics: TopicCount[]
}

export function ClustersSection({ query, initialPage, topics }: ClustersSectionProps) {
  const [topicId, setTopicId] = useState('')
  const list = usePagedList(fetchQuestionClusters, query, topicId, initialPage)

  return (
    <section className="stats-card stats-wide" aria-labelledby="clusters-title">
      <div className="stats-section-head">
        <h2 id="clusters-title" className="stats-card__title">
          Most asked questions to AI
        </h2>
        <div className="stats-section-head__tools">
          <TopicFilter id="clusters-topic" topics={topics} value={topicId} onChange={setTopicId} />
          <span className="stats-chip stats-chip--ai">grouped by AI</span>
        </div>
      </div>

      <ListStatus
        status={list.status}
        isEmpty={list.items.length === 0}
        emptyText="No questions were asked about this topic in the period."
        onRetry={list.retry}
      />

      {list.status !== 'loading' && list.items.length > 0 && (
        <ol className="stats-clusters">
          {list.items.map((cluster) => (
            <li key={cluster.cluster_id}>
              <p className="stats-clusters__question">{cluster.representative_question}</p>
              {!topicId && <span className="stats-chip stats-chip--plain">{cluster.topic_name}</span>}
              <span className="stats-clusters__count">
                {formatNumber(cluster.unique_students)} students
                <span className="stats-muted"> · {formatNumber(cluster.question_count)} questions</span>
              </span>
            </li>
          ))}
        </ol>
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
    </section>
  )
}
