import { useEffect, useState } from 'react'
import { waveDuration, waveStep } from '../wave'

/**
 * Text that enters as a letter wave (each letter rises, overshoots a little and
 * settles), then becomes plain text. Screen readers get the whole text at once.
 */
export function WaveText({ text, animate }: { text: string; animate: boolean }) {
  const [playing, setPlaying] = useState(
    () => animate && !window.matchMedia('(prefers-reduced-motion: reduce)').matches,
  )

  useEffect(() => {
    if (!playing) return
    const timer = window.setTimeout(() => setPlaying(false), waveDuration(text))
    return () => window.clearTimeout(timer)
  }, [playing, text])

  if (!playing) return <>{text}</>

  const step = waveStep(text.length)
  const tokens = text.split(/(\s+)/).filter(Boolean)
  // Position of each token's first letter in the text, for its delay.
  const starts = tokens.map((_, i) => tokens.slice(0, i).join('').length)

  return (
    <>
      <span className="visually-hidden">{text}</span>
      <span aria-hidden="true">
        {tokens.map((token, tokenIndex) =>
          /^\s+$/.test(token) ? (
            token
          ) : (
            <span key={tokenIndex} className="stats-wave-word">
              {Array.from(token).map((char, charIndex) => (
                <span
                  key={charIndex}
                  className="stats-wave-char"
                  style={{ animationDelay: `${Math.round((starts[tokenIndex] + charIndex) * step)}ms` }}
                >
                  {char}
                </span>
              ))}
            </span>
          ),
        )}
      </span>
    </>
  )
}
