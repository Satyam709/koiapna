import { expect, it } from 'vitest'
import { unsafeMeal } from './foodSafety'

const meal = { kind: 'meals', status: 'picked', safe_until: new Date(1000).toISOString() } as const
it('matches the server boundary and excludes non-food and finished tasks', () => {
  expect(unsafeMeal(meal, false, 999)).toBe(false)
  expect(unsafeMeal(meal, false, 1000)).toBe(false)
  expect(unsafeMeal(meal, false, 1001)).toBe(true)
  expect(unsafeMeal({ ...meal, kind: 'items' }, true, 1001)).toBe(false)
  expect(unsafeMeal({ ...meal, status: 'delivered' }, true, 1001)).toBe(false)
})
it('requires evidence of pickup for pending sync or terminal expiry', () => {
  for (const status of ['claimed', 'expired'] as const) {
    expect(unsafeMeal({ ...meal, status }, false, 1001)).toBe(false)
    expect(unsafeMeal({ ...meal, status }, true, 1001)).toBe(true)
  }
  expect(unsafeMeal({ ...meal, status: 'offered' }, false, 1001)).toBe(false)
})
