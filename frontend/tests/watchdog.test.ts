import assert from 'node:assert/strict'
import { test } from 'node:test'
import { emptyHints, parseHintEvent, updateHints } from '../src/watchdog/hintState.ts'
import type { TutorHint } from '../src/watchdog/types.ts'
import { HintPromotion } from '../src/watchdog/HintPromotion.ts'

function hint(id: string, revision: number, projectId = 'project'): TutorHint {
  return {
    type: 'tutor_hint', version: 1, event_id: `event-${id}-${revision}`, hint_id: id, hint_version: revision,
    project_id: projectId, session_id: 'session', path: 'app.py', revision,
    content_hash: 'a'.repeat(64), range: { start_line: 2, end_line: 3 },
    message: 'Possible off-by-one error.', verification: 'verified',
    created_at: '2026-11-29T10:00:00Z', promoted: false,
  }
}

test('hint events parse and ignore another project', () => {
  const first = hint('one', 2)
  const event = parseHintEvent('tutor_hint', JSON.stringify(first))
  const state = updateHints(emptyHints(), event, 'project')
  assert.deepEqual(state.items, [first])
  const other = updateHints(state, hint('two', 2, 'other'), 'project')
  assert.equal(other, state)
})

test('snapshot reconnect reconciliation keeps only the selected project', () => {
  const event = parseHintEvent('snapshot', JSON.stringify({ items: [hint('one', 1), hint('other', 1, 'other')] }))
  assert.deepEqual(updateHints(emptyHints(), event, 'project').items.map(item => item.hint_id), ['one'])
})

test('clear removes an old revision and ignores an older clear', () => {
  const state = updateHints(emptyHints(), hint('one', 3), 'project')
  const older = parseHintEvent('clear_hint', JSON.stringify({
    type: 'clear_hint', version: 1, event_id: 'clear-1', hint_id: 'one', project_id: 'project',
    session_id: 'session', hint_version: 2, path: 'app.py', revision: 2, content_hash: 'a'.repeat(64),
    range: { start_line: 2, end_line: 3 }, reason: 'resolved', verification: 'resolved',
  }))
  assert.equal(updateHints(state, older, 'project').items.length, 1)
  const current = parseHintEvent('clear_hint', JSON.stringify({
    type: 'clear_hint', version: 1, event_id: 'clear-2', hint_id: 'one', project_id: 'project',
    session_id: 'session', hint_version: 3, path: 'app.py', revision: 3, content_hash: 'a'.repeat(64),
    range: { start_line: 2, end_line: 3 }, reason: 'resolved', verification: 'resolved',
  }))
  assert.equal(updateHints(state, current, 'project').items.length, 0)
})

test('malformed watchdog events are rejected', () => {
  assert.throws(() => parseHintEvent('tutor_hint', '{"type":"tutor_hint"}'))
  assert.throws(() => parseHintEvent('snapshot', '{"items":[{}]}'))
  assert.throws(() => parseHintEvent('tutor_hint', JSON.stringify({ ...hint('one', 1), hint_version: 0 })))
})

test('a new session clears a persisted hint despite its lower code revision', () => {
  const previous = { ...hint('one', 20), hint_version: 4 }
  const state = updateHints(emptyHints(), previous, 'project')
  const clear = parseHintEvent('clear_hint', JSON.stringify({
    ...previous, type: 'clear_hint', event_id: 'new-clear', session_id: 'new-session',
    hint_version: 5, revision: 1, reason: 'Resolved', verification: 'resolved',
  }))
  const cleared = updateHints(state, clear, 'project')
  assert.equal(cleared.items.length, 0)
  assert.equal(updateHints(cleared, previous, 'project').items.length, 0)
})

test('hint updates use persistent versions across sessions and reject old events', () => {
  const previous = { ...hint('one', 20), hint_version: 4 }
  const state = updateHints(emptyHints(), previous, 'project')
  const current = { ...hint('one', 1), hint_version: 5, session_id: 'new-session', message: 'Updated finding' }
  const updated = updateHints(state, current, 'project')
  assert.deepEqual(updated.items, [current])
  assert.deepEqual(updateHints(updated, previous, 'project').items, [current])
  const snapshot = updateHints(emptyHints(), { type: 'snapshot', items: [current] }, 'project')
  assert.deepEqual(updateHints(snapshot, previous, 'project').items, [current])
})

test('promotion appends to the latest draft, preserving edits made while awaiting it', async () => {
  const promotion = new HintPromotion()
  const response = Promise.withResolvers<string | null>()
  let draft = 'Original draft'
  const updates: ((draft: string) => string)[] = []
  const pending = promotion.apply(() => response.promise, update => updates.push(update))

  draft = 'Edited while the request was pending'
  response.resolve('Hint context')
  assert.equal(await pending, true)
  draft += '\nAnother edit before React applies the updater'
  for (const update of updates) draft = update(draft)
  assert.equal(draft, 'Edited while the request was pending\nAnother edit before React applies the updater\n\nHint context')
})

test('leaving a promotion scope cancels its callback even after returning, and allows retry', async () => {
  const promotion = new HintPromotion()
  const response = Promise.withResolvers<string | null>()
  let draft = 'Existing draft'
  const updateDraft = (update: (draft: string) => string) => { draft = update(draft) }
  const pending = promotion.apply(() => response.promise, updateDraft)

  promotion.invalidate()
  promotion.invalidate()
  response.resolve('Hint context')
  assert.equal(await pending, false)
  assert.equal(draft, 'Existing draft')

  assert.equal(await promotion.apply(async () => 'Hint context', updateDraft), true)
  assert.equal(draft, 'Existing draft\n\nHint context')
})

test('sending while promotion awaits cannot restore a cleared draft after the send completes', async () => {
  const promotion = new HintPromotion()
  const response = Promise.withResolvers<string | null>()
  let draft = 'Prompt being sent'
  const pending = promotion.apply(() => response.promise, update => { draft = update(draft) })

  promotion.invalidate()
  draft = ''
  response.resolve('Hint context')
  assert.equal(await pending, false)
  assert.equal(draft, '')
})

test('concurrent promotions preserve both contexts and retries do not duplicate them', async () => {
  const promotion = new HintPromotion()
  const first = Promise.withResolvers<string | null>()
  const second = Promise.withResolvers<string | null>()
  let draft = ''
  const updateDraft = (update: (draft: string) => string) => { draft = update(draft) }
  const pendingFirst = promotion.apply(() => first.promise, updateDraft)
  const pendingSecond = promotion.apply(() => second.promise, updateDraft)
  second.resolve('Second hint')
  assert.equal(await pendingSecond, true)
  first.resolve('First hint')
  assert.equal(await pendingFirst, true)
  assert.equal(await promotion.apply(async () => 'First hint', updateDraft), true)
  assert.equal(draft, 'Second hint\n\nFirst hint')
})
