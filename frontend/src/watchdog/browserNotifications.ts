import type { TutorHint } from './types'

export class HintNotifications {
  private notifications = new Map<string, { path: string; notification: Notification }>()

  show(hint: TutorHint): void {
    if (document.visibilityState !== 'hidden' || !('Notification' in window) || Notification.permission !== 'granted') return
    this.close(hint.hint_id)
    for (const [id, item] of this.notifications) {
      if (item.path === hint.path) this.close(id)
    }
    try {
      const notification = new Notification(`Check ${hint.path}`, {
        body: hint.message, tag: `project-hint:${hint.project_id}:${hint.path}`,
      })
      notification.onclick = () => { window.focus(); notification.close() }
      this.notifications.set(hint.hint_id, { path: hint.path, notification })
    } catch {
      // Some browsers expose Notification but only support service-worker notifications.
    }
  }

  close(hintId: string): void {
    this.notifications.get(hintId)?.notification.close()
    this.notifications.delete(hintId)
  }

  closeAll(): void {
    for (const id of this.notifications.keys()) this.close(id)
  }
}
