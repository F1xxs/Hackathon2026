import { useEffect, useState } from 'react'
import { dismissHint, getWatchdogSettings, hintPath, promoteHint, updateWatchdogSettings } from './api'
import { HintNotifications } from './browserNotifications'
import { emptyHints, parseHintEvent, updateHints } from './hintState'
import type { HintState } from './hintState'
import type { WatchdogSettings } from './types'

interface ProjectHints {
  projectId: string
  state: HintState
  settings: WatchdogSettings | null
  error: string
}

export function useTutorHints(projectId: string, csrfToken: string) {
  const [value, setValue] = useState<ProjectHints>({ projectId: '', state: emptyHints(), settings: null, error: '' })
  const [dismissing, setDismissing] = useState<string[]>([])
  const [promoting, setPromoting] = useState<string[]>([])

  useEffect(() => {
    if (!projectId) return
    const notifications = new HintNotifications()
    const stream = new EventSource(`${hintPath(projectId)}/events`)
    let active = true
    const controller = new AbortController()
    void getWatchdogSettings(projectId, controller.signal)
      .then(settings => {
        if (active) setValue(current => current.projectId === projectId ? { ...current, settings, error: '' } : { projectId, state: emptyHints(), settings, error: '' })
      })
      .catch(cause => {
        if (active && !controller.signal.aborted) setValue(current => ({
          projectId, state: current.projectId === projectId ? current.state : emptyHints(), settings: current.projectId === projectId ? current.settings : null,
          error: cause instanceof Error ? cause.message : 'Could not load watchdog settings.',
        }))
      })
    const receive = (event: MessageEvent<string>) => {
      if (!active) return
      try {
        const update = parseHintEvent(event.type, event.data)
        if (update.type === 'snapshot') notifications.closeAll()
        if (update.type === 'tutor_hint' && update.project_id === projectId) notifications.show(update)
        if (update.type === 'clear_hint' && update.project_id === projectId) notifications.close(update.hint_id)
        setValue(current => {
          const state = current.projectId === projectId ? current.state : emptyHints()
          return { projectId, state: updateHints(state, update, projectId), settings: current.projectId === projectId ? current.settings : null, error: '' }
        })
      } catch (cause) {
        setValue(current => ({
          projectId, state: current.projectId === projectId ? current.state : emptyHints(), settings: current.projectId === projectId ? current.settings : null,
          error: cause instanceof Error ? cause.message : 'Live project hints could not be read.',
        }))
      }
    }
    stream.addEventListener('snapshot', receive)
    stream.addEventListener('tutor_hint', receive)
    stream.addEventListener('clear_hint', receive)
    stream.onerror = () => {
      if (active) setValue(current => ({
        projectId, state: current.projectId === projectId ? current.state : emptyHints(), settings: current.projectId === projectId ? current.settings : null,
        error: 'Live project hints are reconnecting.',
      }))
    }
    return () => { active = false; controller.abort(); stream.close(); notifications.closeAll() }
  }, [projectId])

  async function dismiss(hintId: string) {
    if (dismissing.includes(hintId)) return
    setDismissing(current => [...current, hintId])
    try {
      await dismissHint(projectId, hintId, csrfToken)
      setValue(current => current.projectId === projectId ? {
        ...current, state: { ...current.state, items: current.state.items.filter(hint => hint.hint_id !== hintId) }, error: '',
      } : current)
    } catch (cause) {
      setValue(current => current.projectId === projectId ? {
        ...current, error: cause instanceof Error ? cause.message : 'Could not dismiss this hint.',
      } : current)
    } finally {
      setDismissing(current => current.filter(id => id !== hintId))
    }
  }

  async function promote(hintId: string): Promise<string | null> {
    if (promoting.includes(hintId)) return null
    setPromoting(current => [...current, hintId])
    try {
      const result = await promoteHint(projectId, hintId, csrfToken)
      return result.chat_context
    } catch (cause) {
      setValue(current => current.projectId === projectId ? {
        ...current, error: cause instanceof Error ? cause.message : 'Could not add this hint to the chat.',
      } : current)
      return null
    } finally {
      setPromoting(current => current.filter(id => id !== hintId))
    }
  }

  async function saveSettings(update: Partial<WatchdogSettings>): Promise<boolean> {
    try {
      const settings = await updateWatchdogSettings(projectId, update, csrfToken)
      setValue(current => current.projectId === projectId ? { ...current, settings, error: '' } : current)
      return true
    } catch (cause) {
      setValue(current => current.projectId === projectId ? {
        ...current, error: cause instanceof Error ? cause.message : 'Could not update watchdog settings.',
      } : current)
      return false
    }
  }

  return {
    hints: value.projectId === projectId ? value.state.items : [],
    settings: value.projectId === projectId ? value.settings : null,
    error: value.projectId === projectId ? value.error : '',
    dismiss, dismissing, promote, promoting, saveSettings,
  }
}
