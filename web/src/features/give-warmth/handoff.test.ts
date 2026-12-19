import { expect, it } from 'vitest'
import type { components } from '../../../../contracts/ts/api'
import accept from '../../../../contracts/fixtures/item_check_accept.json'
import reject from '../../../../contracts/fixtures/item_check_reject.json'
import item from '../../../../contracts/fixtures/item_checked.json'
import drop from '../../../../contracts/fixtures/create_item_request_drop_off.json'
import pickup from '../../../../contracts/fixtures/create_item_request_pickup.json'
import sites from '../../../../contracts/fixtures/sites.json'
import { creationRequest, pickupErrors, type Site } from './handoffRequest'
import { donationReducer as reduce, initialDonation } from './donationReducer'
import { detectedDetails } from './donationDetails'

type Schema = components['schemas']
const check = accept as Schema['ItemCheckResponse']
const details = detectedDetails(check.facts)
const fields = {
  address: pickup.pickup.address, lat: String(pickup.pickup.lat), lng: String(pickup.pickup.lng),
  slot_start: '2026-12-17T19:00', slot_end: '2026-12-17T21:00',
}
const draft = { method: 'pickup', fields } as const
const dropOff = { method: 'drop_off', siteId: drop.drop_site_id } as const

it('uses only a returned collection point, regardless of other site kinds', () => {
  expect(creationRequest(check, details, dropOff, sites as Site[])).toEqual({ ...drop, notify: null })
  expect(creationRequest(check, details, dropOff, [])).toBeNull()
  const shelter = sites.find(site => site.kind === 'shelter')!
  expect(creationRequest(check, details, { ...dropOff, siteId: shelter.site_id }, sites as Site[])).toBeNull()
})

it('converts IST to the UTC instants in the canonical request', () => {
  const request = creationRequest(check, { ...details, quantity: '2' }, draft, [])
  expect(request).toEqual({
    ...pickup, pickup: { ...pickup.pickup, slot_start: '2026-12-17T13:30:00.000Z', slot_end: '2026-12-17T15:30:00.000Z' },
  })
})

it.each([
  ['address', '  '], ['address', 'a'.repeat(501)], ['lat', ''], ['lat', '91'], ['lng', '-181'],
  ['lng', 'NaN'], ['slot_start', ''], ['slot_start', '2026-02-31T01:40'], ['slot_end', fields.slot_start], ['slot_end', '2026-12-16T23:00'],
])('blocks invalid pickup %s', (key, value) => {
  const invalid = { ...fields, [key]: value }
  expect(pickupErrors(invalid)).toMatchObject({ [key]: true })
  expect(creationRequest(check, details, { ...draft, fields: invalid }, [])).toBeNull()
})

it('refuses rejected checks and incomplete details at the request boundary', () => {
  expect(creationRequest(reject as Schema['ItemCheckResponse'], details, draft, [])).toBeNull()
  expect(creationRequest(check, { ...details, quantity: '' }, draft, [])).toBeNull()
})

const photo = reduce(initialDonation, { type: 'preview', step: 'photo' })
const checked = reduce(reduce(photo, { type: 'startCheck' }), { type: 'checkSucceeded', check })
const confirmed = reduce(checked, { type: 'confirmDetails', now: Date.parse(check.expires_at) - 1 })
const ready = reduce(confirmed, { type: 'chooseHandoff', handoff: 'pickup', draft })
const attempt = Symbol()
const saving = reduce(ready, { type: 'startCreation', key: 'original-key', attempt })

it('preserves a retry key across back navigation and invalidates it on edits', () => {
  const failed = reduce(saving, { type: 'creationFailed', attempt })
  const back = reduce(failed, { type: 'backToDetails' })
  expect(back).toMatchObject({ submissionKey: 'original-key', draft })
  expect(reduce(back, { type: 'editDetails', changes: { quantity: '3' } })).toMatchObject({ submissionKey: undefined })
  const switched = reduce(failed, { type: 'chooseHandoff', handoff: 'drop_off', draft: dropOff })
  expect(switched).toMatchObject({ submissionKey: undefined, draft: dropOff })
  expect(JSON.stringify(switched)).not.toContain(fields.address)
})

it('ignores obsolete responses and strips private fields on success, expiry or reset', () => {
  const response = { type: 'creationSucceeded', item: item as Schema['Item'] } as const
  expect(reduce(saving, { ...response, attempt: Symbol() })).toBe(saving)
  expect(reduce(saving, { type: 'creationFailed', attempt: Symbol() })).toBe(saving)
  expect(reduce(saving, { ...response, attempt })).toEqual({ status: 'created', step: 'code', item })
  expect(reduce(saving, { type: 'creationFailed', attempt, error: 'CHECK_EXPIRED' }))
    .toEqual({ status: 'checkFailed', step: 'photo', error: 'CHECK_EXPIRED' })
  expect(reduce(ready, { type: 'reset' })).toEqual(initialDonation)
})
