import { http, HttpResponse } from 'msw'
import lot from '../../../contracts/fixtures/food_lot_open.json'
import expired from '../../../contracts/fixtures/food_lot_expired.json'
import draft from '../../../contracts/fixtures/food_lot_draft.json'
import late from '../../../contracts/fixtures/error_too_late.json'
import checklist from '../../../contracts/fixtures/error_checklist_required.json'
import invalid from '../../../contracts/fixtures/error_validation.json'
import missing from '../../../contracts/fixtures/error_not_found.json'
import conflict from '../../../contracts/fixtures/error_invalid_scan.json'
import large from '../../../contracts/fixtures/error_payload_too_large.json'
import unsupported from '../../../contracts/fixtures/error_unsupported_media_type.json'
import needs from '../../../contracts/fixtures/needs.json'
import sites from '../../../contracts/fixtures/sites.json'
import received from '../../../contracts/fixtures/item_received.json'
import stock from '../../../contracts/fixtures/stock.json'
import { AUDIO_CONTENT_TYPES, MAX_UPLOAD_BYTES } from '../../../contracts/ts/constants'
import type { Need, Schema, Offer } from '../features/food/foodApi'

const bad = () => HttpResponse.json(invalid, { status: 422 })
const absent = () => HttpResponse.json(missing, { status: 404 })

export function foodHandlers(base = '') {
  const records = structuredClone(needs) as Need[]
  const ledger = structuredClone(stock)
  const scans = new Map<string, Schema['Item']>()
  const created = new Map<string, Need>()
  const scenario = () => globalThis.localStorage?.getItem('mock:food')
  return [
    http.post(base + '/food-offers/voice', async ({ request }) => {
      const audio = (await request.formData().catch(() => null))?.get('audio')
      if (!audio || typeof audio === 'string' || !audio.size) return bad()
      if (audio.size > MAX_UPLOAD_BYTES) return HttpResponse.json(large, { status: 413 })
      if (!AUDIO_CONTENT_TYPES.some(type => type === audio.type)) return HttpResponse.json(unsupported, { status: 415 })
      return HttpResponse.json(draft)
    }),
    http.post(base + '/food-offers', async ({ request }) => {
      const body = await request.json() as Offer
      if (!body.checklist_ok) return HttpResponse.json(checklist, { status: 422 })
      if (!body.dishes?.length || !Number.isInteger(body.portions) || body.portions < 1 ||
          typeof body.veg !== 'boolean' || !(Math.abs(body.lat) <= 90 && Math.abs(body.lng) <= 180) ||
          !['room_temp', 'hot_held', 'chilled'].includes(body.storage) || !Number.isFinite(Date.parse(body.cooked_at))) return bad()
      return scenario() === 'late' ? HttpResponse.json(late, { status: 422 }) : HttpResponse.json(lot, { status: 201 })
    }),
    http.get(base + '/food-offers/:id', ({ params }) => {
      const example = [lot, expired].find(value => value.offer_id === params.id)
      return example ? HttpResponse.json(example) : absent()
    }),
    http.get(base + '/needs', () => HttpResponse.json(scenario() === 'empty' ? [] : records)),
    http.post(base + '/needs', async ({ request }) => {
      const key = request.headers.get('Idempotency-Key')
      const prior = key && created.get(key)
      if (prior) return HttpResponse.json(prior, { status: 201 })
      const body = await request.json() as Schema['CreateNeedRequest']
      const site = sites.find(s => s.site_id === body.site_id)
      const example = records.find(n => n.type === body.type)
      if (!site || !example || !body.deadline) return bad()
      const next: Need = { ...example, ...body, need_id: 'ned_demo_' + records.length, org_id: site.org_id,
        lat: site.lat, lng: site.lng, status: 'open', meals_fulfilled: 0,
        items: body.items?.map(line => ({ ...line, fulfilled: 0 })) ?? null }
      records.unshift(next)
      if (key) created.set(key, next)
      return HttpResponse.json(next, { status: 201 })
    }),
    http.patch(base + '/needs/:id', async ({ request, params }) => {
      const record = records.find(n => n.need_id === params.id)
      if (!record) return absent()
      const patch = await request.json() as Schema['PatchNeedRequest']
      record.meals = patch.meals ?? record.meals
      record.deadline = patch.deadline ?? record.deadline
      record.urgency = patch.urgency ?? record.urgency
      record.note = patch.note
      record.status = patch.status ?? record.status
      if (patch.items) record.items = patch.items.map(line => ({ ...line, fulfilled:
        record.items?.find(old => old.item_type === line.item_type && old.size === line.size)?.fulfilled ?? 0 }))
      return HttpResponse.json(record)
    }),
    http.post(base + '/items/:code/scan', async ({ request, params }) => {
      if (params.code !== received.item_code) return absent()
      const body = await request.json() as Schema['ScanRequest']
      const key = request.headers.get('Idempotency-Key')
      const prior = key && scans.get(key)
      if (prior) return HttpResponse.json(prior)
      if (!sites.some(site => site.kind === 'collection_point' && site.site_id === body.site_id) ||
          (body.event !== 'received' && body.event !== 'bundled')) return bad()
      if (scenario() === 'conflict' || [...scans.values()].some(s => s.status === body.event)) {
        return HttpResponse.json(conflict, { status: 409 })
      }
      const item: Schema['Item'] = { ...received as Schema['Item'], holder_site_id: body.site_id, status: body.event }
      if (key) scans.set(key, item)
      const row = ledger.find(l => l.site_id === body.site_id && l.item_type === item.item_type && l.size === item.size)
      if (body.event === 'received' && !row && body.site_id) {
        ledger.push({ site_id: body.site_id, item_type: item.item_type, size: item.size,
          available: item.quantity, received: item.quantity, reserved: 0, delivered: 0 })
      } else if (body.event === 'received' && row) {
        row.available += item.quantity
        row.received += item.quantity
      }
      return HttpResponse.json(item)
    }),
    http.get(base + '/stock', ({ request }) => {
      const site = new URL(request.url).searchParams.get('site_id')
      return HttpResponse.json(ledger.filter(row => !site || row.site_id === site))
    }),
  ]
}
