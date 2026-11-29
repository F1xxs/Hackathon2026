import { useRef, useState } from 'react'
import type { Dispatch, SetStateAction } from 'react'
import { api } from '../api/client'
import { asChat, asMessage } from '../api/mappers'
import type { ApiChat, ApiMessage, TutorResponse } from '../api/types'
import type { Chat, Message, Subject } from '../study-data'

const errorMessage = (cause: unknown, fallback: string) => cause instanceof Error ? cause.message : fallback

type ChatFailure = { scope: string; message: string }
type ChatAction = 'message' | 'project' | 'pin' | 'delete' | null

export function useChatActions(scope: string, setChats: Dispatch<SetStateAction<Chat[]>>) {
  const [loadingLabel, setLoadingLabel] = useState('Thinking')
  const [action, setAction] = useState<ChatAction>(null)
  const [waitingChatId, setWaitingChatId] = useState<string | null>(null)
  const [failure, setFailure] = useState<ChatFailure | null>(null)
  const [deletingChatId, setDeletingChatId] = useState<string | null>(null)
  const busy = useRef(false)
  const retry = useRef<{ chatId: string; content: string; id: string } | null>(null)

  async function ensureChat(subject: Subject, title: string, connectionId: string, activeChat?: Chat, draft = ''): Promise<Chat> {
    if (activeChat) return activeChat
    const row = await api.request<ApiChat>(`/subjects/${encodeURIComponent(subject.id)}/chats`, {
      method: 'POST', body: { title, connection_id: connectionId || null },
    })
    const target = { ...asChat(row), draft }
    setChats(current => [...current, target])
    window.location.hash = `/chat/${row.id}`
    return target
  }

  async function send(subject: Subject, content: string, connectionId: string, activeChat?: Chat): Promise<boolean> {
    if (busy.current) return false
    busy.current = true
    setAction('message')
    setLoadingLabel(/^(?:create|make|generate)\s+(?:a\s+)?(?:test|quiz)\b/i.test(content) ? 'Creating test' : /^make flashcards\b/i.test(content) ? 'Creating flashcards' : /^create a summary\b/i.test(content) ? 'Creating summary' : 'Thinking')
    setFailure(null)
    let targetId = activeChat?.id
    let localKey: string | undefined
    try {
      const target = await ensureChat(subject, content.slice(0, 100), connectionId, activeChat, content)
      targetId = target.id
      const previousIds = new Set(target.messages.map(message => message.id))
      const id = retry.current?.chatId === target.id && retry.current.content === content ? retry.current.id : crypto.randomUUID()
      retry.current = { chatId: target.id, content, id }
      localKey = crypto.randomUUID()
      const optimistic: Message = { id: localKey, localKey, entering: true, role: 'user', text: content, time: Date.now() }
      setChats(current => current.map(chat => chat.id === target.id ? { ...chat, draft: '', messages: [...chat.messages, optimistic] } : chat))
      setWaitingChatId(target.id)
      const response = await api.request<TutorResponse>(`/chats/${encodeURIComponent(target.id)}/messages`, {
        method: 'POST', body: { content, client_message_id: id },
      })
      const sent = [
        { ...asMessage(response.user_message), localKey, entering: true },
        { ...asMessage(response.assistant_message), entering: true },
      ]
      const rows = await api.all<ApiMessage>(`/chats/${encodeURIComponent(target.id)}/messages`).catch(() => null)
      setChats(current => current.map(chat => chat.id === target.id ? {
        ...chat,
        draft: '',
        messages: rows
          ? rows.map(row => {
              const sentMessage = sent.find(item => item.id === row.id)
              const existing = chat.messages.find(item => item.id === row.id)
              return { ...existing, ...asMessage(row), localKey: sentMessage?.localKey ?? existing?.localKey, entering: !previousIds.has(row.id) || existing?.entering }
            })
          : [...chat.messages.filter(message => message.localKey !== localKey && !sent.some(item => item.id === message.id)), ...sent],
      } : chat))
      retry.current = null
      return true
    } catch (cause) {
      if (targetId) setChats(current => current.map(chat => chat.id === targetId ? { ...chat, draft: content, messages: chat.messages.filter(message => !localKey || message.localKey !== localKey) } : chat))
      setFailure({ scope: targetId ?? scope, message: errorMessage(cause, 'Could not send your message.') })
      return false
    } finally {
      busy.current = false
      setWaitingChatId(null)
      setAction(null)
    }
  }

  async function updateProject(chat: Chat, connectionId: string | null): Promise<boolean> {
    if (busy.current) return false
    busy.current = true
    setAction('project')
    setFailure(null)
    try {
      const row = await api.request<ApiChat>(`/chats/${encodeURIComponent(chat.id)}/project`, {
        method: 'PATCH', body: { connection_id: connectionId },
      })
      setChats(current => current.map(item => item.id === chat.id ? { ...item, connectionId: row.connection_id } : item))
      return true
    } catch (cause) {
      setFailure({ scope: chat.id, message: errorMessage(cause, 'Unable to update this project.') })
      return false
    } finally {
      busy.current = false
      setAction(null)
    }
  }

  async function toggleSaved(subject: Subject, connectionId: string, activeChat?: Chat, draft = '') {
    if (busy.current) return
    busy.current = true
    setAction('pin')
    setFailure(null)
    let targetId = activeChat?.id
    try {
      const target = await ensureChat(subject, `New ${subject.title} chat`, connectionId, activeChat, draft)
      targetId = target.id
      setChats(current => current.map(chat => chat.id === target.id ? { ...chat, saved: !chat.saved } : chat))
    } catch (cause) {
      setFailure({ scope: targetId ?? scope, message: errorMessage(cause, 'Unable to pin this chat.') })
    } finally {
      busy.current = false
      setAction(null)
    }
  }

  async function deleteChat(chat: Chat) {
    if (busy.current) return false
    busy.current = true
    setAction('delete')
    setDeletingChatId(chat.id)
    try {
      await api.request(`/chats/${encodeURIComponent(chat.id)}`, { method: 'DELETE' })
      setChats(current => current.filter(item => item.id !== chat.id))
      if (window.location.hash === `#/chat/${chat.id}`) window.location.hash = `/subject/${chat.subjectId}`
      if (retry.current?.chatId === chat.id) retry.current = null
      return true
    } finally {
      busy.current = false
      setAction(null)
      setDeletingChatId(null)
    }
  }

  return {
    deleteChat, deletingChatId,
    send, updateProject, toggleSaved, waitingChatId, loadingLabel, pending: action !== null,
    updatingProject: action === 'project', error: failure?.scope === scope ? failure.message : '',
  }
}
