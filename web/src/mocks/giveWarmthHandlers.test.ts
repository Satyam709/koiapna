import { afterAll, afterEach, beforeAll, expect, it } from 'vitest'
import { setupServer } from 'msw/node'
import { createApi } from '../lib/api'
import { createDonationApi, type CreateItemRequest } from '../features/give-warmth/donationApi'
import { creationRequest } from '../features/give-warmth/handoffRequest'
import { giveWarmthHandlers } from './giveWarmthHandlers'
import summary from '../../../contracts/fixtures/needs_summary.json'
import sites from '../../../contracts/fixtures/sites.json'
import item from '../../../contracts/fixtures/item_checked.json'
import dropOff from '../../../contracts/fixtures/create_item_request_drop_off.json'
import pickup from '../../../contracts/fixtures/create_item_request_pickup.json'
import tracking from '../../../contracts/fixtures/item_tracking.json'
import { MAX_UPLOAD_BYTES } from '../../../contracts/ts/constants'

const origin = 'https://example.test'
const server = setupServer(...giveWarmthHandlers('accept', origin))
beforeAll(() => server.listen({ onUnhandledRequest: 'error' }))
afterEach(() => server.resetHandlers())
afterAll(() => server.close())

function client() {
  return createDonationApi(createApi(origin))
}

it('serves the shared summary and filters collection points', async () => {
  const api = client()
  expect((await api.getNeedsSummary({ lat: 28.56, lng: 77.24 })).data).toEqual(summary)
  expect((await api.getNeedsSummary({ lat: 91, lng: 77 })).response.status).toBe(422)
  expect((await api.listSites()).data).toEqual(sites)
  expect((await api.listSites({ kind: 'collection_point' })).data)
    .toEqual(sites.filter(site => site.kind === 'collection_point'))
})

it.each(['accept', 'wash_first', 'needs_review', 'reject'] as const)(
  'serves the %s example and respects its check ID on creation', async scenario => {
    server.use(...giveWarmthHandlers(scenario, origin))
    const api = client()
    const photo = new File(['sample'], 'sample.jpg', { type: 'image/jpeg' })
    const { data } = await api.prepareItemCheck(photo)()
    if (!data) throw new Error('Expected a check response')
    expect(data.decision.decision).toBe(scenario)
    expect(Date.parse(data.expires_at)).toBeGreaterThan(Date.now())
    const created = await api.prepareItemCreation({ ...dropOff, check_id: data.check_id } as CreateItemRequest)()
    if (scenario === 'reject') {
      expect(created.response.status).toBe(422)
      expect(created.error?.error.code).toBe('ITEM_REJECTED')
    } else {
      expect(created.response.status).toBe(201)
      expect(created.data?.check_id).toBe(data.check_id)
      expect(created.data?.decision).toEqual(data.decision)
      expect(created.data).not.toHaveProperty('notify')
      if (scenario === 'needs_review') expect(created.data?.facts).toBeNull()
      if (scenario === 'accept') expect(created.data).toEqual(item)
    }
  },
)

it('keeps pickup data private and requires an ordered window', async () => {
  const api = client()
  const request = structuredClone(pickup) as CreateItemRequest
  const { data } = await api.prepareItemCreation(request)()
  expect(data).toMatchObject({ handoff: 'pickup', quantity: 2, drop_site_id: null })
  expect(data).not.toHaveProperty('pickup')
  expect(JSON.stringify(data)).not.toContain(pickup.pickup.address)
  const invalid = { ...request, pickup: { ...pickup.pickup, slot_end: pickup.pickup.slot_start } }
  expect((await api.prepareItemCreation(invalid)()).response.status).toBe(422)
})

it('returns the documented media errors', async () => {
  const api = client()
  const invalid = new File(['text'], 'item.txt', { type: 'text/plain' })
  const large = new File([new Uint8Array(MAX_UPLOAD_BYTES + 1)], 'item.png', { type: 'image/png' })
  expect((await api.prepareItemCheck(invalid)()).response.status).toBe(415)
  expect((await api.prepareItemCheck(large)()).response.status).toBe(413)
})

it('returns the shared tracking record only for its own item code', async () => {
  const api = client()
  expect((await api.trackItem(item.item_code)).data).toEqual(tracking)
  expect((await api.trackItem('GM-9999')).response.status).toBe(404)
})

it('replays the same assessment on an unchanged retry and starts fresh on replacement', async () => {
  const api = client()
  const file = new File(['sample'], 'sample.jpg', { type: 'image/jpeg' })
  const send = api.prepareItemCheck(file)
  const original = await send()
  const retry = await send()
  expect(retry.data).toEqual(original.data)
  expect(retry.response.headers.get('Idempotent-Replayed')).toBe('true')
  const replacement = await api.prepareItemCheck(file)()
  expect(replacement.response.headers.has('Idempotent-Replayed')).toBe(false)
})

it.each(['wash_first', 'needs_review'] as const)('creates a corrected drop-off from %s', async scenario => {
  server.use(...giveWarmthHandlers(scenario, origin))
  const api = client()
  const check = await api.prepareItemCheck(new File(['sample'], 'item.jpg', { type: 'image/jpeg' }))()
  const points = await api.listSites({ kind: 'collection_point' })
  if (!check.data || !points.data) throw new Error('Expected a check and collection points')
  const request = creationRequest(check.data, { item_type: 'jacket', size: 'child', quantity: '3' },
    { method: 'drop_off', siteId: dropOff.drop_site_id }, points.data)
  if (!request) throw new Error('Expected a valid drop-off')
  const result = await api.prepareItemCreation(request)()
  expect(result.response.status).toBe(201)
  expect(result.data).toMatchObject({
    check_id: check.data.check_id, item_type: 'jacket', size: 'child', quantity: 3,
    drop_site_id: dropOff.drop_site_id, decision: check.data.decision,
  })
})
