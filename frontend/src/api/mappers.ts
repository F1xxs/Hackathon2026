import type { ApiChat, ApiMessage, ApiSubject } from './types'
import type { Chat, Message, Subject } from '../study-data'

export const asMessage = (row: ApiMessage): Message => ({
  id: row.id, role: row.role, text: row.content, time: Date.parse(row.created_at), test: row.test,
  referencesTestId: row.references_test_id,
})

export const asChat = (row: ApiChat): Chat => ({
  id: row.id, subjectId: row.subject_id, title: row.title, connectionId: row.connection_id, draft: '', messages: [],
})

export const asSubject = (row: ApiSubject): Subject => ({
  id: row.id, title: row.name, description: `With ${row.teacher.display_name}`, icon: 'book',
})
