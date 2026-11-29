import assert from 'node:assert/strict'
import { test } from 'node:test'
import { websiteSourceFile } from '../src/subjects/websiteSource.ts'

test('website snapshots keep main text, image data and original context together', async () => {
  const file = websiteSourceFile('MQTT lesson', 'https://example.com/lesson', 'Publishers send messages to a broker.', [{
    source_url: 'https://example.com/flow.png', alt: 'Message flow', caption: 'Broker routes matching topics', heading: 'Publish and subscribe', context: 'Subscribers receive messages on subscribed topics.', media_type: 'image/png', data_base64: 'iVBORw0KGgo=',
  }])
  const html = await file.text()
  assert.equal(file.name, 'MQTT lesson.html')
  assert.equal(file.type, 'text/html')
  assert.ok(html.includes('Publishers send messages to a broker.'))
  assert.ok(html.includes('data:image/png;base64,iVBORw0KGgo='))
  assert.ok(html.includes('Section: Publish and subscribe'))
  assert.ok(html.includes('Nearby text: Subscribers receive messages on subscribed topics.'))
  assert.ok(html.includes('Original image URL: https://example.com/flow.png'))
  assert.ok(html.includes('Source page URL: https://example.com/lesson'))
})

test('website snapshots preserve literal markup without executing it as HTML', async () => {
  const file = websiteSourceFile('Code lesson', 'https://example.com', '<script>alert("hello")</script> & <base_topic>')
  const html = await file.text()
  assert.ok(!html.includes('<script>'))
  assert.ok(html.includes('&lt;script&gt;'))
  assert.ok(html.includes('&lt;base_topic&gt;'))
  assert.ok(html.includes('&amp;'))
})
