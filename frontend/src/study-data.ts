import type { PublicQuestion } from './tutor/types'

export type Subject = {
  id: string
  title: string
  description: string
  icon: 'leaf' | 'calculator' | 'globe' | 'book'
}

export const activities = [
  { id: 'test', title: 'Create a test', description: 'Check your understanding.', icon: 'test', request: 'Create a test' },
  { id: 'flashcards', title: 'Make flashcards', description: 'Revise the key ideas.', icon: 'layers', request: 'Make flashcards' },
  { id: 'summary', title: 'Create a summary', description: 'Get a clear overview.', icon: 'bookActivity', request: 'Create a summary' },
] as const

export type Message = { id: string; role: 'user' | 'assistant'; text: string; time: number; test?: PublicQuestion | null }
export type Chat = { id: string; subjectId: string; title: string; draft: string; messages: Message[]; saved?: boolean; connectionId?: string | null }
