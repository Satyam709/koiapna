import { openDB, type DBSchema } from 'idb'
import { mockMode } from './api'
import { runExclusive } from './exclusive'
import { actionBody, confirmed, type Client, type Delivery, type Task } from '../volunteer/api'

type Entry = {
  key: string
  task: string
  action: 'pickup' | 'deliver'
  version: number
  time: string
  detail?: Delivery
}
export type Pending = ReadonlyArray<Entry>
type Store = {
  read: () => Promise<Entry[]>
  update: (change: (rows: Entry[]) => Entry[]) => Promise<void>
}
interface QueueDB extends DBSchema {
  pending: { key: string; value: Entry[] }
}

// Each update reads and writes inside one transaction, including dependency resolution.
function storage(scope: string): Store {
  const connect = () => openDB<QueueDB>('garmahat-actions', 1, {
    upgrade(db) { db.createObjectStore('pending') },
  })
  let connection: ReturnType<typeof connect> | undefined
  function database() {
    connection ??= connect().catch(error => { connection = undefined; throw error })
    return connection
  }
  return {
    async read() { return await (await database()).get('pending', scope) ?? [] },
    async update(change) {
      const tx = (await database()).transaction('pending', 'readwrite')
      const next = change(await tx.store.get(scope) ?? [])
      if (next.length) await tx.store.put(next, scope)
      else await tx.store.delete(scope)
      await tx.done
    },
  }
}

export type SyncResult = {
  task?: Task
  id?: string
  failure?: 'unsafe' | 'changed' | 'kit' | 'claimed' | 'missing' | 'auth' | 'invalid' | 'network' | 'limited' | 'unconfirmed'
}

export function problem(status: number, code?: string): NonNullable<SyncResult['failure']> {
  if (status === 409) return code === 'KIT_EMPTY' ? 'kit' : code === 'ALREADY_CLAIMED' ? 'claimed' : 'changed'
  if (status === 404) return 'missing'
  if (status === 401 || status === 403) return 'auth'
  if (status === 422) return 'invalid'
  if (status === 429) return 'limited'
  return 'network'
}

export function offlineQueue(owner: string, client: Pick<Client, 'action'>, testStore?: Store) {
  const scope = JSON.stringify([mockMode ? 'mock' : import.meta.env.VITE_API_URL || 'live', owner])
  const store = testStore ?? storage(scope)
  const exclusive = <T>(fn: () => Promise<T>) => runExclusive('volunteer:' + scope, fn)
  const discard = (head: string) => store.update(rows =>
    rows[0]?.key === head ? rows.filter(r => r.task !== rows[0]?.task) : rows)
  let active: Promise<SyncResult> | undefined

  async function enqueue(task: Task, action: Entry['action'], detail?: Delivery) {
    if (task.volunteer_id !== owner) return false
    if (action === 'deliver' && task.kind === 'outreach' && !detail?.outcome) return false
    const row: Entry = { key: crypto.randomUUID(), task: task.task_id, version: task.version,
      time: new Date().toISOString(), action,
      // A structural TypeScript type does not strip extra properties at runtime.
      detail: detail && {
        proof_key: detail.proof_key, outcome: detail.outcome, delivered_qty: detail.delivered_qty,
      },
    }
    let added = false
    await store.update(rows => {
      const same = rows.filter(r => r.task === row.task)
      if (same.some(r => r.action === action)) return rows
      if (action === 'pickup' ? task.status !== 'claimed' || same.length > 0 :
        task.status !== 'picked' && !same.some(r => r.action === 'pickup')) return rows
      added = true
      return [...rows, row]
    })
    return added
  }

  async function drain(signal: AbortSignal, progress: (task: Task) => void): Promise<SyncResult> {
    let last: Task | undefined
    while (!signal.aborted) {
      const [head] = await store.read()
      if (!head || signal.aborted) break
      const { task: id, action, version, time, key, detail } = head
      const body = actionBody(owner, version, detail, time)
      let result
      try {
        result = await client.action(id, action, body, key, AbortSignal.any([signal, AbortSignal.timeout(30000)]))
      } catch { return { id, failure: 'network' } }
      if (signal.aborted) break
      const { data, response, error } = result
      if (!data) {
        // Only a refused delivery establishes that the food is in hand.
        // Pickup can also return TOO_LATE based on predicted travel time.
        if (action === 'deliver' && error?.error?.code === 'TOO_LATE') return { id, failure: 'unsafe' }
        const failure = problem(response.status, error?.error?.code)
        if (response.status === 409 || response.status === 404) {
          await discard(key)
          const current = error && 'current' in error ? error.current : undefined
          return { id, failure, task: current?.task_id === id ? current : undefined }
        }
        return { id, failure }
      }
      if (!confirmed(data, id, action, body)) return { id, failure: 'unconfirmed' }
      await store.update(rows => {
        if (rows[0]?.key !== key) return rows
        // A dependent delivery uses the version returned by pickup, never a guessed increment.
        return rows.slice(1).map(r => r.task === id && action === 'pickup' ? { ...r, version: data.version } : r)
      })
      last = data
      progress(data)
    }
    return { task: last }
  }

  function flush(signal: AbortSignal, progress: (task: Task) => void) {
    active ??= exclusive(() => drain(signal, progress)).finally(() => { active = undefined })
    return active
  }
  return { enqueue, flush, read: store.read, discard: (key: string) => exclusive(() => discard(key)) }
}
