import assert from 'node:assert/strict'
import { test } from 'node:test'
import { ThemePersona } from '../src/tutor/ThemePersona.ts'

test('the twentieth consecutive theme switch unlocks Yoda until a full reload', () => {
  const persona = new ThemePersona()
  for (let count = 0; count < 19; count++) persona.switchedTheme()
  assert.deepEqual(persona.requestFields(), {})
  persona.switchedTheme()
  assert.deepEqual(persona.requestFields(), { tutor_persona: 'yoda' })
  persona.interrupt()
  persona.switchedTheme()
  assert.deepEqual(persona.requestFields(), { tutor_persona: 'yoda' })
  assert.deepEqual(new ThemePersona().requestFields(), {})
})

test('another interaction breaks an unfinished streak', () => {
  const persona = new ThemePersona()
  for (let count = 0; count < 19; count++) persona.switchedTheme()
  persona.interrupt()
  persona.switchedTheme()
  assert.deepEqual(persona.requestFields(), {})
  for (let count = 0; count < 19; count++) persona.switchedTheme()
  assert.deepEqual(persona.requestFields(), { tutor_persona: 'yoda' })
})
