import { useEffect, useState } from 'react'
import { readHintStream } from './hintStream'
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
    let active = true
    const controller = new AbortController()
    console.info('[watchdog hints] opening stream project=%s', projectId)
    void getWatchdogSettings(projectId, controller.signal)
      .then(settings => {
        if (active) setValue(current => current.projectId === projectId ? { ...current, settings, error: '' } : { projectId, state: emptyHints(), settings, error: '' })
      })
      .catch(cause => {
        console.error('[watchdog hints] settings request failed project=%s', projectId, cause)
        if (active && !controller.signal.aborted) setValue(current => ({
          projectId, state: current.projectId === projectId ? current.state : emptyHints(), settings: current.projectId === projectId ? current.settings : null,
          error: cause instanceof Error ? cause.message : 'Could not load watchdog settings.',
        }))
      })
    const receive = (type: string, data: string) => {
      if (!active) return
      try {
        const update = parseHintEvent(type, data)
        console.info('[watchdog hints] received event type=%s project=%s items=%s', update.type, projectId, update.type === 'snapshot' ? update.items.length : undefined)
        if (update.type === 'snapshot') notifications.closeAll()
        if (update.type === 'tutor_hint' && update.project_id === projectId) notifications.show(update)
        if (update.type === 'clear_hint' && update.project_id === projectId) notifications.close(update.hint_id)
        setValue(current => {
          const state = current.projectId === projectId ? current.state : emptyHints()
          return { projectId, state: updateHints(state, update, projectId), settings: current.projectId === projectId ? current.settings : null, error: '' }
        })
      } catch (cause) {
        console.error('[watchdog hints] could not parse event type=%s project=%s', type, projectId, cause)
        setValue(current => ({
          projectId, state: current.projectId === projectId ? current.state : emptyHints(), settings: current.projectId === projectId ? current.settings : null,
          error: cause instanceof Error ? cause.message : 'Live project hints could not be read.',
        }))
      }
    }
    // Reconnects on drop/error, same as a native EventSource would.
    async function connect(): Promise<void> {
      while (active) {
        try {
          await readHintStream(`${hintPath(projectId)}/events`, receive, controller.signal)
          if (!active) return
          throw new Error('Hint stream closed')
        } catch (cause) {
          if (!active || controller.signal.aborted) return
          console.warn('[watchdog hints] stream error project=%s', projectId, cause)
          if (active) setValue(current => ({
            projectId, state: current.projectId === projectId ? current.state : emptyHints(), settings: current.projectId === projectId ? current.settings : null,
            error: 'Live project hints are reconnecting.',
          }))
        }
        if (!active) return
        await new Promise(resolve => setTimeout(resolve, 2000))
      }
    }
    void connect()
    return () => {
      active = false
      controller.abort()
      notifications.closeAll()
      console.info('[watchdog hints] closing stream project=%s', projectId)
    }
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
      console.error('[watchdog hints] dismiss failed project=%s hint_id=%s', projectId, hintId, cause)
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
      console.error('[watchdog hints] promotion failed project=%s hint_id=%s', projectId, hintId, cause)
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
      console.error('[watchdog hints] settings update failed project=%s', projectId, cause)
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
