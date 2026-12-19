import type { components } from '../../../contracts/ts/api'
import { TASK_ACTIONS } from '../../../contracts/ts/constants'
import { api } from '../lib/api'

export type Schema = components['schemas']
export type Task = Schema['Task']
export type Action = 'claim' | 'decline' | 'release' | 'pickup' | 'deliver'
export type Body = Schema['TaskActionRequest']
export type Delivery = Pick<Body, 'proof_key' | 'outcome' | 'delivered_qty'>

export function actionBody(volunteer_id: string, version: number, detail?: Delivery, client_ts: string | null = null): Body {
  return { volunteer_id, version, lat: null, lng: null, client_ts, proof_key: null, outcome: null, delivered_qty: null, ...detail }
}

export function confirmed(task: Task, id: string, action: Action, body: Body) {
  const expected = TASK_ACTIONS[action].to
  if (task.task_id !== id || task.version <= body.version) return false
  if (action === 'decline') return task.offered_to !== body.volunteer_id
  return task.status === expected && (action === 'release' ? task.volunteer_id === null : task.volunteer_id === body.volunteer_id)
}

export function clientFor(token: string, client = api) {
  const headers = token ? { Authorization: 'Bearer ' + token } : {}
  const options = { headers, cache: 'no-store' as const }
  return {
    me: (signal: AbortSignal) => client.get('/me', { ...options, signal }),
    list: (volunteer_id: string, signal: AbortSignal) =>
      client.get('/tasks', { ...options, signal, params: { query: { volunteer_id } } }),
    get: (task_id: string, signal: AbortSignal) =>
      client.get('/tasks/{task_id}', { ...options, signal, params: { path: { task_id } } }),
    action(task_id: string, action: Action, body: Body, key: string, signal: AbortSignal) {
      return client.postAction(key)(`/tasks/{task_id}/${action}`, {
        ...options, signal, body, params: { path: { task_id } },
      })
    },
    upload(image: File) {
      const send = client.postAction()
      return (signal: AbortSignal) => send('/uploads/proof', {
        ...options, signal, body: { image: 'proof.jpg' },
        bodySerializer() {
          const data = new FormData()
          data.set('image', image, 'proof.jpg')
          return data
        },
      })
    },
  }
}
export type Client = ReturnType<typeof clientFor>
