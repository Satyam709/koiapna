import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { offlineQueue, type Pending, type SyncResult } from '../lib/offlineQueue'
import type { Client, Delivery, Task } from './api'

export function useQueue(owner: string, client: Client, update: (task: Task) => void) {
  const queue = useMemo(() => offlineQueue(owner, client), [client, owner])
  const [rows, setRows] = useState<Pending>([])
  const [online, setOnline] = useState(navigator.onLine)
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<SyncResult['failure'] | 'storage'>()
  const [notice, setNotice] = useState<'synced' | 'removed'>()
  const [id, setId] = useState<string>()
  const active = useRef(false)
  const controller = useRef(new AbortController())
  const channel = useRef<BroadcastChannel | null>(null)

  const run = useCallback(async (job?: () => Promise<'removed' | 'added' | 'duplicate'>) => {
    if (active.current) return
    active.current = true
    const { signal } = controller.current
    setBusy(true)
    setFailure(undefined)
    setNotice(undefined)
    setId(undefined)
    try {
      const operation = await job?.()
      if (signal.aborted) return
      if (operation === 'removed') setNotice('removed')
      else if (operation === 'duplicate') setFailure('changed')
      else if (navigator.onLine) {
        const result = await queue.flush(signal, update)
        if (signal.aborted) return
        if (result.failure) {
          setFailure(result.failure)
          setId(result.id)
          if (result.task) update(result.task)
        } else if (result.task) {
          setId(result.task.task_id)
          setNotice('synced')
        }
      }
      const pending = await queue.read()
      if (!signal.aborted) {
        setRows(pending)
        channel.current?.postMessage('refresh')
      }
    } catch {
      if (!signal.aborted) setFailure('storage')
    } finally {
      active.current = false
      if (!signal.aborted) setBusy(false)
    }
  }, [queue, update])

  useEffect(() => {
    const scope = new AbortController()
    controller.current = scope
    const reconnect = () => { setOnline(true); void run() }
    const disconnect = () => setOnline(false)
    window.addEventListener('online', reconnect)
    window.addEventListener('offline', disconnect)
    if (typeof BroadcastChannel !== 'undefined') {
      channel.current = new BroadcastChannel('garmahat-queue')
      channel.current.onmessage = () => {
        queue.read().then(next => { if (!scope.signal.aborted) setRows(next) })
          .catch(() => setFailure('storage'))
      }
    }
    void run()
    return () => {
      scope.abort()
      channel.current?.close()
      window.removeEventListener('online', reconnect)
      window.removeEventListener('offline', disconnect)
    }
  }, [queue, run])

  return {
    rows, busy, failure, notice, id, online,
    sync: () => run(),
    discard: (key: string) => run(async () => { await queue.discard(key); return 'removed' }),
    save: (task: Task, action: 'pickup' | 'deliver', detail?: Delivery) =>
      run(async () => await queue.enqueue(task, action, detail) ? 'added' : 'duplicate'),
  }
}
export type Queue = ReturnType<typeof useQueue>
