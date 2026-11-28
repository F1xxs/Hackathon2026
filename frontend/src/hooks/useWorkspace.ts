import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client'
import { asChat, asMessage, asSubject } from '../api/mappers'
import type { ApiChat, ApiMessage, ApiSubject } from '../api/types'
import type { Chat, Subject } from '../study-data'
import { useChatActions } from './useChatActions'
import { useProjects } from './useProjects'

export function useWorkspace(chatId: string | undefined, role: 'student' | 'teacher', csrfToken: string, route: string) {
  const [subjects, setSubjects] = useState<Subject[]>([])
  const [chats, setChats] = useState<Chat[]>([])
  const [loading, setLoading] = useState(true)
  const [loadedChatId, setLoadedChatId] = useState<string | null>(null)
  const [workspaceError, setWorkspaceError] = useState('')
  const [historyError, setHistoryError] = useState<{ chatId: string; message: string } | null>(null)
  const actions = useChatActions(chatId ?? route, csrfToken, setChats)
  const projects = useProjects()

  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      const rows = await api.all<ApiSubject>('/subjects', controller.signal)
      const conversations = await Promise.all(rows.map(subject => api.all<ApiChat>(`/subjects/${encodeURIComponent(subject.id)}/chats`, controller.signal)))
      if (controller.signal.aborted) return
      setSubjects(rows.map(asSubject))
      setChats(conversations.flat().map(asChat))
    }
    load().catch(cause => { if (!controller.signal.aborted) setWorkspaceError(cause instanceof Error ? cause.message : 'Could not load your workspace.') })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [role])

  const receiveMessages = useCallback((id: string, rows: ApiMessage[]) => {
    setHistoryError(current => current?.chatId === id ? null : current)
    setChats(current => current.map(chat => chat.id === id ? {
      ...chat, messages: [...rows.map(row => ({ ...chat.messages.find(message => message.id === row.id), ...asMessage(row) })), ...chat.messages.filter(message => !rows.some(row => row.id === message.id))],
    } : chat))
  }, [])

  useEffect(() => {
    if (!chatId || loading || actions.waitingChatId === chatId) return
    const controller = new AbortController()
    api.all<ApiMessage>(`/chats/${encodeURIComponent(chatId)}/messages`, controller.signal)
      .then(rows => { if (!controller.signal.aborted) receiveMessages(chatId, rows) })
      .catch(cause => { if (!controller.signal.aborted) setHistoryError({ chatId, message: cause instanceof Error ? cause.message : 'Could not load messages.' }) })
      .finally(() => { if (!controller.signal.aborted) setLoadedChatId(chatId) })
    return () => controller.abort()
  }, [chatId, loading, receiveMessages, actions.waitingChatId])

  function reloadMessages(id: string) {
    void api.all<ApiMessage>(`/chats/${encodeURIComponent(id)}/messages`).then(rows => receiveMessages(id, rows)).catch(cause => setHistoryError({ chatId: id, message: cause instanceof Error ? cause.message : 'Could not refresh messages.' }))
  }

  const error = actions.error || (historyError?.chatId === chatId ? historyError?.message : '') || workspaceError
  return { reloadMessages, subjects, setSubjects, chats, setChats, loading, messagesLoading: !!chatId && loadedChatId !== chatId && !chats.find(chat => chat.id === chatId)?.messages.length, ...projects, ...actions, error }
}
