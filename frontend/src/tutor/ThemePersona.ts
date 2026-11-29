const YODA_SWITCH_THRESHOLD = 20

/** This state lives only in the current page; a full reload starts over. */
export class ThemePersona {
  private switches = 0

  switchedTheme() {
    this.switches = Math.min(this.switches + 1, YODA_SWITCH_THRESHOLD)
  }

  interrupt() {
    if (this.switches < YODA_SWITCH_THRESHOLD) this.switches = 0
  }

  requestFields(): { tutor_persona?: 'yoda' } {
    return this.switches === YODA_SWITCH_THRESHOLD ? { tutor_persona: 'yoda' } : {}
  }
}

export const themePersona = new ThemePersona()
