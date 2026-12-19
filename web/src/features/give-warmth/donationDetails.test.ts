import { expect, it } from 'vitest'
import type { components } from '../../../../contracts/ts/api'
import accept from '../../../../contracts/fixtures/item_check_accept.json'
import wash from '../../../../contracts/fixtures/item_check_wash_first.json'
import reject from '../../../../contracts/fixtures/item_check_reject.json'
import review from '../../../../contracts/fixtures/item_check_needs_review.json'
import { detectedDetails, validatedDetails } from './donationDetails'
import { donationReducer as reduce, initialDonation } from './donationReducer'

type Check = components['schemas']['ItemCheckResponse']
const photo = { file: new File(['sample'], 'item.jpg'), declared: 'blanket' as const }
const selecting = reduce(initialDonation, { type: 'preview', step: 'photo' })
const confirm = { type: 'confirmDetails', now: Date.parse(accept.expires_at) - 1 } as const

function assessed(example: typeof accept | typeof review) {
  const checking = reduce(selecting, { type: 'startCheck' })
  return reduce(checking, { type: 'checkSucceeded', check: example as Check, photo })
}

it.each([accept, wash])('keeps $check_id intact while allowing corrections', example => {
  const checked = assessed(example)
  expect(checked).toMatchObject({ check: example, details: {
    item_type: example.facts.item_type, size: example.facts.size, quantity: '1',
  } })
  const edited = reduce(checked, { type: 'editDetails', changes: { item_type: 'sweater', quantity: '4' } })
  const reviewed = reduce(edited, confirm)
  expect(reviewed).toMatchObject({ status: 'reviewed', check: example, details: { item_type: 'sweater', quantity: '4' } })
  expect(reduce(reviewed, { type: 'backToDetails' })).toEqual(edited)
})

it('requires all manual fields for a null assessment', () => {
  const checked = assessed(review)
  expect(checked).toMatchObject({ details: { item_type: '', size: '', quantity: '' } })
  expect(reduce(checked, confirm)).toBe(checked)
  const partial = reduce(checked, { type: 'editDetails', changes: { size: 'child', quantity: '3' } })
  expect(reduce(partial, confirm)).toBe(partial)
  const complete = reduce(partial, { type: 'editDetails', changes: { item_type: 'cap_socks' } })
  expect(reduce(complete, confirm).status).toBe('reviewed')
})

it('blocks edits and continuation for a rejected check', () => {
  const rejected = assessed(reject)
  expect(reduce(rejected, { type: 'editDetails', changes: { quantity: '2' } })).toBe(rejected)
  expect(reduce(rejected, confirm)).toBe(rejected)
  expect(reduce(rejected, { type: 'startCreation' })).toBe(rejected)
})

it.each(['unclear', 'not_warm_item'] as const)('leaves %s, null size and zero quantity blank', item_type => {
  const details = detectedDetails({ ...accept.facts, condition: null, item_type, size: null, quantity: 0 })
  expect(details).toEqual({ item_type: '', size: '', quantity: '' })
  expect(validatedDetails(details)).toBeNull()
})

it.each(['', '0', '-1', '1.2', '1e3', 'abc', '9007199254740992'])('blocks invalid quantity "%s"', quantity => {
  const edited = reduce(assessed(accept), { type: 'editDetails', changes: { quantity } })
  expect(reduce(edited, confirm)).toBe(edited)
  expect(validatedDetails({ item_type: 'blanket', size: 'child', quantity })).toBeNull()
})

it('converts a valid entered quantity to an integer', () => {
  expect(validatedDetails({ item_type: 'blanket', size: 'child', quantity: '02' }))
    .toEqual({ item_type: 'blanket', size: 'child', quantity: 2 })
})

it('expires at the deadline, keeping the file but clearing the response and draft', () => {
  const checked = assessed(accept)
  const expired = reduce(checked, { type: 'confirmDetails', now: Date.parse(accept.expires_at) })
  expect(expired).toEqual({ step: 'photo', status: 'checkFailed', error: 'CHECK_EXPIRED', photo })
})

it('ignores late successes, failures and expiry events from a previous assessment', () => {
  const oldId = Symbol()
  const newId = Symbol()
  const oldCheck = accept as Check
  const edited = reduce(assessed(accept), { type: 'editDetails', changes: { quantity: '5' } })
  const retake = reduce(edited, { type: 'retake' })
  expect(retake).toEqual(selecting)
  const checking = reduce(retake, { type: 'startCheck', requestId: newId })
  expect(reduce(checking, { type: 'checkSucceeded', check: oldCheck, requestId: oldId })).toBe(checking)
  expect(reduce(checking, { type: 'checkFailed', requestId: oldId })).toBe(checking)
  const fresh = reduce(checking, { type: 'checkSucceeded', check: review as Check, requestId: newId })
  expect(reduce(fresh, { type: 'expire', check: oldCheck })).toBe(fresh)
  expect(fresh).toMatchObject({ check: review, details: { quantity: '' } })
})
