import type { components, operations } from '../../../../contracts/ts/api'
import { DUSIB_HELPLINE, DUSIB_WHATSAPP } from '../../../../contracts/ts/constants'
import { api, mockMode } from '../../lib/api'

type Schemas = components['schemas']
export type Report = Schemas['ReportResponse']
export type Case = Schemas['Case']
export type Answer = Schemas['FollowupAnswer']
export type Channel = Schemas['DusibHandoffRequest']['channel']
type Form = operations['createReport']['requestBody']['content']['multipart/form-data']
type Input = Omit<Form, 'image'> & { image?: File }

export function coordinate(value: string, limit: number) {
  const n = Number(value)
  return /^[+-]?(?:\d+\.?\d*|\.\d+)$/.test(value.trim()) && Math.abs(n) <= limit ? n : undefined
}

export function contactUrl(contact: Report['dusib'], channel: Channel) {
  if (channel === 'call') return contact.call === DUSIB_HELPLINE ? 'tel:' + contact.call : undefined
  const url = URL.parse(contact.whatsapp_url)
  if (contact.whatsapp === DUSIB_WHATSAPP && url?.origin === 'https://wa.me' &&
      url.pathname === '/' + DUSIB_WHATSAPP.slice(1) && !url.username && !url.password &&
      !url.hash && url.searchParams.size === 1 &&
      url.searchParams.get('text') === contact.prefill_text) return url.href
}

export function mediaUrl(key: Case['blurred_image_key']) {
  if (!key || !/^media\/[A-Za-z0-9/_.-]{1,500}$/.test(key) || key.includes('..')) return
  const base = mockMode ? '' : import.meta.env.VITE_API_URL || ''
  return base.replace(/\/$/, '') + '/media?' + new URLSearchParams({ key })
}

export function createReportApi(client: typeof api) {
  return {
    report({ image, ...details }: Input) {
      const send = client.postAction()
      return (signal: AbortSignal) => send('/reports', {
        signal, cache: 'no-store', body: { ...details, image: image?.name },
        bodySerializer(body) {
          const form = new FormData()
          form.set('lat', String(body.lat))
          form.set('lng', String(body.lng))
          if (body.note) form.set('note', body.note)
          if (image) form.set('image', image, 'report.jpg')
          return form
        },
      })
    },
    handoff(case_id: string, channel: Channel) {
      const send = client.postAction()
      return (signal: AbortSignal) => send('/reports/{case_id}/dusib-handoff', {
        params: { path: { case_id } }, body: { channel }, signal, cache: 'no-store', keepalive: true,
      })
    },
    followup(case_id: string, answer: Answer) {
      const send = client.postAction()
      return (signal: AbortSignal) => send('/reports/{case_id}/followup', {
        params: { path: { case_id } }, body: { answer }, signal, cache: 'no-store',
      })
    },
  }
}

export const reportApi = createReportApi(api)
