import assert from 'node:assert/strict'
import { test } from 'node:test'
import type { Element, Root } from 'hast'
import { rehypeWave } from '../src/chat/wave.ts'

test('reply prose still reveals letter by letter alongside an intact generated diagram', () => {
  const diagram = '{"title":"Delivery","steps":[{"label":"Publisher","detail":"Sends"},{"label":"Broker","detail":"Routes"}]}'
  const code: Element = { type: 'element', tagName: 'code', properties: { className: ['language-study-diagram'] }, children: [{ type: 'text', value: diagram }] }
  const tree: Root = { type: 'root', children: [
    { type: 'element', tagName: 'p', properties: {}, children: [{ type: 'text', value: 'Key ' }, { type: 'element', tagName: 'strong', properties: {}, children: [{ type: 'text', value: 'idea' }] }] },
    { type: 'element', tagName: 'pre', properties: {}, children: [code] },
  ] }

  rehypeWave(10)()(tree)

  const serialized = JSON.stringify(tree)
  assert.ok(serialized.includes('wave-char'))
  const paragraph = tree.children[0] as Element
  const firstWord = paragraph.children[0] as Element
  assert.equal(firstWord.children.length, 3)
  const emphasized = paragraph.children[2] as Element
  assert.equal(emphasized.tagName, 'strong')
  assert.ok(JSON.stringify(emphasized).includes('wave-char'))
  assert.deepEqual(code.children, [{ type: 'text', value: diagram }])
  assert.equal(JSON.parse(String((code.children[0] as { value: string }).value)).steps.length, 2)
})
