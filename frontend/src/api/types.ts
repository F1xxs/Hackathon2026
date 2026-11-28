export type { User, AuthSession as Session } from '../auth/api'
export type { Subject as ApiSubject } from '../subjects/types'
export type { Chat as ApiChat, Message as ApiMessage, TutorResponse, Page } from '../tutor/types'

export type Project = { id: string; name: string; connected_at: string; connected: boolean }
