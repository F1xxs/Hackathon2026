import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import { ApiError, apiRequest } from '../src/api/http.ts'

const originalFetch = globalThis.fetch
const originalWindow = globalThis.window

afterEach(() => {
  globalThis.fetch = originalFetch
  globalThis.window = originalWindow
})

test('mutations send the session cookie and CSRF token and preserve the JSON body', async () => {
  globalThis.fetch = async (path, options) => {
    assert.equal(path, '/api/chats/demo/messages')
    assert.equal(options?.credentials, 'same-origin')
    assert.equal(new Headers(options?.headers).get('X-CSRF-Token'), 'test-csrf')
    assert.deepEqual(JSON.parse(String(options?.body)), { content: 'say ok' })
    return Response.json({ content: 'ok' })
  }
  assert.deepEqual(await apiRequest('/api/chats/demo/messages', {
    method: 'POST', csrfToken: 'test-csrf', body: { content: 'say ok' },
  }), { content: 'ok' })
})

test('authentication failures notify the session owner and retain the API error code', async () => {
  const events: string[] = []
  globalThis.window = { dispatchEvent: (event: Event) => { events.push(event.type); return true } } as unknown as Window & typeof globalThis
  globalThis.fetch = async () => Response.json({ error: { code: 'unauthenticated', message: 'Sign in again.' } }, { status: 401 })
  await assert.rejects(apiRequest('/api/subjects'), error => {
    assert.ok(error instanceof ApiError)
    assert.equal(error.status, 401)
    assert.equal(error.code, 'unauthenticated')
    assert.equal(error.message, 'Sign in again.')
    return true
  })
  assert.deepEqual(events, ['session-expired'])
})

test('request cancellation is preserved instead of being reported as a network outage', async () => {
  const controller = new AbortController()
  controller.abort()
  globalThis.fetch = async () => { throw controller.signal.reason }
  await assert.rejects(apiRequest('/api/subjects', { signal: controller.signal }), error => error === controller.signal.reason)
})
