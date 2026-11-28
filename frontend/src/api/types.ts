import type { PublicQuestion } from '../tutor/types'
export type User = { id: string; email: string; display_name: string; role: 'student' | 'teacher' }
export type Session = { user: User; session: { csrf_token: string; expires_at: string } }
export type Project = { id: string; name: string; connected_at: string }
export type ApiSubject = { id: string; name: string; teacher: { display_name: string } }
export type ApiChat = { id: string; subject_id: string; title: string; created_at: string; connection_id: string | null }
export type ApiMessage = { id: string; role: 'user' | 'assistant'; content: string; created_at: string; test: PublicQuestion | null }
export type TutorResponse = { user_message: ApiMessage; assistant_message: ApiMessage }
export type Page<T> = { items: T[]; next_cursor: string | null }
