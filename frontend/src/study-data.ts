import type { PublicQuestion } from './tutor/types'

export type Subject = {
  id: string
  title: string
  description: string
  icon: 'leaf' | 'calculator' | 'globe' | 'book'
  joinCode?: string
}

export const activities = [
  { id: 'test', title: 'Create a test', description: 'Check your understanding.', icon: 'test', question: 'What should your test cover?', request: 'Create a test', placeholder: 'e.g. questions about MQTT QoS levels', action: 'Create test' },
  { id: 'flashcards', title: 'Make flashcards', description: 'Revise the key ideas.', icon: 'layers', question: 'What should the flashcards cover?', request: 'Make flashcards', placeholder: 'e.g. key terms about MQTT topics', action: 'Make flashcards' },
  { id: 'summary', title: 'Create a summary', description: 'Get a clear overview.', icon: 'bookActivity', question: 'What would you like summarised?', request: 'Create a summary', placeholder: 'e.g. how an MQTT broker routes messages', action: 'Create summary' },
] as const

export type Activity = (typeof activities)[number]
export type Message = { id: string; localKey?: string; entering?: boolean; role: 'user' | 'assistant'; text: string; time: number; test?: PublicQuestion | null; referencesTestId?: string | null }
export type Chat = { id: string; subjectId: string; title: string; draft: string; messages: Message[]; saved?: boolean; connectionId?: string | null }
