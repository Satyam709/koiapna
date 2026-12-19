import type { operations } from '../../../../contracts/ts/api'
import { api } from '../../lib/api'

type SummaryQuery = operations['getNeedsSummary']['parameters']['query']
type SitesQuery = operations['listSites']['parameters']['query']
type CheckForm = operations['checkItem']['requestBody']['content']['multipart/form-data']
export type CreateItemRequest = operations['createItem']['requestBody']['content']['application/json']

export function createDonationApi(client: typeof api) {
  return {
    getNeedsSummary(query: SummaryQuery, signal?: AbortSignal) {
      return client.get('/needs/summary', { params: { query }, signal })
    },

    listSites(query?: SitesQuery, signal?: AbortSignal) {
      return client.get('/sites', { params: { query }, signal })
    },

    trackItem(itemCode: string, signal?: AbortSignal) {
      return client.get('/items/{item_code}', {
        params: { path: { item_code: itemCode } }, signal, cache: 'no-store',
      })
    },

    // Prepare once per action. Retrying the returned function keeps the payload and key.
    prepareItemCheck(image: File, declaredType?: CheckForm['declared_type']) {
      const send = client.postAction()
      return (signal?: AbortSignal) => send('/items/check', {
        signal,
        // The generated binary field is a string. Serialize its filename and file together.
        body: { image: image.name, declared_type: declaredType },
        bodySerializer(body) {
          const form = new FormData()
          form.set('image', image, body.image)
          if (body.declared_type) form.set('declared_type', body.declared_type)
          return form
        },
      })
    },

    prepareItemCreation(request: CreateItemRequest, key?: string) {
      const send = client.postAction(key)
      const body = structuredClone(request)
      return (signal?: AbortSignal) => send('/items', { body, signal, cache: 'no-store' })
    },
  }
}

export const donationApi = createDonationApi(api)
