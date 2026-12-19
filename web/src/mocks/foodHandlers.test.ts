import { afterAll, beforeAll, expect, it } from 'vitest'
import { setupServer } from 'msw/node'
import { createApi } from '../lib/api'
import { foodClient, localTime, makeOffer, validCode, type FoodFields, type Offer, type Schema } from '../features/food/foodApi'
import { foodHandlers } from './foodHandlers'
import offer from '../../../contracts/fixtures/create_food_offer_request.json'
import need from '../../../contracts/fixtures/create_need_request.json'
import patch from '../../../contracts/fixtures/patch_need_request.json'
import scan from '../../../contracts/fixtures/scan_request_received.json'
import draft from '../../../contracts/fixtures/food_lot_draft.json'

const origin = 'https://example.test'
const server = setupServer(...foodHandlers(origin))
beforeAll(() => server.listen({ onUnhandledRequest: 'error' }))
afterAll(() => server.close())
const signal = new AbortController().signal
const fields: FoodFields = { dishes: 'dal, rice', veg: 'no', storage: 'chilled', cooked_at: '2026-12-18T00:30',
  pickup_by: '', lat: '0', lng: '-180', portions: '3', address: '', checklist_ok: true }

it('maps India time across midnight and preserves non-vegetarian and zero coordinates', () => {
  expect(makeOffer(fields, draft.draft_id)).toMatchObject({ lat: 0, lng: -180, dishes: ['dal', 'rice'], veg: false,
    cooked_at: '2026-12-17T19:00:00.000Z', draft_id: draft.draft_id, pickup_by: null, address: null })
  expect(localTime('2026-12-17T19:00:00Z')).toBe(fields.cooked_at)
})

it('rejects invalid food inputs before submission', () => {
  for (const patch of [{ dishes: '  ' }, { dishes: 'x'.repeat(501) }, { portions: '1.5' }, { portions: '0' },
    { lat: '91' }, { lng: '' }, { cooked_at: '2026-02-31T10:00' }, { checklist_ok: false }, { pickup_by: 'x' }]) {
    expect(makeOffer({ ...fields, ...patch }, null)).toBeUndefined()
  }
})

it('accepts only exact item codes', () => {
  expect(validCode('GM-7K3P')).toBe(true)
  for (const value of ['GM-000', 'GM-7k3p', ' GM-ABCD', 'https://example.test/GM-7K3P', 'tsk_01', 'ofr_01']) {
    expect(validCode(value)).toBe(false)
  }
})

it('sends the real audio and scopes retry keys and staff headers to their operations', async () => {
  const sent: Request[] = []
  const api = foodClient(createApi(origin, async req => {
    sent.push((req as Request).clone())
    return fetch(req)
  }), 'test-staff')
  const voice = api.draft(new File(['sample'], 'note.webm', { type: 'audio/webm' }))
  const submit = api.offer(offer as Offer)
  const create = api.create(need as Schema['CreateNeedRequest'])
  for (const send of [voice, submit, create]) {
    expect((await send(signal)).response.ok).toBe(true)
    await send(signal)
  }
  expect(await ((await sent[0]!.formData()).get('audio') as File).text()).toBe('sample')
  expect(await sent[2]!.json()).toEqual(offer)
  expect(sent[2]!.headers.has('authorization')).toBe(false)
  expect(sent[4]!.headers.get('authorization')).toBe('Bearer test-staff')
  const keys = sent.map(req => req.headers.get('Idempotency-Key'))
  expect(new Set(keys).size).toBe(3)
  for (const i of [0, 2, 4]) {
    expect(keys[i]).toBeTruthy()
    expect(keys[i]).toBe(keys[i + 1])
  }
  expect((await api.needs(signal)).data?.filter(n => n.need_id.startsWith('ned_demo'))).toHaveLength(1)
})

it('serves checklist, voice validation and expired status fixtures', async () => {
  const api = foodClient(createApi(origin))
  expect((await api.offer({ ...offer as Offer, checklist_ok: false })(signal)).error?.error.code).toBe('CHECKLIST_REQUIRED')
  expect((await api.draft(new File(['bad'], 'x.txt'))(signal)).response.status).toBe(415)
  expect((await api.status('ofr_02', signal)).data?.status).toBe('expired_unclaimed')
})

it('edits item quantities without overriding the original site', async () => {
  const api = foodClient(createApi(origin))
  const result = await api.edit('ned_01', patch as Schema['PatchNeedRequest'])(signal)
  expect(result.data?.items?.[0]?.qty).toBe(10)
  expect(result.data?.site_id).toBe(need.site_id)
})

it('replaying a scan only increments the fixture ledger once', async () => {
  const api = foodClient(createApi(origin))
  const receive = api.scan('GM-7K3P', scan.site_id, 'received')
  const count = async () => (await api.stock(scan.site_id, signal)).data![0]!.received
  const before = await count()
  expect((await receive(signal)).data?.status).toBe('received')
  expect((await receive(signal)).data?.status).toBe('received')
  expect(await count()).toBe(before + 1)
  expect((await api.scan('GM-7K3P', scan.site_id, 'received')(signal)).response.status).toBe(409)
  expect((await api.scan('GM-7K3P', scan.site_id, 'bundled')(signal)).data?.status).toBe('bundled')
  expect(await count()).toBe(before + 1)
})
