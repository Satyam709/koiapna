import { expect, it } from 'vitest'
import { createApi } from '../../lib/api'
import { createDonationApi, type CreateItemRequest } from './donationApi'
import accept from '../../../../contracts/fixtures/item_check_accept.json'
import dropOff from '../../../../contracts/fixtures/create_item_request_drop_off.json'
import pickup from '../../../../contracts/fixtures/create_item_request_pickup.json'
import item from '../../../../contracts/fixtures/item_checked.json'
import tracking from '../../../../contracts/fixtures/item_tracking.json'
import summary from '../../../../contracts/fixtures/needs_summary.json'
import sites from '../../../../contracts/fixtures/sites.json'

function capture(...responses: (Response | Error)[]) {
  const requests: Request[] = []
  const client = createApi('https://example.test', async input => {
    if (!(input instanceof Request)) throw new Error('Expected a Request')
    requests.push(input)
    const response = responses.shift()
    if (!response) throw new Error('Unexpected request')
    if (response instanceof Error) throw response
    return response
  })
  return { requests, api: createDonationApi(client) }
}

it('constructs the exact GET paths and query parameters without POST headers', async () => {
  const { api, requests } = capture(Response.json(summary), Response.json(sites), Response.json(tracking))
  const query = { lat: 28.56, lng: 77.24, radius_km: 8 }
  expect((await api.getNeedsSummary(query)).data).toEqual(summary)
  await api.listSites({ kind: 'collection_point' })
  expect((await api.trackItem(item.item_code)).data).toEqual(tracking)
  expect(requests.map(req => req.url)).toEqual([
    'https://example.test/needs/summary?lat=28.56&lng=77.24&radius_km=8',
    'https://example.test/sites?kind=collection_point',
    'https://example.test/items/GM-7K3P',
  ])
  for (const request of requests) {
    expect(request.method).toBe('GET')
    expect(request.headers.has('Idempotency-Key')).toBe(false)
  }
})

function verifyRetry(requests: Request[]) {
  const keys = requests.map(req => req.headers.get('Idempotency-Key'))
  for (const key of keys) expect(key).toMatch(/^[\da-f-]{36}$/)
  expect(keys[1]).toBe(keys[0])
  expect(keys[2]).not.toBe(keys[0])
}

it('sends binary multipart data, preserving the key only for retries of the same check', async () => {
  const { api, requests } = capture(...[1, 2, 3].map(() => Response.json(accept)))
  const photo = new File([new Uint8Array([255, 216, 255])], 'item.jpg', { type: 'image/jpeg' })
  const send = api.prepareItemCheck(photo, 'blanket')
  expect((await send()).data).toEqual(accept)
  await send()
  await api.prepareItemCheck(photo)()
  verifyRetry(requests)
  for (const [index, request] of requests.entries()) {
    expect(request.method).toBe('POST')
    expect(request.url).toBe('https://example.test/items/check')
    expect(request.headers.get('content-type')).toContain('multipart/form-data; boundary=')
    const form = await request.formData()
    expect([...form.keys()]).toEqual(index < 2 ? ['image', 'declared_type'] : ['image'])
    expect(form.get('declared_type')).toBe(index < 2 ? 'blanket' : null)
    const file = form.get('image') as File
    expect(file.name).toBe(photo.name)
    expect(file.type).toBe(photo.type)
    expect(await file.arrayBuffer()).toEqual(await photo.arrayBuffer())
  }
})

it('snapshots the exact JSON body for a retry and sends a fresh key for a new hand-off', async () => {
  const { api, requests } = capture(
    new TypeError('offline'),
    Response.json({ ...item, handoff: 'pickup', drop_site_id: null, quantity: pickup.quantity }, { status: 201 }),
    Response.json(item, { status: 201 }),
  )
  const draft = structuredClone(pickup) as CreateItemRequest
  const send = api.prepareItemCreation(draft)
  await expect(send()).rejects.toThrow('offline')
  draft.quantity = 10
  expect((await send()).data?.quantity).toBe(pickup.quantity)
  expect((await api.prepareItemCreation(dropOff as CreateItemRequest)()).data).toEqual(item)
  verifyRetry(requests)
  for (const [index, request] of requests.entries()) {
    expect(request.method).toBe('POST')
    expect(request.url).toBe('https://example.test/items')
    expect(request.headers.get('content-type')).toContain('application/json')
    expect(await request.json()).toEqual(index < 2 ? pickup : dropOff)
  }
})
