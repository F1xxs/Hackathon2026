export interface Page<T> {
  items: T[]
  next_cursor: string | null
}

export interface Chat {
  connection_id: string | null
  id: string
  subject_id: string
  title: string
  created_at: string
}

export interface QuestionSource {
  type: 'course_material' | 'ai_generated'
  material_id: string | null
  title: string | null
}

export interface QuestionOption {
  id: string
  text: string
}

export interface PublicQuestion {
  image_urls?: string[]
  test_id: string
  question_id: string
  question_version: number
  topic_id: string
  question_text: string
  answer_type: 'single_choice' | 'free_text'
  options: QuestionOption[]
  source: QuestionSource
  presented_at: string
}

export interface Message {
  id: string
  role: 'user' | 'assistant'
  content: string
  created_at: string
  test: PublicQuestion | null
  /** test_id of the question this message is explaining/reacting to, if any. */
  references_test_id: string | null
}

export interface TutorResponse {
  user_message: Message
  assistant_message: Message
  response_status: 'completed'
  analytics_status: 'pending' | 'completed' | 'failed'
}

export type SourcePreference = 'auto' | 'course_material' | 'ai_generated'

export type GradingStatus = 'pending' | 'completed' | 'failed'
export type AttemptResult = 'correct' | 'incorrect' | 'partially_correct' | null

export interface AttemptAnswer {
  selected_option_id: string | null
  text: string | null
}

export interface Attempt {
  attempt_id: string
  test_id: string
  question_id: string
  question_version: number
  attempt_number: number
  answer: AttemptAnswer
  submitted_at: string
  grading_status: GradingStatus
  result: AttemptResult
  grading_method: 'answer_key' | 'ai'
  feedback: string | null
}

export interface TestDetail {
  test: PublicQuestion
  attempts: Attempt[]
}

/** Exactly one of selectedOptionId / text, matching the question's answer_type. */
export type AnswerInput = { selectedOptionId: string } | { text: string }
