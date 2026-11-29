export function appendHint(draft: string, context: string): string {
  if (draft.includes(context)) return draft
  return draft.trimEnd() ? `${draft.trimEnd()}\n\n${context}` : context
}

export class HintPromotion {
  private generation = 0

  invalidate(): void {
    this.generation += 1
  }

  async apply(loadContext: () => Promise<string | null>, updateDraft: (update: (draft: string) => string) => void): Promise<boolean> {
    const generation = this.generation
    const context = await loadContext()
    if (!context || generation !== this.generation) return false
    updateDraft(draft => appendHint(draft, context))
    return true
  }
}
