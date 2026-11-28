// Pace of the letter wave; same as tutor replies in the chat (App.tsx).
const MIN_CHARS_PER_SEC = 135
const MAX_MS = 1870
export const WAVE_LETTER_MS = 560 // one letter's rise-and-settle, matches statistics.css

/** Delay between consecutive letters: steady for short text, faster for long text. */
export function waveStep(length: number): number {
  return Math.min(1000 / MIN_CHARS_PER_SEC, MAX_MS / Math.max(1, length))
}

/** How long the wave for `text` takes, so later content can wait for it. */
export function waveDuration(text: string): number {
  return Math.round(text.length * waveStep(text.length) + WAVE_LETTER_MS)
}
