import { useRef, useState } from 'react'
import type { Dispatch, SetStateAction } from 'react'
import { api } from '../api/client'
import { asChat, asMessage } from '../api/mappers'
import type { ApiChat, ApiMessage, TutorResponse } from '../api/types'
import { requestTest } from '../tutor/api'
import type { Chat, Subject } from '../study-data'

const errorMessage = (cause: unknown, fallback: string) => cause instanceof Error ? cause.message : fallback

type ChatFailure = { scope: string; message: string }
type ChatAction = 'message' | 'test' | 'reconnect' | 'pin' | null

export function useChatActions(scope: string, csrfToken: string, setChats: Dispatch<SetStateAction<Chat[]>>) {
  const [action, setAction] = useState<ChatAction>(null)
  const [failure, setFailure] = useState<ChatFailure | null>(null)
  const busy = useRef(false)
  const retry = useRef<{ chatId: string; content: string; id: string } | null>(null)
  const testRetry = useRef<{ chatId: string; id: string } | null>(null)

  async function ensureChat(subject: Subject, title: string, connectionId: string, activeChat?: Chat): Promise<Chat> {
    if (activeChat) return activeChat
    const row = await api.request<ApiChat>(`/subjects/${encodeURIComponent(subject.id)}/chats`, {
      method: 'POST', body: { title, connection_id: connectionId || null },
    })
    const target = asChat(row)
    setChats(current => [...current, target])
    window.location.hash = `/chat/${row.id}`
    return target
  }

  async function send(subject: Subject, content: string, connectionId: string, activeChat?: Chat): Promise<boolean> {
    if (busy.current) return false
    busy.current = true
    setAction('message')
    setFailure(null)
    let targetId = activeChat?.id
    try {
      const target = await ensureChat(subject, content.slice(0, 100), connectionId, activeChat)
      targetId = target.id
      const id = retry.current?.chatId === target.id && retry.current.content === content ? retry.current.id : crypto.randomUUID()
      retry.current = { chatId: target.id, content, id }
      setChats(current => current.map(chat => chat.id === target.id ? { ...chat, draft: content } : chat))
      const response = await api.request<TutorResponse>(`/chats/${encodeURIComponent(target.id)}/messages`, {
        method: 'POST', body: { content, client_message_id: id },
      })
      const sent = [response.user_message, response.assistant_message].map(asMessage)
      setChats(current => current.map(chat => chat.id === target.id ? {
        ...chat, draft: '', messages: [...chat.messages.filter(message => !sent.some(item => item.id === message.id)), ...sent],
      } : chat))
      retry.current = null
      return true
    } catch (cause) {
      setFailure({ scope: targetId ?? scope, message: errorMessage(cause, 'Could not send your message.') })
      return false
    } finally {
      busy.current = false
      setAction(null)
    }
  }

  async function createTest(subject: Subject, connectionId: string, activeChat?: Chat) {
    if (busy.current) return
    busy.current = true
    setAction('test')
    setFailure(null)
    let targetId = activeChat?.id
    try {
      const target = await ensureChat(subject, 'Practice test', connectionId, activeChat)
      targetId = target.id
      const id = testRetry.current?.chatId === target.id ? testRetry.current.id : crypto.randomUUID()
      testRetry.current = { chatId: target.id, id }
      await requestTest(target.id, { clientRequestId: id }, csrfToken)
      const rows = await api.all<ApiMessage>(`/chats/${encodeURIComponent(target.id)}/messages`)
      setChats(current => current.map(chat => chat.id === target.id ? {
        ...chat, messages: rows.map(asMessage),
      } : chat))
      testRetry.current = null
    } catch (cause) {
      setFailure({ scope: targetId ?? scope, message: errorMessage(cause, 'Unable to create a practice test.') })
    } finally {
      busy.current = false
      setAction(null)
    }
  }

  async function reconnectProject(chat: Chat, connectionId: string): Promise<boolean> {
    if (busy.current) return false
    busy.current = true
    setAction('reconnect')
    setFailure(null)
    try {
      const row = await api.request<ApiChat>(`/chats/${encodeURIComponent(chat.id)}/project`, {
        method: 'PATCH', body: { connection_id: connectionId },
      })
      setChats(current => current.map(item => item.id === chat.id ? { ...item, connectionId: row.connection_id } : item))
      return true
    } catch (cause) {
      setFailure({ scope: chat.id, message: errorMessage(cause, 'Unable to reconnect this project.') })
      return false
    } finally {
      busy.current = false
      setAction(null)
    }
  }

  async function toggleSaved(subject: Subject, connectionId: string, activeChat?: Chat) {
    if (busy.current) return
    busy.current = true
    setAction('pin')
    setFailure(null)
    let targetId = activeChat?.id
    try {
      const target = await ensureChat(subject, `New ${subject.title} chat`, connectionId, activeChat)
      targetId = target.id
      setChats(current => current.map(chat => chat.id === target.id ? { ...chat, saved: !chat.saved } : chat))
    } catch (cause) {
      setFailure({ scope: targetId ?? scope, message: errorMessage(cause, 'Unable to pin this chat.') })
    } finally {
      busy.current = false
      setAction(null)
    }
  }

  return {
    send, createTest, reconnectProject, toggleSaved, pending: action !== null, creatingTest: action === 'test',
    error: failure?.scope === scope ? failure.message : '',
  }
}
