import { expect, it } from 'vitest'
import { messages } from './i18n'
import { displayTime, localTime } from './time'

function keys(value: unknown, path = ''): string[] {
  if (typeof value === 'object' && value !== null) {
    return Object.entries(value).flatMap(([k, v]) => keys(v, path + '.' + k))
  }
  expect(typeof value, path).toBe('string')
  expect(String(value).trim(), path).not.toBe('')
  return [path]
}

it('has non-empty English and Hindi copy for every workflow label', () => {
  expect(keys(messages.hi).sort()).toEqual(keys(messages.en).sort())
})

it('formats India time consistently across midnight, offsets and invalid dates', () => {
  expect(localTime('2026-12-31T18:30:00Z')).toBe('2027-01-01T00:00')
  expect(displayTime('2026-12-31T13:00:00-05:30')).toBe('2027-01-01 00:00 IST')
  expect(displayTime('invalid')).toBe('—')
})
