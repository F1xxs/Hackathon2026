import type { PublicQuestion } from './tutor/types'

export type Subject = {
  id: string
  title: string
  description: string
  icon: 'leaf' | 'calculator' | 'globe' | 'book'
  joinCode?: string
}

export const activities = [
  { id: 'test', title: 'Create a test', description: 'Check your understanding.', icon: 'test', question: 'Which material should your test cover?', request: 'Create a test' },
  { id: 'flashcards', title: 'Make flashcards', description: 'Revise the key ideas.', icon: 'layers', question: 'Which material should the flashcards cover?', request: 'Make flashcards' },
  { id: 'summary', title: 'Create a summary', description: 'Get a clear overview.', icon: 'bookActivity', question: 'Which material would you like to summarise?', request: 'Create a summary' },
] as const

export type Activity = (typeof activities)[number]
export type Message = { id: string; localKey?: string; entering?: boolean; role: 'user' | 'assistant'; text: string; time: number; test?: PublicQuestion | null }
export type Chat = { id: string; subjectId: string; title: string; draft: string; messages: Message[]; saved?: boolean; connectionId?: string | null }
