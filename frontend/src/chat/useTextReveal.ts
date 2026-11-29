import { useEffect, useState } from 'react'

const WAVE_MIN_CHARS_PER_SEC = 135
const WAVE_MAX_MS = 1870 // long replies speed up to finish in about this time
const WAVE_LETTER_MS = 560 // one letter's rise-and-settle, matches markdown.css

/**
 * Plays the letter wave for a new reply, then returns to plain markdown so the
 * text reads and copies normally. The backend sends the whole reply at once.
 */
export function useTextReveal(length: number, animate: boolean): [number | undefined, boolean] {
  const [finished, setFinished] = useState(false)
  // A history refresh can mount the reply before the send response marks it new.
  const playing = animate && !finished && !window.matchMedia('(prefers-reduced-motion: reduce)').matches
  const msPerChar = Math.min(1000 / WAVE_MIN_CHARS_PER_SEC, WAVE_MAX_MS / Math.max(1, length))
  useEffect(() => {
    if (!playing) return
    const timer = window.setTimeout(() => setFinished(true), length * msPerChar + WAVE_LETTER_MS)
    return () => window.clearTimeout(timer)
  }, [playing, length, msPerChar])
  return [playing ? msPerChar : undefined, !playing]
}

