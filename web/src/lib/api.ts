import createClient from 'openapi-fetch'
import type { paths } from '../../../contracts/ts/api'

export function createApi(baseUrl: string, fetcher: typeof fetch = fetch) {
  const options = { baseUrl, fetch: fetcher, cache: 'no-store', referrerPolicy: 'no-referrer' } as const
  const client = createClient<paths>(options)
  // Bind a key to one logical POST. Reuse this function for retries.
  function postAction(key: string = crypto.randomUUID()) {
    const action = createClient<paths>(options)
    action.use({
      onRequest({ request }) {
        request.headers.set('Idempotency-Key', key)
      },
    })
    return action.POST
  }
  return { get: client.GET, patch: client.PATCH, postAction }
}

export const mockMode = import.meta.env.DEV &&
  (import.meta.env.MODE === 'mock' || import.meta.env.VITE_API !== 'live')

// Start interception before the first request from any route.
const transport: typeof fetch = async (input, init) => {
  if (mockMode) {
    const { startMocks } = await import('../mocks/browser')
    await startMocks()
  }
  return fetch(input, init)
}

export const api = createApi(mockMode ? '' : import.meta.env.VITE_API_URL || '', transport)
