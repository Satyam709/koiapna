import { expect, it } from 'vitest'
import accept from '../../../../contracts/fixtures/item_check_accept.json'
import reject from '../../../../contracts/fixtures/item_check_reject.json'
import review from '../../../../contracts/fixtures/item_check_needs_review.json'
import wash from '../../../../contracts/fixtures/item_check_wash_first.json'
import checked from '../../../../contracts/fixtures/item_checked.json'
import { donationReducer as reduce, initialDonation, type DonationAction, type DonationState } from './donationReducer'

function run(...actions: DonationAction[]) {
  return actions.reduce<DonationState>(reduce, initialDonation)
}

const checking = run({ type: 'preview', step: 'photo' }, { type: 'startCheck' })

// JSON imports widen enum literals to string. Use the canonical REST records.
function assess(example: typeof accept | typeof review) {
  return reduce(checking, { type: 'checkSucceeded', check: example } as DonationAction)
}

it('keeps a preview separate from a verified donation', () => {
  const preview = run({ type: 'preview', step: 'handoff' })
  expect(reduce(preview, { type: 'startCreation' })).toBe(preview)
  expect(run({ type: 'preview', step: 'code' })).toEqual({ step: 'code', status: 'preview' })
})

it('allows a check retry and ignores late results after reset', () => {
  expect(checking.status).toBe('checking')
  const failed = reduce(checking, { type: 'checkFailed' })
  expect(failed.status).toBe('checkFailed')
  expect(reduce(failed, { type: 'startCheck' })).toEqual(checking)
  const reset = reduce(checking, { type: 'reset' })
  expect(reduce(reset, { type: 'checkSucceeded', check: accept } as DonationAction)).toBe(initialDonation)
})

it.each([accept, wash, review])('allows hand-off for $check_id', example => {
  const result = assess(example)
  expect(result.status).toBe('checked')
  const now = Date.parse(example.expires_at) - 1
  expect(reduce(result, { type: 'chooseHandoff', handoff: 'pickup' })).toBe(result)
  const filled = example.facts ? result : reduce(result, {
    type: 'editDetails', changes: { item_type: 'blanket', size: 'adult', quantity: '1' },
  })
  const confirmed = reduce(filled, { type: 'confirmDetails', now })
  expect(reduce(confirmed, { type: 'chooseHandoff', handoff: 'pickup' })).toMatchObject({
    status: 'ready', step: 'handoff', check: example, handoff: 'pickup',
  })
})

it('blocks rejected checks and clears the assessment on retake', () => {
  const result = assess(reject)
  expect(reduce(result, { type: 'chooseHandoff', handoff: 'drop_off' })).toBe(result)
  expect(reduce(result, { type: 'retake' })).toEqual({ status: 'preview', step: 'photo' })
})

it('guards duplicate submissions and preserves the hand-off through failure and retry', () => {
  const reviewed = reduce(assess(accept), { type: 'confirmDetails', now: Date.parse(accept.expires_at) - 1 })
  const ready = reduce(reviewed, { type: 'chooseHandoff', handoff: 'drop_off' })
  const saving = reduce(ready, { type: 'startCreation' })
  expect(saving.status).toBe('creating')
  expect(reduce(saving, { type: 'startCreation' })).toBe(saving)
  const failed = reduce(saving, { type: 'creationFailed' })
  expect(failed.status).toBe('createFailed')
  const retry = reduce(failed, { type: 'startCreation' })
  expect(retry).toEqual(saving)
  const result = reduce(retry, { type: 'creationSucceeded', item: checked } as DonationAction)
  expect(result).toEqual({ step: 'code', status: 'created', item: checked })
  expect(reduce(result, { type: 'reset' })).toBe(initialDonation)
})
