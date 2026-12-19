import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { setupServer } from 'msw/node'
import snapshot from '../../../contracts/fixtures/map_state.json'
import history from '../../../contracts/fixtures/events_night.json'
import metrics from '../../../contracts/fixtures/night_metrics.json'
import start from '../../../contracts/fixtures/replay_start_request.json'
import { messages } from '../lib/i18n'
import { createApi } from '../lib/api'
import { consoleHandlers } from '../mocks/consoleHandlers'
import { coordinatorApi, publicApi, type Snapshot, type Change } from './api'
import { emptyFeed, parseEvent, reduceFeed } from './events'
import { validLocation, locations } from './locations'

const state = snapshot as Snapshot
const signal = new AbortController().signal

it('map_applies_events_in_ts_order, breaks ties by event_id and drops duplicates', () => {
  const initial = reduceFeed(emptyFeed(), state)
  const event = (history as Change[]).find(e => e.type === 'TASK_DELIVERED' && e.entity_id === 'tsk_03')!
  const old = { ...event, event_id: 'evt_old', ts: '2026-12-17T20:18:00Z', payload: { task: state.tasks[2] } }
  const latest = reduceFeed(initial, event)
  expect(reduceFeed(latest, event)).toBe(latest)
  const feed = reduceFeed(reduceFeed(latest,old), { ...old, event_id: 'evt_000', ts: event.ts })
  expect(feed.snapshot?.tasks[2]?.status).toBe('delivered')
  expect(feed.history.map(e => e.event_id)).toEqual([event.event_id,'evt_000','evt_old'])
  expect(feed.history[0]?.payload).toEqual({})
  expect(reduceFeed(feed,state).snapshot?.tasks[2]?.status).toBe('delivered')
  expect(reduceFeed(feed,{ ...state, generated_at: old.ts }).snapshot?.tasks[2]?.status).toBe('delivered')
})

it('buffers subscriptions before initial REST response and caps activity at 200', () => {
  const event = (history as Change[]).find(e => e.type === 'TASK_DELIVERED' && e.entity_id === 'tsk_03')!
  let feed = reduceFeed(emptyFeed(),event)
  feed = reduceFeed(feed,state)
  expect(feed.snapshot?.tasks[2]?.status).toBe('delivered')
  for (let i=0; i<300; i++) feed = reduceFeed(feed,{ ...event, event_id: 'evt_' + i })
  expect(feed.history).toHaveLength(200)
  expect(feed.snapshot?.tasks).toHaveLength(state.tasks.length)
})

it('parses AWSJSON and rejects malformed events', () => {
  const first = history[0]!
  const message = { eventId: first.event_id, entityId: first.entity_id, type: first.type,
    entityType: first.entity_type, ts: first.ts, payload: JSON.stringify(first.payload) }
  expect(parseEvent(message)).toEqual(first)
  for (const bad of [{ ts:'invalid' }, { type:'unknown' }, { payload:'{' }, { payload:'null' }]) {
    expect(parseEvent({ ...message, ...bad })).toBeUndefined()
  }
})

it('builds authorized points without stop addresses and safely handles bad coordinates', () => {
  for (const lat of [null, undefined, NaN, -91, 91]) expect(validLocation({ lat: lat as number, lng:0 })).toBe(false)
  expect(validLocation({ lat:0, lng:181 })).toBe(false)
  expect(validLocation({ lat:0, lng:0 })).toBe(true)
  const copy = messages.en
  const points = locations(state,copy,'tasks')
  expect(points[0]).toMatchObject({ lat: state.tasks[0]!.pickup.lat, lng:state.tasks[0]!.pickup.lng })
  expect(points[0]).not.toHaveProperty('address')
  expect(locations(state,copy,'mismatch').every(p => ['cases','shelter'].includes(p.layer))).toBe(true)
  expect(locations(state,copy,'hotspots')).toHaveLength(2)
  expect(locations({ ...state, cold_night:false },copy,'hotspots')).toEqual([])
})

describe('coordinator REST operations', () => {
  const origin = 'https://example.test'
  const server = setupServer(...consoleHandlers(origin))
  beforeAll(() => server.listen({ onUnhandledRequest: 'error' }))
  afterAll(() => server.close())
  const sent: Request[] = []
  const transport = createApi(origin, async req => {
    sent.push((req as Request).clone())
    return fetch(req)
  })
  const staff = coordinatorApi('fixture',transport)
  const open = publicApi(transport)
  it('retrieves metrics and private snapshots with separate auth and no caching',async () => {
    expect((await staff.me(signal)).data?.role).toBe('coordinator')
    expect((await staff.state(signal)).data).toEqual(state)
    expect(sent.at(-1)?.headers.get('authorization')).toBe('Bearer fixture')
    expect(sent.at(-1)?.cache).toBe('no-store')
    expect((await open.metrics(metrics.night_of,signal)).data).toEqual(metrics)
    expect(sent.at(-1)?.url).toContain('night_of=' + metrics.night_of)
    expect(sent.at(-1)?.headers.has('authorization')).toBe(false)
  })
  it('binds version and retry key to the coordinator action and rejects stale cancellation',async () => {
    const task = state.tasks[0]!
    const assign = staff.assign(task,'vol_05')
    expect((await assign(signal)).data?.volunteer_id).toBe('vol_05')
    expect((await assign(signal)).data?.version).toBe(1)
    expect(sent.at(-1)?.headers.get('idempotency-key')).toBe(sent.at(-2)?.headers.get('idempotency-key'))
    expect(await sent.at(-1)?.json()).toEqual({ volunteer_id:'vol_05', version:task.version })
    expect((await staff.cancel(task,'withdrawn')(signal)).response.status).toBe(409)
  })
  it('reviews a duplicate and checks demo replay progress',async () => {
    expect((await staff.review('cas_03',{action:'merge',merge_into:'cas_01'})(signal)).data?.merged_into).toBe('cas_01')
    const result = await open.start(start)(signal)
    expect(result.response.status).toBe(202)
    expect((await open.replay(result.data!.replay_id,signal)).data?.status).toBe('running')
    expect((await open.replay(result.data!.replay_id,signal)).data?.invariants?.ledger_balanced).toBe(true)
  })
})
