// Illustrative data shaped like the analytics API, used until the frontend
// talks to the real backend. Values follow the examples in the specification.

import type {
  Activity,
  ActivityBucket,
  Insights,
  QuestionCluster,
  QuestionStats,
  Tests,
  Topics,
} from './types'

export const mockTopics: Topics = {
  total_student_prompts: 600,
  analyzed_student_prompts: 580,
  pending_student_prompts: 20,
  unclassified_student_prompts: 30,
  items: [
    { topic_id: 'topic_derivatives', name: 'Derivatives', prompt_count: 150, unique_students: 35 },
    { topic_id: 'topic_limits', name: 'Limits', prompt_count: 120, unique_students: 28 },
    { topic_id: 'topic_integrals', name: 'Integrals', prompt_count: 180, unique_students: 40 },
    { topic_id: 'topic_series', name: 'Series', prompt_count: 60, unique_students: 17 },
    { topic_id: 'topic_continuity', name: 'Continuity', prompt_count: 40, unique_students: 14 },
  ],
}

const clusterSeeds: [string, string, string, number, number][] = [
  ['topic_derivatives', 'Derivatives', 'When should I use the chain rule?', 42, 19],
  ['topic_integrals', 'Integrals', 'How do I choose u for substitution?', 38, 21],
  ['topic_derivatives', 'Derivatives', 'How does the product rule work?', 31, 16],
  ['topic_integrals', 'Integrals', 'When does integration by parts help?', 29, 15],
  ['topic_limits', 'Limits', 'What does it mean when a limit does not exist?', 27, 14],
  ['topic_limits', 'Limits', 'When can I apply L’Hôpital’s rule?', 24, 13],
  ['topic_integrals', 'Integrals', 'Why do I add a constant of integration?', 22, 15],
  ['topic_series', 'Series', 'How do I know which convergence test to use?', 20, 11],
  ['topic_derivatives', 'Derivatives', 'How do I differentiate implicitly?', 18, 10],
  ['topic_integrals', 'Integrals', 'How do I find the area between two curves?', 17, 12],
  ['topic_limits', 'Limits', 'How do one-sided limits differ from regular limits?', 15, 9],
  ['topic_continuity', 'Continuity', 'Is a function continuous if it has a hole?', 14, 9],
  ['topic_derivatives', 'Derivatives', 'What is the derivative of an inverse function?', 13, 8],
  ['topic_series', 'Series', 'What is the difference between a sequence and a series?', 12, 8],
  ['topic_integrals', 'Integrals', 'How do I handle improper integrals?', 11, 7],
  ['topic_limits', 'Limits', 'How do I evaluate limits at infinity?', 10, 7],
  ['topic_derivatives', 'Derivatives', 'How are derivatives used to find maxima?', 10, 8],
  ['topic_continuity', 'Continuity', 'What does the intermediate value theorem say?', 9, 6],
  ['topic_series', 'Series', 'How do I find a Taylor polynomial?', 9, 6],
  ['topic_integrals', 'Integrals', 'How do partial fractions work?', 8, 5],
  ['topic_derivatives', 'Derivatives', 'What is a related rates problem?', 7, 5],
  ['topic_limits', 'Limits', 'Why does the squeeze theorem work?', 6, 5],
  ['topic_continuity', 'Continuity', 'What kinds of discontinuity are there?', 5, 4],
  ['topic_series', 'Series', 'What is the radius of convergence?', 5, 4],
]

export const mockClusters: QuestionCluster[] = clusterSeeds.map(
  ([topic_id, topic_name, representative_question, question_count, unique_students], index) => ({
    cluster_id: `cluster_${String(index + 1).padStart(3, '0')}`,
    topic_id,
    topic_name,
    representative_question,
    question_count,
    unique_students,
  }),
)

export const mockTests: Tests = {
  summary: {
    unique_students_tested: 40,
    presented_count: 100,
    answered_count: 90,
    unanswered_count: 10,
    first_attempt: {
      correct_count: 54,
      incorrect_count: 30,
      partially_correct_count: 6,
      ungraded_count: 0,
      accuracy: 0.6,
    },
  },
  by_topic: [
    {
      topic_id: 'topic_derivatives',
      topic_name: 'Derivatives',
      unique_students_tested: 30,
      presented_count: 60,
      answered_count: 54,
      unanswered_count: 6,
      first_attempt: {
        correct_count: 30,
        incorrect_count: 20,
        partially_correct_count: 4,
        ungraded_count: 0,
        accuracy: 0.5556,
      },
    },
    {
      topic_id: 'topic_limits',
      topic_name: 'Limits',
      unique_students_tested: 25,
      presented_count: 40,
      answered_count: 36,
      unanswered_count: 4,
      first_attempt: {
        correct_count: 24,
        incorrect_count: 10,
        partially_correct_count: 2,
        ungraded_count: 0,
        accuracy: 0.6667,
      },
    },
    {
      topic_id: 'topic_series',
      topic_name: 'Series',
      unique_students_tested: 4,
      presented_count: 4,
      answered_count: 0,
      unanswered_count: 4,
      first_attempt: {
        correct_count: 0,
        incorrect_count: 0,
        partially_correct_count: 0,
        ungraded_count: 0,
        accuracy: null,
      },
    },
  ],
}

export const mockTestQuestions: QuestionStats[] = [
  {
    question_id: 'question_001',
    question_version: 1,
    question_text: 'What is the derivative of x²?',
    topic_id: 'topic_derivatives',
    source: { type: 'course_material', material_id: 'material_001', title: 'Week 3 exercises' },
    grading_method: 'answer_key',
    unique_students_tested: 20,
    answered_students: 18,
    unanswered_students: 2,
    first_attempt: {
      correct_students: 12,
      incorrect_students: 5,
      partially_correct_students: 1,
      ungraded_students: 0,
      accuracy: 0.6667,
    },
    retry: { students_retried: 4, students_correct_after_retry: 3 },
  },
  {
    question_id: 'question_002',
    question_version: 2,
    question_text: 'Differentiate sin(3x²) and explain which rule you used.',
    topic_id: 'topic_derivatives',
    source: { type: 'ai_generated', material_id: null, title: null },
    grading_method: 'ai',
    unique_students_tested: 22,
    answered_students: 20,
    unanswered_students: 2,
    first_attempt: {
      correct_students: 8,
      incorrect_students: 9,
      partially_correct_students: 3,
      ungraded_students: 0,
      accuracy: 0.4,
    },
    retry: { students_retried: 9, students_correct_after_retry: 5 },
  },
  {
    question_id: 'question_003',
    question_version: 1,
    question_text: 'Evaluate the limit of (x² − 1)/(x − 1) as x approaches 1.',
    topic_id: 'topic_limits',
    source: { type: 'course_material', material_id: 'material_002', title: 'Week 2 exercises' },
    grading_method: 'answer_key',
    unique_students_tested: 25,
    answered_students: 23,
    unanswered_students: 2,
    first_attempt: {
      correct_students: 17,
      incorrect_students: 5,
      partially_correct_students: 1,
      ungraded_students: 0,
      accuracy: 0.7391,
    },
    retry: { students_retried: 4, students_correct_after_retry: 4 },
  },
  {
    question_id: 'question_004',
    question_version: 1,
    question_text: 'Explain why the limit of sin(x)/x as x approaches 0 equals 1.',
    topic_id: 'topic_limits',
    source: { type: 'ai_generated', material_id: null, title: null },
    grading_method: 'ai',
    unique_students_tested: 15,
    answered_students: 13,
    unanswered_students: 2,
    first_attempt: {
      correct_students: 7,
      incorrect_students: 5,
      partially_correct_students: 1,
      ungraded_students: 0,
      accuracy: 0.5385,
    },
    retry: { students_retried: 3, students_correct_after_retry: 2 },
  },
  {
    question_id: 'question_005',
    question_version: 1,
    question_text: 'Does the series of 1/n² converge? Name the test you used.',
    topic_id: 'topic_series',
    source: { type: 'ai_generated', material_id: null, title: null },
    grading_method: 'ai',
    unique_students_tested: 4,
    answered_students: 0,
    unanswered_students: 4,
    first_attempt: {
      correct_students: 0,
      incorrect_students: 0,
      partially_correct_students: 0,
      ungraded_students: 0,
      accuracy: null,
    },
    retry: { students_retried: 0, students_correct_after_retry: 0 },
  },
]

export const mockInsights: Insights = {
  status: 'ready',
  generated_at: '2026-11-28T12:00:00Z',
  evidence_updated_at: '2026-11-28T11:55:00Z',
  summary:
    'Students show stronger understanding of limits than derivatives. Reviewing when to apply the chain rule may help.',
  topics_needing_attention: [
    {
      topic_id: 'topic_derivatives',
      topic_name: 'Derivatives',
      observation:
        'Many students ask when to apply the chain rule, and first-attempt test accuracy is lower than for limits.',
      suggested_action:
        'Explain how to recognize a composite function, followed by a guided practice question.',
      evidence: {
        question_cluster_ids: ['cluster_001'],
        cluster_question_count: 42,
        cluster_unique_students: 19,
        graded_first_answers: 54,
        first_attempt_accuracy: 0.5556,
        unique_students_tested: 30,
      },
    },
  ],
  topics_with_stronger_understanding: [
    {
      topic_id: 'topic_limits',
      topic_name: 'Limits',
      observation: 'Limits had higher first-attempt accuracy among the topics tested in this period.',
      evidence: {
        graded_first_answers: 36,
        first_attempt_accuracy: 0.6667,
        unique_students_tested: 25,
      },
    },
  ],
  limitations: [
    'Results represent participating students.',
    'Different question difficulty can affect comparisons between topics.',
    'These signals do not directly measure teaching quality.',
  ],
}

/**
 * Aggregate test results for an arbitrary period (a single week, or the
 * period before the selected one), varied deterministically by start date.
 */
export function buildMockTests(from: Date, to: Date, salt = 0): Tests {
  const random = seeded(from.getFullYear() * 400 + from.getMonth() * 31 + from.getDate() + 7 + salt)
  const days = Math.max(1, Math.round((to.getTime() - from.getTime()) / 86_400_000))
  const presented = Math.round(days * (2.6 + random()))
  const answered = Math.round(presented * (0.85 + random() * 0.1))
  const accuracy = 0.45 + random() * 0.42
  const correct = Math.round(answered * accuracy)
  const partial = Math.round((answered - correct) * 0.2)
  const summary = {
    unique_students_tested: Math.min(45, Math.round(presented * 0.6)),
    presented_count: presented,
    answered_count: answered,
    unanswered_count: presented - answered,
    first_attempt: {
      correct_count: correct,
      incorrect_count: answered - correct - partial,
      partially_correct_count: partial,
      ungraded_count: 0,
      accuracy: answered > 0 ? correct / answered : null,
    },
  }
  return { summary, by_topic: [] }
}

/** Small deterministic pseudo-random generator so mock charts stay stable. */
function seeded(seed: number): () => number {
  let state = seed
  return () => {
    state = (state * 1664525 + 1013904223) % 4294967296
    return state / 4294967296
  }
}

/**
 * Builds an activity series with one bucket per local day or week (weeks start
 * on Monday) that intersects the period, including quiet weekends.
 */
export function buildMockActivity(
  from: Date,
  to: Date,
  bucket: Activity['bucket'],
  timezone: string,
  salt = 0,
): Activity {
  const random = seeded(from.getFullYear() * 400 + from.getMonth() * 31 + from.getDate() + salt)
  const days: ActivityBucket[] = []
  for (let day = new Date(from); day < to; day.setDate(day.getDate() + 1)) {
    const weekend = day.getDay() === 0 || day.getDay() === 6
    const base = weekend ? 4 : 14
    const students = Math.round(base + random() * (weekend ? 6 : 12))
    days.push({
      date: localDate(day),
      active_students: students,
      active_chats: Math.round(students * (1.3 + random() * 0.5)),
      student_prompt_count: Math.round(students * (0.9 + random() * 0.6)),
    })
  }

  const series = bucket === 'day' ? days : groupByWeek(days)
  const promptTotal = days.reduce((sum, item) => sum + item.student_prompt_count, 0)
  const peakStudents = Math.max(0, ...days.map((item) => item.active_students))

  return {
    timezone,
    bucket,
    summary: {
      // Distinct counts over the whole period are not sums of daily counts.
      active_students: Math.min(45, Math.round(peakStudents * 2.2)),
      active_chats: Math.round(peakStudents * 4.8),
      student_prompt_count: promptTotal,
    },
    series,
  }
}

function groupByWeek(days: ActivityBucket[]): ActivityBucket[] {
  const weeks = new Map<string, ActivityBucket>()
  for (const day of days) {
    const date = new Date(`${day.date}T00:00:00`)
    const mondayOffset = (date.getDay() + 6) % 7
    date.setDate(date.getDate() - mondayOffset)
    const key = localDate(date)
    const week = weeks.get(key) ?? {
      date: key,
      active_students: 0,
      active_chats: 0,
      student_prompt_count: 0,
    }
    week.active_students = Math.max(week.active_students, Math.round(day.active_students * 1.8))
    week.active_chats += Math.round(day.active_chats * 0.6)
    week.student_prompt_count += day.student_prompt_count
    weeks.set(key, week)
  }
  return [...weeks.values()]
}

function localDate(date: Date): string {
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${date.getFullYear()}-${month}-${day}`
}
