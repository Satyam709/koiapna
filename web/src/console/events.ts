import { EVENT_TYPES } from '../../../contracts/ts/constants'
import type { Change, Snapshot } from './api'

export function parseEvent(input: unknown): Change | undefined {
  if (!input || typeof input !== 'object') return
  const { eventId, entityId, entityType, type, ts, payload } = input as Record<string, unknown>
  if (typeof eventId !== 'string' || !eventId || typeof entityId !== 'string' || !entityId ||
    typeof ts !== 'string' || !Number.isFinite(Date.parse(ts)) || typeof payload !== 'string' ||
    !EVENT_TYPES.some(k => k === type) || !['item','need','task','case','food_lot','stock','volunteer','system'].includes(String(entityType))) return
  try {
    const data: unknown = JSON.parse(payload)
    if (!data || typeof data !== 'object' || Array.isArray(data)) return
    return { event_id: eventId, entity_id: entityId, entity_type: entityType, ts, type, payload: data } as Change
  } catch { return }
}

export function compare(a: Change, b: Change) {
  return Date.parse(a.ts) - Date.parse(b.ts) || (a.event_id === b.event_id ? 0 : a.event_id < b.event_id ? -1 : 1)
}

function upsert<T>(rows: T[], value: unknown, event: Change, key: (item: T) => string) {
  if (!value || typeof value !== 'object' || key(value as T) !== event.entity_id) return rows
  const next = value as T
  const i = rows.findIndex(item => key(item) === event.entity_id)
  if (i < 0) return [...rows, next]
  const prev = rows[i]!
  if ('version' in value && typeof value.version === 'number' && typeof prev === 'object' && prev &&
      'version' in prev && typeof prev.version === 'number' && prev.version > value.version) return rows
  return rows.map((row, index) => i === index ? next : row)
}

function apply(s: Snapshot, e: Change): Snapshot {
  const p = e.payload
  switch (e.entity_type) {
    case 'task': return { ...s, tasks: upsert(s.tasks, p.task, e, row => row.task_id) }
    case 'case': return { ...s, cases: upsert(s.cases, p.case, e, row => row.case_id) }
    case 'volunteer': return { ...s, volunteers: upsert(s.volunteers, p.volunteer, e, row => row.volunteer_id) }
    case 'food_lot': return { ...s, food_lots: upsert(s.food_lots, p.food_lot, e, row => row.offer_id) }
    case 'need': return { ...s, needs: upsert(s.needs, p.need, e, row => row.need_id) }
    case 'stock': return { ...s, stock: upsert(s.stock, p.stock, e, row => [row.site_id, row.item_type, row.size].join('#')) }
    case 'system':
      if (e.type === 'COLD_NIGHT_ON' || e.type === 'COLD_NIGHT_OFF') return { ...s, cold_night: e.type === 'COLD_NIGHT_ON' }
  }
  return s
}

// Full entity snapshots make it safe to keep only the newest update per entity.
// The activity list keeps headers only, never private event payloads.
export type Feed = { snapshot?: Snapshot; latest: Map<string, Change>; history: Change[] }
export function emptyFeed(): Feed { return { latest: new Map(), history: [] } }
export function reduceFeed(feed: Feed, input: Snapshot | Change): Feed {
  const latest = new Map(feed.latest)
  if ('generated_at' in input) {
    const at = Date.parse(input.generated_at)
    if (feed.snapshot && at < Date.parse(feed.snapshot.generated_at)) return feed
    let snapshot = input
    for (const [key, event] of latest) {
      if (Date.parse(event.ts) <= at) latest.delete(key)
      else snapshot = apply(snapshot, event)
    }
    return { ...feed, snapshot, latest }
  }
  if (feed.history.some(e => e.event_id === input.event_id)) return feed
  const history = [{ ...input, payload: {} }, ...feed.history].sort((a,b) => compare(b,a)).slice(0, 200)
  const key = input.entity_type + ':' + input.entity_id
  const prev = latest.get(key)
  if ((prev && compare(prev, input) >= 0) || (feed.snapshot && Date.parse(input.ts) <= Date.parse(feed.snapshot.generated_at))
      || input.entity_type === 'item' || input.type.startsWith('REPLAY_')) return { ...feed, history }
  latest.set(key, input)
  return { latest, history, snapshot: feed.snapshot && apply(feed.snapshot, input) }
}
