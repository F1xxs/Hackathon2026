// Response types for the teacher dashboard analytics endpoints
// (sections 1–5 and the combined dashboard in the API specification).

export type Rate = number | null

export interface Period {
  from: string
  to: string
}

export interface AnalyticsResponse<T> {
  subject_id: string
  period: Period
  updated_at: string
  data: T
}

export interface Page<T> {
  items: T[]
  next_cursor: string | null
}

/** A subject from GET /api/subjects (subjects the teacher manages). */
export interface Subject {
  id: string
  name: string
  teacher: { id: string; display_name: string }
}

export interface TopicCount {
  topic_id: string
  name: string
  prompt_count: number
  unique_students: number
}

export interface Topics {
  total_student_prompts: number
  analyzed_student_prompts: number
  pending_student_prompts: number
  unclassified_student_prompts: number
  items: TopicCount[]
}

export interface QuestionCluster {
  cluster_id: string
  topic_id: string
  topic_name: string
  representative_question: string
  question_count: number
  unique_students: number
}

export interface FirstAttempt {
  correct_count: number
  incorrect_count: number
  partially_correct_count: number
  ungraded_count: number
  accuracy: Rate
}

export interface TestSummary {
  unique_students_tested: number
  presented_count: number
  answered_count: number
  unanswered_count: number
  first_attempt: FirstAttempt
}

export interface TopicTests extends TestSummary {
  topic_id: string
  topic_name: string
}

export interface Tests {
  summary: TestSummary
  by_topic: TopicTests[]
}

export interface QuestionSource {
  type: 'course_material' | 'ai_generated'
  material_id: string | null
  title: string | null
}

export interface QuestionStats {
  question_id: string
  question_version: number
  question_text: string
  topic_id: string
  source: QuestionSource
  grading_method: 'answer_key' | 'ai'
  unique_students_tested: number
  answered_students: number
  unanswered_students: number
  first_attempt: {
    correct_students: number
    incorrect_students: number
    partially_correct_students: number
    ungraded_students: number
    accuracy: Rate
  }
  retry: {
    students_retried: number
    students_correct_after_retry: number
  }
}

export type Bucket = 'day' | 'week'

export interface ActivityCounts {
  active_students: number
  active_chats: number
  student_prompt_count: number
}

export interface ActivityBucket extends ActivityCounts {
  date: string
}

export interface Activity {
  timezone: string
  bucket: Bucket
  summary: ActivityCounts
  series: ActivityBucket[]
}

export interface Evidence {
  question_cluster_ids?: string[]
  cluster_question_count?: number
  cluster_unique_students?: number
  graded_first_answers: number
  first_attempt_accuracy: Rate
  unique_students_tested: number
}

export interface InsightTopic {
  topic_id: string
  topic_name: string
  observation: string
  suggested_action?: string | null
  evidence: Evidence
}

export type InsightsStatus = 'pending' | 'ready' | 'insufficient_data' | 'failed'

export interface Insights {
  status: InsightsStatus
  generated_at: string | null
  evidence_updated_at: string | null
  summary: string | null
  topics_needing_attention: InsightTopic[]
  topics_with_stronger_understanding: InsightTopic[]
  limitations: string[]
}

export interface Dashboard {
  topics: Topics
  question_clusters: Page<QuestionCluster>
  tests: Tests
  activity: Activity
  insights: Insights
}

/** Query parameters shared by every analytics request. */
export interface StatsQuery {
  subjectId: string
  period: Period
  bucket: Bucket
  timezone: string
}
