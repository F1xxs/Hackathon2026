import assert from 'node:assert/strict'
import { getEventListeners } from 'node:events'
import { test } from 'node:test'
import { readHintStream } from '../src/watchdog/hintStream.ts'

test('hint stream bypasses the tunnel warning and delivers chunked events before EOF', async t => {
  const controller = new AbortController()
  const bytes = new TextEncoder().encode('event: snapshot\ndata: {"items":[]}\n\n: keepalive\n\nevent: tutor_hint\ndata: {"message":"Café"}\n\n')
  let cancelled = false
  const body = new ReadableStream<Uint8Array>({
    start(stream) {
      for (const byte of bytes) stream.enqueue(Uint8Array.of(byte))
    },
    cancel() { cancelled = true },
  })
  t.mock.method(globalThis, 'fetch', async (_path: string, options: RequestInit) => {
    const headers = new Headers(options.headers)
    assert.equal(headers.get('Accept'), 'text/event-stream')
    assert.equal(options.credentials, 'same-origin')
    assert.equal(options.signal, controller.signal)
    if (headers.get('ngrok-skip-browser-warning') !== 'true') {
      return new Response('<html>Visit site</html>', { headers: { 'Content-Type': 'text/html' } })
    }
    return new Response(body, { headers: { 'Content-Type': 'text/event-stream; charset=utf-8' } })
  })
  const events: [string, string][] = []
  await readHintStream('/api/remote-connect/projects/project/hints/events', (type, data) => {
    events.push([type, data])
    if (events.length === 2) controller.abort()
  }, controller.signal)
  assert.deepEqual(events, [
    ['snapshot', '{"items":[]}'],
    ['tutor_hint', '{"message":"Café"}'],
  ])
  assert.equal(cancelled, true)
  assert.equal(body.locked, false)
  assert.equal(getEventListeners(controller.signal, 'abort').length, 0)
})

test('HTML interstitials and failed responses are rejected so the hook can reconnect', async t => {
  for (const status of [200, 502]) {
    const response = new Response('<html>Unavailable</html>', { status, headers: { 'Content-Type': 'text/html' } })
    t.mock.method(globalThis, 'fetch', async () => response)
    await assert.rejects(readHintStream('/hints/events', () => assert.fail('Unexpected event'), new AbortController().signal))
    assert.equal(response.body?.locked, false)
    assert.equal(response.bodyUsed, true)
  }
})

test('closed streams release readers and listeners before reconnecting', async t => {
  const controller = new AbortController()
  const body = new ReadableStream<Uint8Array>({ start(stream) { stream.close() } })
  t.mock.method(globalThis, 'fetch', async () => new Response(body, { headers: { 'Content-Type': 'text/event-stream' } }))
  await readHintStream('/hints/events', () => assert.fail('Unexpected event'), controller.signal)
  assert.equal(body.locked, false)
  assert.equal(getEventListeners(controller.signal, 'abort').length, 0)
})
