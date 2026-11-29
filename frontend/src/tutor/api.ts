// Student-facing tutor conversation API: chats, messages, practice tests and
// attempts. Student-only on the backend (require_role 'student' on every
// chat/test/attempt route); subject must be one the signed-in student is
// enrolled in.
//
// Idempotency: send_message / request_test / submit_attempt each take a
// client-generated id. Retrying the exact same call with the same id is
// always safe (replays the already-completed result instead of duplicating
// it) — generate one id per logical action and reuse it across retries of
// that same action, not a fresh one each time.

import { apiRequest, newClientId } from '../api/client'
import type {
  AnswerInput,
  Attempt,
  Chat,
  Message,
  Page,
  PublicQuestion,
  SourcePreference,
  TestDetail,
  TutorResponse,
} from './types'

export { newClientId }

export function createChat(subjectId: string, title: string, csrfToken: string, signal?: AbortSignal): Promise<Chat> {
  return apiRequest<Chat>(`/api/subjects/${encodeURIComponent(subjectId)}/chats`, {
    method: 'POST',
    body: { title },
    csrfToken,
    signal,
  })
}

export async function listChats(subjectId: string, signal?: AbortSignal): Promise<Chat[]> {
  const chats: Chat[] = []
  let cursor: string | null = null
  do {
    const search = new URLSearchParams({ limit: '100' })
    if (cursor) search.set('cursor', cursor)
    const page = await apiRequest<Page<Chat>>(
      `/api/subjects/${encodeURIComponent(subjectId)}/chats?${search}`,
      { signal },
    )
    chats.push(...page.items)
    cursor = page.next_cursor
  } while (cursor)
  return chats
}

export async function listMessages(chatId: string, signal?: AbortSignal): Promise<Message[]> {
  const messages: Message[] = []
  let cursor: string | null = null
  do {
    const search = new URLSearchParams({ limit: '100' })
    if (cursor) search.set('cursor', cursor)
    const page = await apiRequest<Page<Message>>(
      `/api/chats/${encodeURIComponent(chatId)}/messages?${search}`,
      { signal },
    )
    messages.push(...page.items)
    cursor = page.next_cursor
  } while (cursor)
  return messages
}

/**
 * Sends a student message and waits for the tutor's reply (this can take a
 * few seconds — it's a real LLM call plus RAG retrieval, not a quick echo).
 * Pass the same clientMessageId again to safely retry a dropped request.
 */
export function sendMessage(
  chatId: string,
  content: string,
  clientMessageId: string,
  csrfToken: string,
  signal?: AbortSignal,
): Promise<TutorResponse> {
  return apiRequest<TutorResponse>(`/api/chats/${encodeURIComponent(chatId)}/messages`, {
    method: 'POST',
    body: { content, client_message_id: clientMessageId },
    csrfToken,
    signal,
  })
}

export interface RequestTestOptions {
  clientRequestId: string
  topicId?: string | null
  sourcePreference?: SourcePreference
  /** What the student wants practised, e.g. "questions about MQTT QoS". */
  request?: string
}

/** Asks the tutor for a practice question in this chat's subject. */
export function requestTest(
  chatId: string,
  options: RequestTestOptions,
  csrfToken: string,
  signal?: AbortSignal,
): Promise<PublicQuestion> {
  return apiRequest<PublicQuestion>(`/api/chats/${encodeURIComponent(chatId)}/tests`, {
    method: 'POST',
    body: {
      client_request_id: options.clientRequestId,
      topic_id: options.topicId ?? null,
      source_preference: options.sourcePreference ?? 'auto',
      ...(options.request ? { request: options.request } : {}),
    },
    csrfToken,
    signal,
  })
}

export function getTest(chatId: string, testId: string, signal?: AbortSignal): Promise<TestDetail> {
  return apiRequest<TestDetail>(
    `/api/chats/${encodeURIComponent(chatId)}/tests/${encodeURIComponent(testId)}`,
    { signal },
  )
}

/**
 * Submits an answer. `grading_status` may come back 'pending' (free-text
 * answers are graded by the LLM, which can lag slightly) — poll getTest
 * until it settles to 'completed' or 'failed'.
 */
export function submitAttempt(
  chatId: string,
  testId: string,
  clientAttemptId: string,
  answer: AnswerInput,
  csrfToken: string,
  signal?: AbortSignal,
): Promise<Attempt> {
  return apiRequest<Attempt>(`/api/chats/${encodeURIComponent(chatId)}/tests/${encodeURIComponent(testId)}/attempts`, {
    method: 'POST',
    body: {
      client_attempt_id: clientAttemptId,
      answer: 'selectedOptionId' in answer
        ? { selected_option_id: answer.selectedOptionId }
        : { text: answer.text },
    },
    csrfToken,
    signal,
  })
}

/**
 * Asks the tutor to explain why a graded attempt was marked right/wrong,
 * posting the explanation into the chat. Returns the new assistant message,
 * or null if the tutor couldn't produce one (rare; the attempt's own result
 * is unaffected either way).
 */
export function explainAttempt(
  chatId: string,
  testId: string,
  attemptId: string,
  csrfToken: string,
  signal?: AbortSignal,
): Promise<Message | null> {
  return apiRequest<Message | null>(
    `/api/chats/${encodeURIComponent(chatId)}/tests/${encodeURIComponent(testId)}/attempts/${encodeURIComponent(attemptId)}/explain`,
    { method: 'POST', csrfToken, signal },
  )
}
