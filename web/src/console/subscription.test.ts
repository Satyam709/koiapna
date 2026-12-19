import { afterEach, expect, it, vi } from 'vitest'
import { subscribe, subscription, type Connection } from './subscription'
import type { Change } from './api'
import events from '../../../contracts/fixtures/events_night.json'

class Socket {
  static OPEN = 1
  static all: Socket[] = []
  readyState = 1
  sent: string[] = []
  onopen?: () => void
  onmessage?: (event: {data:string}) => void
  onclose?: () => void
  constructor(readonly url: string, readonly protocols: string[]) { Socket.all.push(this) }
  send(message: string) { this.sent.push(message) }
  receive(type: string, payload?: unknown) { this.onmessage?.({data:JSON.stringify({type, payload})}) }
  close() {
    if (this.readyState !== 1) return
    this.readyState = 3
    this.onclose?.()
  }
}
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  Socket.all = []
})

it('subscribes to onMapEvent with Cognito metadata, reconnects and cleans up', () => {
  vi.useFakeTimers()
  vi.stubGlobal('window',globalThis)
  vi.stubGlobal('WebSocket',Socket)
  const states: Connection[] = []
  const feed: Change[] = []
  const stop = subscribe('https://example.test/graphql','wss://example.test/realtime','example-token',
    status => states.push(status), change => feed.push(change))
  const socket = Socket.all[0]!
  expect(socket.url).not.toContain('example-token')
  expect(socket.protocols[1]).toMatch(/^header-/)
  socket.onopen!()
  socket.receive('connection_ack',{connectionTimeoutMs:60000})
  const start = JSON.parse(socket.sent[1]!)
  expect(start.type).toBe('start')
  expect(JSON.parse(start.payload.data).query).toBe(subscription)
  expect(start.payload.extensions.authorization.Authorization).toBe('example-token')
  socket.receive('start_ack')
  const event = events[0]!
  socket.receive('data',{data:{onMapEvent:{eventId:event.event_id,entityId:event.entity_id,entityType:event.entity_type,
    type:event.type,ts:event.ts,payload:JSON.stringify(event.payload)}}})
  expect(feed).toEqual([event])
  socket.receive('error')
  expect(states).toEqual(['connecting','connected','reconnecting'])
  vi.advanceTimersByTime(1800)
  expect(Socket.all).toHaveLength(2)
  stop()
  expect(Socket.all[1]!.readyState).toBe(3)
  expect(vi.getTimerCount()).toBe(0)
})

it('uses polling if the realtime configuration is missing', () => {
  const status = vi.fn()
  subscribe('','','',status,vi.fn())()
  expect(status).toHaveBeenCalledWith('polling')
})

it('ignores late messages from a closed socket and reconnects after a missed keepalive', () => {
  vi.useFakeTimers()
  vi.stubGlobal('window', globalThis)
  vi.stubGlobal('WebSocket', Socket)
  const status = vi.fn()
  const stop = subscribe('https://example.test/graphql', 'wss://example.test/realtime', 'fixture', status, vi.fn())
  const socket = Socket.all[0]!
  socket.receive('connection_ack', { connectionTimeoutMs: 3000 })
  socket.receive('start_ack')
  vi.advanceTimersByTime(2500)
  socket.receive('ka')
  vi.advanceTimersByTime(2500)
  expect(socket.readyState).toBe(Socket.OPEN)
  vi.advanceTimersByTime(500)
  expect(socket.readyState).toBe(3)
  socket.receive('start_ack')
  expect(status).toHaveBeenLastCalledWith('reconnecting')
  vi.advanceTimersByTime(1600)
  expect(Socket.all).toHaveLength(2)
  stop()
  expect(vi.getTimerCount()).toBe(0)
})
