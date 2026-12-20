import tooLate from '../../../contracts/fixtures/error_too_late.json'
import { expect, it, beforeAll, afterAll, afterEach, beforeEach, vi } from 'vitest'
import { setupServer } from 'msw/node'
import { http, HttpResponse } from 'msw'
import { createApi } from './api'
import { runExclusive } from './exclusive'
import { offlineQueue, type Pending } from './offlineQueue'
import { actionBody, clientFor, confirmed, type Task } from '../volunteer/api'
import { volunteerHandlers } from '../mocks/volunteerHandlers'
import tasks from '../../../contracts/fixtures/tasks.json'
import conflict from '../../../contracts/fixtures/error_conflict_invalid_transition.json'
import failure from '../../../contracts/fixtures/error_internal.json'
import me from '../../../contracts/fixtures/me_volunteer.json'
import proof from '../../../contracts/fixtures/upload_proof.json'

const origin = 'https://example.test'
const owner = me.volunteer_id
const task = { ...tasks[1], volunteer_id: owner } as Task
const client = clientFor('fixture-token', createApi(origin, (req, init) => fetch(req, init)))
const server = setupServer(...volunteerHandlers(origin))
const signal = new AbortController().signal
const delivery = { proof_key: null, outcome: null, delivered_qty: 5 }
beforeAll(() => server.listen({ onUnhandledRequest: 'error' }))
// Exercise the Node 20 path even on Node versions that expose navigator.
beforeEach(() => { vi.stubGlobal('navigator', undefined) })
afterEach(() => {
  vi.unstubAllGlobals()
  server.resetHandlers()
})
afterAll(() => server.close())
function memoryStore() {
  let rows: Pending = []
  return {
    read: async () => [...rows],
    update: async (change: (rows: Pending[number][]) => Pending) => { rows = change([...rows]) },
  }
}

function queue(store = memoryStore()) {
  return offlineQueue(owner, client, store)
}

it('serializes independent queues sharing the same store without navigator', async () => {
  expect(typeof navigator).toBe('undefined')
  const store = memoryStore()
  const first = queue(store)
  const second = queue(store)
  await first.enqueue(task, 'pickup')
  const sent: string[] = []
  server.use(http.post(origin + '/tasks/:id/pickup', ({ request }) => {
    sent.push(request.headers.get('Idempotency-Key')!)
    return HttpResponse.json({ ...task, status: 'picked', version: task.version + 1 })
  }))
  const [head] = await first.read()
  const progress = vi.fn()
  const pending = first.flush(signal, progress)
  expect(first.flush(signal, progress)).toBe(pending)
  await Promise.all([pending, second.flush(signal, progress)])
  expect(sent).toEqual([head!.key])
  expect(progress).toHaveBeenCalledOnce()
  expect(await second.read()).toEqual([])
})

it('queues work by name in FIFO order and releases on failure', async () => {
  const order: string[] = []
  let release!: () => void
  const gate = new Promise<void>(resolve => { release = resolve })
  const first = runExclusive('a', async () => {
    order.push('first')
    await gate
    throw new Error('failed')
  })
  const second = runExclusive('a', () => order.push('second'))
  const third = runExclusive('a', () => order.push('third'))
  await runExclusive('b', () => order.push('independent'))
  expect(order).toEqual(['first', 'independent'])
  release()
  await expect(first).rejects.toThrow('failed')
  await Promise.all([second, third])
  expect(order).toEqual(['first', 'independent', 'second', 'third'])
})

it('uses the same browser lock for flush and discard and propagates lock failures', async () => {
  const request = vi.fn(async (_name: string, work: () => Promise<unknown>) => work())
  vi.stubGlobal('navigator', { locks: { request } })
  const q = queue()
  await q.enqueue(task, 'pickup')
  const [head] = await q.read()
  request.mockRejectedValueOnce(new Error('lock denied'))
  await expect(q.flush(signal, vi.fn())).rejects.toThrow('lock denied')
  expect(await q.read()).toEqual([head])
  await q.discard(head!.key)
  expect(await q.read()).toEqual([])
  const names = request.mock.calls.map(([name]) => name)
  expect(names[0]).toMatch(/^volunteer:/)
  expect(names[0]).toContain(owner)
  expect(names).toEqual([names[0], names[0]])
})

it('uses the authenticated identity, version and bearer header for claims', async () => {
  const requests: Request[] = []
  const api = clientFor('example', createApi(origin, async req => {
    requests.push((req as Request).clone())
    return fetch(req)
  }))
  expect((await api.me(signal)).data).toEqual(me)
  const offer = (await api.list(owner, signal)).data!.find(t => t.status === 'offered')!
  const body = actionBody(owner, offer.version)
  const result = await api.action(offer.task_id, 'claim', body, crypto.randomUUID(), signal)
  expect(confirmed(result.data!, offer.task_id, 'claim', body)).toBe(true)
  expect(requests.at(-1)!.headers.get('authorization')).toBe('Bearer example')
  expect(await requests.at(-1)!.json()).toEqual(body)
  for (const request of requests) {
    expect(request.cache).toBe('no-store')
    expect(request.referrerPolicy).toBe('no-referrer')
  }
  expect((await api.action(offer.task_id, 'claim', body, crypto.randomUUID(), signal)).response.status).toBe(409)
})

it('rejects a stale version, wrong status, different volunteer or mismatched task', () => {
  const body = actionBody(owner, task.version)
  const picked = { ...task, version: task.version + 1, status: 'picked' as const }
  for (const patch of [{ version: task.version }, { status: 'claimed' as const }, { volunteer_id: null }, { task_id: 'tsk_other' }]) {
    expect(confirmed({ ...picked, ...patch }, task.task_id, 'pickup', body)).toBe(false)
  }
})

it('offline_actions_replayed_in_order uses confirmed pickup version and resists concurrent flush', async () => {
  const q = queue()
  const versions: number[] = []
  const order: string[] = []
  server.use(http.post(origin + '/tasks/:id/:action', async ({ request, params }) => {
    const body = await request.json() as ReturnType<typeof actionBody>
    versions.push(body.version)
    order.push(String(params.action))
    return HttpResponse.json({ ...task, version: body.version + 3, status: params.action === 'pickup' ? 'picked' : 'delivered' })
  }))
  expect(await q.enqueue(task, 'deliver', delivery)).toBe(false)
  expect(await q.enqueue(task, 'pickup')).toBe(true)
  expect(await q.enqueue(task, 'pickup')).toBe(false)
  expect(await q.enqueue(task, 'deliver', delivery)).toBe(true)
  await Promise.all([q.flush(signal, () => {}), q.flush(signal, () => {})])
  expect(order).toEqual(['pickup', 'deliver'])
  expect(versions).toEqual([task.version, task.version + 3])
  expect(await q.read()).toEqual([])
})

it('preserves retry keys, client timestamps and FIFO on a transient failure', async () => {
  const q = queue()
  await q.enqueue(task, 'pickup')
  await q.enqueue(task, 'deliver', delivery)
  const keys: string[] = []
  const bodies: string[] = []
  server.use(http.post(origin + '/tasks/:id/pickup', async ({ request }) => {
    keys.push(request.headers.get('Idempotency-Key')!)
    bodies.push(await request.text())
    return HttpResponse.json(failure, { status: 500 })
  }))
  for (let i = 0; i < 2; i++) expect((await q.flush(signal, () => {})).failure).toBe('network')
  expect(keys[0]).toBeTruthy()
  expect(keys[0]).toBe(keys[1])
  expect(bodies[0]).toBe(bodies[1])
  expect(JSON.parse(bodies[0]!).client_ts).toBeTruthy()
  expect(await q.read()).toHaveLength(2)
})

it('drops conflicting pickup and dependent delivery without sending delivery', async () => {
  const q = queue()
  await q.enqueue(task, 'pickup')
  await q.enqueue(task, 'deliver', delivery)
  server.use(http.post(origin + '/tasks/:id/pickup', () => HttpResponse.json({ ...conflict, current: task }, { status: 409 })))
  const result = await q.flush(signal, () => { throw new Error('unexpected success') })
  expect(result.failure).toBe('changed')
  expect(result.task).toEqual(task)
  expect(await q.read()).toEqual([])
})

it('uploads multipart proof with a neutral filename and a stable key', async () => {
  const sent: Request[] = []
  const api = clientFor('example', createApi(origin, async req => {
    sent.push((req as Request).clone())
    return fetch(req)
  }))
  const upload = api.upload(new File(['photo'], 'personal.jpg', { type: 'image/jpeg' }))
  expect((await upload(signal)).data).toEqual(proof)
  await upload(signal)
  const image = (await sent[0]!.formData()).get('image') as File
  expect(image.name).toBe('proof.jpg')
  expect(await image.text()).toBe('photo')
  expect(sent[0]!.headers.get('Idempotency-Key')).toEqual(sent[1]!.headers.get('Idempotency-Key'))
})

it('persists only allowed delivery fields even when the object has extra properties', async () => {
  const q = queue()
  const extra = { ...delivery, token: 'private', photo: new Blob(['bytes']), address: 'private', task }
  expect(await q.enqueue({ ...task, status: 'picked' }, 'deliver', extra)).toBe(true)
  const [row] = await q.read()
  expect(row?.detail).toStrictEqual(delivery)
  expect(Object.keys(row!).sort()).toEqual(['action', 'detail', 'key', 'task', 'time', 'version'])
})

it('distinguishes an unsafe delivery from a refused pickup and keeps the queued key', async () => {
  for (const action of ['pickup', 'deliver'] as const) {
    server.use(http.post(origin + '/tasks/:id/' + action, () => HttpResponse.json(tooLate, { status: 422 })))
    const pending = queue()
    await pending.enqueue({ ...task, status: action === 'pickup' ? 'claimed' : 'picked' }, action)
    const before = await pending.read()
    expect((await pending.flush(signal, () => {})).failure).toBe(action === 'pickup' ? 'invalid' : 'unsafe')
    expect(await pending.read()).toEqual(before)
  }
})
