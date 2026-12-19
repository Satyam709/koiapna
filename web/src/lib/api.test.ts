import { expect, it } from 'vitest'
import body from '../../../contracts/fixtures/replay_start_request.json'
import started from '../../../contracts/fixtures/replay_started.json'
import { createApi } from './api'

it('preserves a POST key across network failure and uses a fresh key for a new action', async () => {
  const keys: (string | null)[] = []
  const api = createApi('https://example.test', async input => {
    if (!(input instanceof Request)) throw new Error('Expected Request')
    keys.push(input.headers.get('Idempotency-Key'))
    if (keys.length === 1) throw new TypeError('offline')
    return Response.json(started, { status: 202 })
  })
  const send = api.postAction()
  await expect(send('/replay/start', { body })).rejects.toThrow('offline')
  expect((await send('/replay/start', { body })).data).toEqual(started)
  await api.postAction()('/replay/start', { body })
  for (const key of keys) expect(key).toMatch(/^[\da-f-]{36}$/)
  expect(keys[0]).toBe(keys[1])
  expect(keys[2]).not.toBe(keys[0])
})
