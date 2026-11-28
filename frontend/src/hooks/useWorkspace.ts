import { useEffect, useRef, useState } from 'react'
import { api } from '../api/client'
import type { ApiChat, ApiMessage, ApiSubject, Project, TutorResponse } from '../api/types'
import type { Chat, Message, Subject } from '../study-data'

const asMessage = (row: ApiMessage): Message => ({ id: row.id, role: row.role, text: row.content, time: Date.parse(row.created_at) })
const asChat = (row: ApiChat): Chat => ({ id: row.id, subjectId: row.subject_id, title: row.title, connectionId: row.connection_id, draft: '', messages: [] })

export function useWorkspace(chatId?: string) {
  const [subjects, setSubjects] = useState<Subject[]>([])
  const [chats, setChats] = useState<Chat[]>([])
  const [projects, setProjects] = useState<Project[]>([])
  const [loading, setLoading] = useState(true)
  const [loadedChatId, setLoadedChatId] = useState<string | null>(null)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [projectError, setProjectError] = useState('')
  const retry = useRef<{ chatId: string; content: string; id: string } | null>(null)
  const sending = useRef(false)

  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      const rows = await api.all<ApiSubject>('/subjects', controller.signal)
      const conversations = await Promise.all(rows.map(subject => api.all<ApiChat>(`/subjects/${encodeURIComponent(subject.id)}/chats`, controller.signal)))
      setSubjects(rows.map(row => ({ id: row.id, title: row.name, description: `With ${row.teacher.display_name}`, icon: 'book', materialCount: 0, materials: [] })))
      setChats(conversations.flat().map(asChat))
    }
    load().catch(cause => { if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : 'Could not load your workspace.') })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    async function refresh() {
      try {
        const rows = await api.request<Project[]>('/remote-connect/projects', { signal: controller.signal })
        if (!controller.signal.aborted) { setProjects(rows); setProjectError('') }
      } catch {
        if (!controller.signal.aborted) setProjectError('Could not refresh project connections. Check the backend.')
      }
    }
    void refresh()
    const timer = window.setInterval(() => { if (!document.hidden) void refresh() }, 4000)
    return () => { controller.abort(); window.clearInterval(timer) }
  }, [])

  useEffect(() => {
    if (!chatId || loading) return
    const controller = new AbortController()
    api.all<ApiMessage>(`/chats/${encodeURIComponent(chatId)}/messages`, controller.signal).then(rows => {
      setChats(current => current.map(chat => chat.id === chatId ? {
        ...chat, messages: [...rows.map(asMessage), ...chat.messages.filter(message => !rows.some(row => row.id === message.id))],
      } : chat))
    }).catch(cause => { if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : 'Could not load messages.') })
      .finally(() => { if (!controller.signal.aborted) setLoadedChatId(chatId) })
    return () => controller.abort()
  }, [chatId, loading])

  async function send(subject: Subject, content: string, connectionId: string, activeChat?: Chat): Promise<boolean> {
    if (sending.current) return false
    sending.current = true
    setPending(true)
    setError('')
    try {
      let target = activeChat
      if (!target) {
        const row = await api.request<ApiChat>(`/subjects/${encodeURIComponent(subject.id)}/chats`, {
          method: 'POST', body: { title: content.slice(0, 100), connection_id: connectionId || null },
        })
        target = asChat(row)
        setChats(current => [...current, target!])
        window.location.hash = `/chat/${row.id}`
      }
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
      setError(cause instanceof Error ? cause.message : 'Could not send your message.')
      return false
    } finally {
      sending.current = false
      setPending(false)
    }
  }

  return { subjects, chats, setChats, projects, loading, messagesLoading: !!chatId && loadedChatId !== chatId, pending, error, projectError, send }
}
