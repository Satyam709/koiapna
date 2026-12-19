import { http, HttpResponse } from 'msw'
import { IMAGE_CONTENT_TYPES, MAX_UPLOAD_BYTES } from '../../../contracts/ts/constants'
import type { components } from '../../../contracts/ts/api'
import summary from '../../../contracts/fixtures/needs_summary.json'
import sites from '../../../contracts/fixtures/sites.json'
import accept from '../../../contracts/fixtures/item_check_accept.json'
import wash from '../../../contracts/fixtures/item_check_wash_first.json'
import review from '../../../contracts/fixtures/item_check_needs_review.json'
import reject from '../../../contracts/fixtures/item_check_reject.json'
import checked from '../../../contracts/fixtures/item_checked.json'
import tracking from '../../../contracts/fixtures/item_tracking.json'
import invalid from '../../../contracts/fixtures/error_validation.json'
import unsupported from '../../../contracts/fixtures/error_unsupported_media_type.json'
import tooLarge from '../../../contracts/fixtures/error_payload_too_large.json'
import rejected from '../../../contracts/fixtures/error_item_rejected.json'
import missing from '../../../contracts/fixtures/error_not_found.json'
import type { CreateItemRequest } from '../features/give-warmth/donationApi'
import { itemTypes } from '../features/give-warmth/donationDetails'

const checks = { accept, wash_first: wash, needs_review: review, reject }
const siteKinds = ['shelter', 'collection_point', 'outreach_point', 'van_kit'] satisfies components['schemas']['SiteKind'][]
type Decision = components['schemas']['Decision']
const validationError = () => HttpResponse.json(invalid, { status: 422 })
const notFound = () => HttpResponse.json(missing, { status: 404 })

function validCoordinate(value: unknown, limit: number) {
  return typeof value === 'number' && Math.abs(value) <= limit
}

function validDonation(body: CreateItemRequest) {
  if (!itemTypes.includes(body.item_type) ||
      !['adult', 'child'].includes(body.size) ||
      !Number.isInteger(body.quantity) || body.quantity < 1) return false
  if (body.handoff === 'drop_off') {
    return sites.some(site => site.kind === 'collection_point' && site.site_id === body.drop_site_id)
  }
  const pickup = body.pickup
  return body.handoff === 'pickup' && pickup && typeof pickup.address === 'string' &&
    pickup.address.trim().length > 0 && pickup.address.length <= 500 &&
    validCoordinate(pickup.lat, 90) && validCoordinate(pickup.lng, 180) &&
    Date.parse(pickup.slot_end) > Date.parse(pickup.slot_start)
}

// The scenario selects a REST example, independently of the photo contents.
export function giveWarmthHandlers(scenario?: Decision, origin = '') {
  const responses = new Map<string, typeof accept | typeof review>()
  return [
    http.get(origin + '/needs/summary', ({ request }) => {
      const query = new URL(request.url).searchParams
      const lat = query.get('lat')?.trim()
      const lng = query.get('lng')?.trim()
      const radius = Number(query.get('radius_km') ?? summary.radius_km)
      if (!lat || !lng || !validCoordinate(Number(lat), 90) || !validCoordinate(Number(lng), 180) ||
          !(radius > 0 && radius <= 50)) return validationError()
      return HttpResponse.json({ ...summary, radius_km: radius })
    }),

    http.post(origin + '/items/check', async ({ request }) => {
      const form = await request.formData().catch(() => null)
      const image = form?.get('image')
      if (!image || typeof image === 'string') return validationError()
      const declared = form?.get('declared_type')
      if (declared != null && !itemTypes.some(type => type === declared)) return validationError()
      if (!IMAGE_CONTENT_TYPES.some(type => type === image.type)) {
        return HttpResponse.json(unsupported, { status: 415 })
      }
      if (image.size > MAX_UPLOAD_BYTES) return HttpResponse.json(tooLarge, { status: 413 })
      const key = request.headers.get('Idempotency-Key')
      const previous = key && responses.get(key)
      if (previous) return HttpResponse.json(previous, { headers: { 'Idempotent-Replayed': 'true' } })
      const selected = scenario ?? (typeof window !== 'undefined' && window.localStorage.getItem('mock:item-check'))
      const example = selected && Object.hasOwn(checks, selected) ? checks[selected as Decision] : accept
      const response = { ...example, expires_at: new Date(Date.now() + 24 * 60 * 60 * 1000).toISOString() }
      if (key) responses.set(key, response)
      return HttpResponse.json(response)
    }),

    http.get(origin + '/sites', ({ request }) => {
      const kind = new URL(request.url).searchParams.get('kind')
      if (kind !== null && !siteKinds.some(value => value === kind)) return validationError()
      return HttpResponse.json(kind ? sites.filter(site => site.kind === kind) : sites)
    }),

    http.post(origin + '/items', async ({ request }) => {
      const input = await request.json().catch(() => null) as CreateItemRequest | null
      if (!input?.check_id) return validationError()
      const body = { ...input, quantity: input.quantity === undefined ? 1 : input.quantity }
      if (!validDonation(body)) return validationError()
      const check = Object.values(checks).find(entry => entry.check_id === body.check_id)
      if (!check) return notFound()
      if (check === reject) return HttpResponse.json(rejected, { status: 422 })
      // Only public Item fields are echoed. Never return pickup or notification details.
      return HttpResponse.json({
        ...checked,
        check_id: check.check_id,
        decision: check.decision,
        facts: check.facts,
        condition: check.facts?.condition ?? null,
        item_type: body.item_type,
        size: body.size,
        quantity: body.quantity,
        handoff: body.handoff,
        drop_site_id: body.handoff === 'drop_off' ? body.drop_site_id : null,
      }, { status: 201 })
    }),

    http.get(origin + '/items/:item_code', ({ params }) => {
      if (!/^GM-[A-Z0-9]{4}$/.test(String(params.item_code))) return validationError()
      return params.item_code === tracking.item.item_code ? HttpResponse.json(tracking) : notFound()
    }),
  ]
}
