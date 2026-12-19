import { parseEvent } from './events'
import type { Change } from './api'

export const subscription = 'subscription Coordinator { onMapEvent { eventId type entityId entityType ts payload } }'
export type Connection = 'connecting' | 'connected' | 'polling' | 'reconnecting'

export function subscribe(graphql: string, realtime: string, token: string,
  status: (state: Connection) => void, receive: (change: Change) => void) {
  const endpoint = URL.parse(graphql)
  if (!token || endpoint?.protocol !== 'https:' || URL.parse(realtime)?.protocol !== 'wss:') {
    status('polling')
    return () => {}
  }
  const authorization = { host: endpoint.host, Authorization: token }
  const protocol = 'header-' + btoa(JSON.stringify(authorization)).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '')
  let stopped = false
  let attempts = 0
  let timer: number
  let active: WebSocket | undefined
  function retry() {
    if (stopped) return
    status('reconnecting')
    timer = window.setTimeout(connect, Math.min(30000, 1000 * 2 ** attempts++) + Math.random() * 500)
  }
  function connect() {
    if (stopped) return
    let ws: WebSocket
    try { ws = new WebSocket(realtime, ['graphql-ws', protocol]) } catch { retry(); return }
    active = ws
    let limit = 15000
    const watch = () => {
      clearTimeout(timer)
      timer = window.setTimeout(() => ws.close(), limit)
    }
    watch()
    ws.onopen = () => ws.send(JSON.stringify({ type: 'connection_init' }))
    ws.onmessage = ({ data }) => {
      if (stopped || active !== ws) return
      try {
        const frame = JSON.parse(data)
        if (frame.type === 'connection_ack') {
          if (frame.payload?.connectionTimeoutMs > 0) limit = frame.payload.connectionTimeoutMs
          ws.send(JSON.stringify({ id: '1', type: 'start', payload: {
            data: JSON.stringify({ query: subscription, variables: {} }), extensions: { authorization },
          } }))
        } else if (frame.type === 'start_ack') {
          attempts = 0
          status('connected')
        } else if (frame.type === 'data') {
          const change = parseEvent(frame.payload?.data?.onMapEvent)
          if (change) receive(change)
          else return ws.close()
        } else if (['error', 'connection_error', 'complete'].includes(frame.type)) return ws.close()
        watch()
      } catch { ws.close() }
    }
    ws.onerror = () => ws.close()
    ws.onclose = () => {
      if (active !== ws) return
      active = undefined
      clearTimeout(timer)
      retry()
    }
  }
  status('connecting')
  connect()
  return () => {
    stopped = true
    clearTimeout(timer)
    if (active?.readyState === WebSocket.OPEN) active.send(JSON.stringify({ id: '1', type: 'stop' }))
    active?.close()
  }
}
