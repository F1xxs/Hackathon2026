// Sample subjects for a teacher who manages several of them. Mathematics uses
// the detailed data from mockData.ts; the others are built from short lists.

import {
  mockClusters,
  mockInsights,
  mockTestQuestions,
  mockTests,
  mockTopics,
} from './mockData'
import type {
  Insights,
  QuestionCluster,
  QuestionStats,
  Subject,
  TestSummary,
  Tests,
  TopicTests,
  Topics,
} from './types'

export interface SubjectMock {
  topics: Topics
  clusters: QuestionCluster[]
  tests: Tests
  testQuestions: QuestionStats[]
  insights: Insights
}

const teacher = { id: 'teacher_001', display_name: 'Dr. Taylor' }

export const mockSubjects: Subject[] = [
  { id: 'sub_math', name: 'Mathematics', teacher },
  { id: 'sub_bio', name: 'Biology', teacher },
  { id: 'sub_history', name: 'World history', teacher },
]

interface SubjectDefinition {
  /** [topic id, name, prompts, students, presented tests, correct share] */
  topics: [string, string, number, number, number, number][]
  /** [topic index, paraphrased question, question count, students] */
  questions: [number, string, number, number][]
  summary: string
  attention: { topic: number; observation: string; action: string; clusters: number[] }
  stronger: { topic: number; observation: string }
}

const definitions: Record<string, SubjectDefinition> = {
  sub_bio: {
    topics: [
      ['topic_photosynthesis', 'Photosynthesis', 96, 27, 40, 0.52],
      ['topic_cells', 'Cell structure', 74, 24, 36, 0.78],
      ['topic_genetics', 'Genetics', 58, 19, 24, 0.63],
      ['topic_ecology', 'Ecology', 31, 12, 12, 0.71],
    ],
    questions: [
      [0, 'What is the difference between the light and dark reactions?', 31, 17],
      [0, 'Why do plants need both chlorophyll a and b?', 22, 13],
      [1, 'How do mitochondria and chloroplasts differ?', 19, 12],
      [2, 'How do I read a Punnett square?', 18, 11],
      [1, 'What does the endoplasmic reticulum do?', 14, 9],
      [3, 'What is the difference between a food chain and a food web?', 9, 7],
    ],
    summary:
      'Photosynthesis raises the most questions and has the lowest first-try accuracy. Cell structure looks well understood.',
    attention: {
      topic: 0,
      observation:
        'Many students mix up the light-dependent and light-independent reactions, and test accuracy is the lowest of all topics.',
      action: 'Compare both reaction stages side by side with their inputs and outputs.',
      clusters: [0, 1],
    },
    stronger: {
      topic: 1,
      observation: 'Cell structure had the highest first-try accuracy among tested topics.',
    },
  },
  sub_history: {
    topics: [
      ['topic_industrial', 'Industrial Revolution', 64, 22, 30, 0.7],
      ['topic_ww1', 'First World War', 52, 20, 28, 0.57],
      ['topic_revolutions', 'Age of revolutions', 37, 15, 18, 0.66],
    ],
    questions: [
      [1, 'What were the long-term causes of the First World War?', 26, 15],
      [0, 'Why did industrialisation start in Britain?', 21, 14],
      [1, 'How did the alliance system work?', 15, 10],
      [2, 'How did the French Revolution influence other countries?', 12, 8],
      [0, 'How did factory work change family life?', 8, 6],
    ],
    summary:
      'Students ask most often about the causes of the First World War, where test results are also weakest.',
    attention: {
      topic: 1,
      observation:
        'Students often confuse long-term causes with the immediate trigger of the war.',
      action: 'Sort causes on a timeline and separate long-term factors from the trigger event.',
      clusters: [0, 2],
    },
    stronger: {
      topic: 0,
      observation: 'The Industrial Revolution had the highest first-try accuracy in this period.',
    },
  },
}

export function getSubjectMock(subjectId: string): SubjectMock {
  const definition = definitions[subjectId]
  if (!definition) {
    return {
      topics: mockTopics,
      clusters: mockClusters,
      tests: mockTests,
      testQuestions: mockTestQuestions,
      insights: mockInsights,
    }
  }
  return buildSubjectMock(definition)
}

function buildSubjectMock(definition: SubjectDefinition): SubjectMock {
  const topicItems = definition.topics.map(([topic_id, name, prompt_count, unique_students]) => ({
    topic_id,
    name,
    prompt_count,
    unique_students,
  }))
  const classified = topicItems.reduce((sum, topic) => sum + topic.prompt_count, 0)
  const topics: Topics = {
    total_student_prompts: classified + 17,
    analyzed_student_prompts: classified + 12,
    pending_student_prompts: 5,
    unclassified_student_prompts: 12,
    items: topicItems,
  }

  const clusters = definition.questions.map(([topicIndex, question, count, students], index) => ({
    cluster_id: `cluster_${String(index + 1).padStart(3, '0')}`,
    topic_id: definition.topics[topicIndex][0],
    topic_name: definition.topics[topicIndex][1],
    representative_question: question,
    question_count: count,
    unique_students: students,
  }))

  const byTopic: TopicTests[] = definition.topics.map(
    ([topic_id, topic_name, , students, presented, share]) => ({
      topic_id,
      topic_name,
      ...testSummary(presented, share, Math.min(students, presented)),
    }),
  )
  const presented = byTopic.reduce((sum, topic) => sum + topic.presented_count, 0)
  const correct = byTopic.reduce((sum, topic) => sum + topic.first_attempt.correct_count, 0)
  const answered = byTopic.reduce((sum, topic) => sum + topic.answered_count, 0)
  const tests: Tests = {
    summary: {
      ...testSummary(presented, answered > 0 ? correct / answered : 0, 0),
      unique_students_tested: Math.max(...byTopic.map((topic) => topic.unique_students_tested)) + 4,
    },
    by_topic: byTopic,
  }

  const testQuestions: QuestionStats[] = byTopic.map((topic, index) => ({
    question_id: `question_${String(index + 1).padStart(3, '0')}`,
    question_version: 1,
    question_text: `${definition.questions.find(([topicIndex]) => topicIndex === index)?.[1] ?? topic.topic_name} Explain briefly.`,
    topic_id: topic.topic_id,
    source:
      index % 2 === 0
        ? { type: 'course_material', material_id: `material_00${index + 1}`, title: `Week ${index + 2} reading` }
        : { type: 'ai_generated', material_id: null, title: null },
    grading_method: index % 2 === 0 ? 'answer_key' : 'ai',
    unique_students_tested: topic.unique_students_tested,
    answered_students: topic.answered_count,
    unanswered_students: topic.unanswered_count,
    first_attempt: {
      correct_students: topic.first_attempt.correct_count,
      incorrect_students: topic.first_attempt.incorrect_count,
      partially_correct_students: topic.first_attempt.partially_correct_count,
      ungraded_students: 0,
      accuracy: topic.first_attempt.accuracy,
    },
    retry: { students_retried: 3, students_correct_after_retry: 2 },
  }))

  const attentionTopic = byTopic[definition.attention.topic]
  const strongerTopic = byTopic[definition.stronger.topic]
  const attentionClusters = definition.attention.clusters.map((index) => clusters[index])
  const insights: Insights = {
    status: 'ready',
    generated_at: '2026-11-28T12:00:00Z',
    evidence_updated_at: '2026-11-28T11:55:00Z',
    summary: definition.summary,
    topics_needing_attention: [
      {
        topic_id: attentionTopic.topic_id,
        topic_name: attentionTopic.topic_name,
        observation: definition.attention.observation,
        suggested_action: definition.attention.action,
        evidence: {
          question_cluster_ids: attentionClusters.map((cluster) => cluster.cluster_id),
          cluster_question_count: attentionClusters.reduce((sum, c) => sum + c.question_count, 0),
          cluster_unique_students: Math.max(...attentionClusters.map((c) => c.unique_students)),
          graded_first_answers: attentionTopic.answered_count,
          first_attempt_accuracy: attentionTopic.first_attempt.accuracy,
          unique_students_tested: attentionTopic.unique_students_tested,
        },
      },
    ],
    topics_with_stronger_understanding: [
      {
        topic_id: strongerTopic.topic_id,
        topic_name: strongerTopic.topic_name,
        observation: definition.stronger.observation,
        evidence: {
          graded_first_answers: strongerTopic.answered_count,
          first_attempt_accuracy: strongerTopic.first_attempt.accuracy,
          unique_students_tested: strongerTopic.unique_students_tested,
        },
      },
    ],
    limitations: mockInsights.limitations,
  }

  return { topics, clusters, tests, testQuestions, insights }
}

function testSummary(presented: number, share: number, students: number): TestSummary {
  const answered = Math.round(presented * 0.9)
  const correct = Math.round(answered * share)
  const partial = Math.round((answered - correct) * 0.15)
  return {
    unique_students_tested: students,
    presented_count: presented,
    answered_count: answered,
    unanswered_count: presented - answered,
    first_attempt: {
      correct_count: correct,
      incorrect_count: answered - correct - partial,
      partially_correct_count: partial,
      ungraded_count: 0,
      accuracy: answered > 0 ? Math.round((correct / answered) * 10_000) / 10_000 : null,
    },
  }
}
