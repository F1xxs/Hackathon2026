import { NGROK_BYPASS_HEADERS } from '../api/http.ts'

export async function readHintStream(
  path: string,
  onEvent: (type: string, data: string) => void,
  signal: AbortSignal,
): Promise<void> {
  const response = await fetch(path, {
    headers: { Accept: 'text/event-stream', ...NGROK_BYPASS_HEADERS },
    credentials: 'same-origin',
    signal,
  })
  const contentType = response.headers.get('Content-Type')?.split(';')[0]?.trim().toLowerCase()
  if (!response.ok || contentType !== 'text/event-stream' || !response.body) {
    await response.body?.cancel()
    throw new Error(`Expected a hint event stream (${response.status}, ${contentType ?? 'no content type'})`)
  }
  await readEventStream(response, onEvent, signal)
}

/**
 * Reads a `text/event-stream` body as `{ event, data }` frames. A plain
 * `EventSource` can't do this job: it cannot send custom request headers,
 * so a backend tunneled through ngrok's free tier serves it the HTML
 * browser-warning interstitial instead of the real stream.
 */
async function readEventStream(
  response: Response,
  onEvent: (type: string, data: string) => void,
  signal: AbortSignal,
): Promise<void> {
  const body = response.body
  if (!body) return
  const reader = body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  const cancel = () => { void reader.cancel().catch(() => {}) }
  signal.addEventListener('abort', cancel, { once: true })
  try {
    while (!signal.aborted) {
      const { done, value } = await reader.read()
      if (done) return
      buffer += decoder.decode(value, { stream: true })
      let separator: number
      while (!signal.aborted && (separator = buffer.indexOf('\n\n')) !== -1) {
        const frame = buffer.slice(0, separator)
        buffer = buffer.slice(separator + 2)
        let type = 'message'
        const data: string[] = []
        for (const line of frame.split('\n')) {
          if (line.startsWith('event:')) type = line.slice(6).trim()
          else if (line.startsWith('data:')) data.push(line.slice(5).trim())
          // Lines starting with ':' are keepalive comments; everything else is ignored.
        }
        if (data.length) onEvent(type, data.join('\n'))
      }
    }
  } catch (cause) {
    if (!signal.aborted) throw cause
  } finally {
    signal.removeEventListener('abort', cancel)
    await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}

