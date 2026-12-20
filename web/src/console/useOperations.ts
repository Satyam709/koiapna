import { settings } from './settings'
import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import { mockMode } from '../lib/api'
import type { Client } from './api'
import { emptyFeed, reduceFeed } from './events'
import { subscribe, type Connection } from './subscription'

export function useOperations(client: Client, token: string) {
  const [feed, dispatch] = useReducer(reduceFeed, undefined, emptyFeed)
  const [connection, setConnection] = useState<Connection>('polling')
  const [error, setError] = useState<number>()
  const [busy, setBusy] = useState(false)
  const active = useRef<AbortController | null>(null)

  const refresh = useCallback(async () => {
    active.current?.abort()
    const controller = new AbortController()
    active.current = controller
    setBusy(true)
    try {
      const result = await client.state(AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]))
      if (controller.signal.aborted) return
      if (result.data) {
        dispatch(result.data)
        setError(undefined)
      } else setError(result.response.status)
    } catch {
      if (!controller.signal.aborted) setError(0)
    } finally {
      if (!controller.signal.aborted) setBusy(false)
    }
  }, [client])

  const denied = error === 401 || error === 403
  useEffect(() => {
    if (denied) return
    void refresh()
    const close = subscribe(settings.feed?.graphql || '', settings.feed?.realtime || '',
      mockMode ? '' : token, state => {
        setConnection(state)
        if (state === 'connected') void refresh()
      }, dispatch)
    window.addEventListener('online', refresh)
    return () => {
      active.current?.abort()
      close()
      window.removeEventListener('online', refresh)
    }
  }, [refresh, token, denied])
  useEffect(() => {
    if (denied || connection === 'connected') return
    const id = window.setInterval(refresh, 20000)
    return () => clearInterval(id)
  }, [connection, refresh, denied])
  return { ...feed, busy, error, refresh, connection, denied }
}
