import type { components } from '../../../contracts/ts/api'
import { api } from '../lib/api'

export type S = components['schemas']
export type Snapshot = S['MapState']
export type Task = S['Task']
export type Incident = S['Case']
export type Change = S['Event']

export function coordinatorApi(token: string, client = api) {
  const options = { cache: 'no-store' as const, headers: token ? { Authorization: 'Bearer ' + token } : {} }
  return {
    me: (signal: AbortSignal) => client.get('/me', { ...options, signal }),
    state: (signal: AbortSignal) => client.get('/map/state', { ...options, signal }),
    assign(task: Task, volunteer_id: string) {
      const post = client.postAction()
      return (signal: AbortSignal) => post('/tasks/{task_id}/assign', {
        ...options, signal, params: { path: { task_id: task.task_id } }, body: { volunteer_id, version: task.version },
      })
    },
    cancel(task: Task, reason: string) {
      const post = client.postAction()
      return (signal: AbortSignal) => post('/tasks/{task_id}/cancel', {
        ...options, signal, params: { path: { task_id: task.task_id } }, body: { reason, version: task.version },
      })
    },
    review(case_id: string, body: S['CaseReviewRequest']) {
      const post = client.postAction()
      return (signal: AbortSignal) => post('/cases/{case_id}/review', {
        ...options, signal, params: { path: { case_id } }, body,
      })
    },
  }
}
export type Client = ReturnType<typeof coordinatorApi>

export function publicApi(client = api) {
  return {
    metrics: (night: string, signal: AbortSignal) => client.get('/metrics/night', {
      signal, cache: 'no-store', params: { query: night ? { night_of: night } : {} },
    }),
    start(body: S['ReplayStartRequest']) {
      const post = client.postAction()
      return (signal: AbortSignal) => post('/replay/start', { signal, cache: 'no-store', body })
    },
    replay: (replay_id: string, signal: AbortSignal) => client.get('/replay/{replay_id}', {
      params: { path: { replay_id } }, cache: 'no-store', signal,
    }),
  }
}
export const publicClient = publicApi()
