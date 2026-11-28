import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { Project } from '../api/types'

export function useProjects() {
  const [projects, setProjects] = useState<Project[]>([])
  const [projectError, setProjectError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    let refreshing = false
    async function refresh() {
      if (refreshing) return
      refreshing = true
      try {
        const rows = await api.request<Project[]>('/remote-connect/projects', { signal: controller.signal })
        if (!controller.signal.aborted) { setProjects(rows); setProjectError('') }
      } catch {
        if (!controller.signal.aborted) setProjectError('Could not refresh project connections. Check the backend.')
      } finally {
        refreshing = false
      }
    }
    void refresh()
    const timer = window.setInterval(() => { if (!document.hidden) void refresh() }, 4000)
    return () => { controller.abort(); window.clearInterval(timer) }
  }, [])

  return { projects, projectError }
}
