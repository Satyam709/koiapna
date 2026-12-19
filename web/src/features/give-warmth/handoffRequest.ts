import type { components } from '../../../../contracts/ts/api'
import type { CreateItemRequest } from './donationApi'
import { validatedDetails, type DonationDraft } from './donationDetails'

type Schema = components['schemas']
export type Site = Schema['Site']
export type PickupFields = Record<keyof Schema['PickupRequest'], string>
export type HandoffDraft =
  | { method: 'drop_off'; siteId: string }
  | { method: 'pickup'; fields: PickupFields }

export const emptyPickup: PickupFields = { address: '', lat: '', lng: '', slot_start: '', slot_end: '' }

// datetime-local has no zone. These inputs always represent India time, even abroad.
export function asUTC(input: string) {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(input)) return null
  const clock = new Date(input + 'Z')
  if (!Number.isFinite(clock.getTime()) || clock.toISOString().slice(0, 16) !== input) return null
  return new Date(input + '+05:30').toISOString()
}

function coordinate(value: string, limit: number) {
  return /^[+-]?(?:\d+\.?\d*|\.\d+)$/.test(value.trim()) && Math.abs(Number(value)) <= limit
}

export function pickupErrors(fields: PickupFields) {
  const start = asUTC(fields.slot_start)
  const end = asUTC(fields.slot_end)
  return {
    address: !fields.address.trim() || fields.address.trim().length > 500,
    lat: !coordinate(fields.lat, 90),
    lng: !coordinate(fields.lng, 180),
    slot_start: !start,
    slot_end: !end || (!!start && end <= start),
  }
}

export function creationRequest(
  check: Schema['ItemCheckResponse'], details: DonationDraft, draft: HandoffDraft, sites: Site[],
): CreateItemRequest | null {
  const confirmed = validatedDetails(details)
  if (!confirmed || check.decision.decision === 'reject') return null
  const base = { check_id: check.check_id, ...confirmed, notify: null }
  if (draft.method === 'drop_off') {
    if (!sites.some(site => site.kind === 'collection_point' && site.site_id === draft.siteId)) return null
    return { ...base, handoff: 'drop_off', drop_site_id: draft.siteId, pickup: null }
  }
  const fields = draft.fields
  if (Object.values(pickupErrors(fields)).some(Boolean)) return null
  return {
    ...base, handoff: 'pickup', drop_site_id: null,
    pickup: {
      address: fields.address.trim(), lat: Number(fields.lat), lng: Number(fields.lng),
      slot_start: asUTC(fields.slot_start)!, slot_end: asUTC(fields.slot_end)!,
    },
  }
}
