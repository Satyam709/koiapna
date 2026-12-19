import type { components } from '../../../../contracts/ts/api'
import { api } from '../../lib/api'
import { asUTC } from '../give-warmth/handoffRequest'
import { coordinate } from '../street-report/reportApi'

export type Schema = components['schemas']
export type Need = Schema['Need']
export type Offer = Schema['CreateFoodOfferRequest']
export type Scan = Extract<Schema['ScanEvent'], 'received' | 'bundled'>
export type FoodFields = {
  dishes: string; portions: string; veg: '' | 'yes' | 'no'; storage: Schema['Storage'] | ''
  lat: string; lng: string; address: string; cooked_at: string; pickup_by: string; checklist_ok: boolean
}

export const validCode = (code: string) => /^GM-[A-Z0-9]{4}$/.test(code)
export const localTime = (iso: string) => new Date(Date.parse(iso) + 330 * 60000).toISOString().slice(0, 16)
export const displayTime = (iso: string) => localTime(iso).replace('T', ' ') + ' IST'

export function makeOffer(f: FoodFields, draft_id: string | null): Offer | undefined {
  const dishes = f.dishes.split(/[,\n]/).map(d => d.trim())
  const lat = coordinate(f.lat, 90)
  const lng = coordinate(f.lng, 180)
  const cooked_at = asUTC(f.cooked_at)
  const pickup_by = asUTC(f.pickup_by)
  if (dishes.some(d => !d || d.length > 500) || lat === undefined || lng === undefined ||
      !Number.isSafeInteger(Number(f.portions)) || Number(f.portions) < 1 || !f.veg || !f.storage ||
      !cooked_at || (f.pickup_by && !pickup_by) || !f.checklist_ok || f.address.length > 500) return
  return { dishes, portions: Number(f.portions), veg: f.veg === 'yes', storage: f.storage,
    lat, lng, address: f.address.trim() || null, cooked_at, pickup_by, checklist_ok: true, draft_id, notify: null }
}

export function foodClient(client: typeof api, token = '') {
  const auth = token ? { Authorization: 'Bearer ' + token } : {}
  const staff = { headers: auth, cache: 'no-store' as const }
  return {
    offer(body: Offer) {
      const post = client.postAction()
      return (signal: AbortSignal) => post('/food-offers', { body, signal, cache: 'no-store' })
    },
    status(offer_id: string, signal: AbortSignal) {
      return client.get('/food-offers/{offer_id}', { params: { path: { offer_id } }, signal, cache: 'no-store' })
    },
    draft(audio: File) {
      const post = client.postAction()
      return (signal: AbortSignal) => post('/food-offers/voice', {
        signal, body: { audio: audio.name }, bodySerializer() {
          const form = new FormData()
          form.set('audio', audio)
          return form
        },
      })
    },
    needs(signal: AbortSignal) {
      return client.get('/needs', { ...staff, signal })
    },
    create(body: Schema['CreateNeedRequest']) {
      const post = client.postAction()
      return (signal: AbortSignal) => post('/needs', { ...staff, signal, body })
    },
    edit(need_id: string, body: Schema['PatchNeedRequest']) {
      return (signal: AbortSignal) => client.patch('/needs/{need_id}', {
        ...staff, signal, params: { path: { need_id } }, body,
      })
    },
    scan(item_code: string, site_id: string, event: Scan) {
      const post = client.postAction()
      return (signal: AbortSignal) => post('/items/{item_code}/scan', {
        ...staff, signal, params: { path: { item_code } },
        body: { site_id, event, reason: null, volunteer_id: null, task_id: null },
      })
    },
    stock(site_id: string, signal: AbortSignal) {
      return client.get('/stock', { ...staff, signal, params: { query: { site_id } } })
    },
  }
}
export type Client = ReturnType<typeof foodClient>
export const food = foodClient(api)
