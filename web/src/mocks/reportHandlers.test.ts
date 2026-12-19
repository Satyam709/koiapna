import { afterAll, beforeAll, expect, it } from 'vitest'
import { setupServer } from 'msw/node'
import { createApi } from '../lib/api'
import { contactUrl, coordinate, createReportApi, mediaUrl, type Report } from '../features/street-report/reportApi'
import high from '../../../contracts/fixtures/report_response_high.json'
import { reportHandlers } from './reportHandlers'

const base = 'https://example.test'
const server = setupServer(...reportHandlers(base))
beforeAll(() => server.listen({ onUnhandledRequest: 'error' }))
afterAll(() => server.close())
const signal = new AbortController().signal

it('checks coordinate boundaries and rejects missing or non-decimal input', () => {
  for (const value of ['90.1', '-91', 'NaN', ' ', '0xff', '1e2', '.']) expect(coordinate(value, 90)).toBeUndefined()
  for (const n of [-90, 90, 0, 28.3]) expect(coordinate(String(n), 90)).toBe(n)
  expect(coordinate('180', 180)).toBe(180)
  expect(coordinate('-180.1', 180)).toBeUndefined()
})

it('allows only the supplied DUSIB destinations and blurred media paths', () => {
  const contact = (high as Report).dusib
  expect(contactUrl(contact, 'call')).toBe('tel:14461')
  expect(contactUrl(contact, 'whatsapp')).toBe(contact.whatsapp_url)
  for (const whatsapp_url of ['javascript:alert()', contact.whatsapp_url + '&extra=1', contact.whatsapp_url + '#fragment', contact.whatsapp_url.replace('wa.me', 'wa.me.example.com'),
    contact.whatsapp_url.replace('919871013284', '123')]) {
    expect(contactUrl({ ...contact, whatsapp_url }, 'whatsapp')).toBeUndefined()
  }
  expect(mediaUrl('raw/face.jpg')).toBeUndefined()
  expect(mediaUrl('media/../raw/face.jpg')).toBeUndefined()
  expect(mediaUrl('media/cases/cas_01.jpg')).toContain('/media?key=media%2Fcases%2Fcas_01.jpg')
})

it('serializes a binary, strips filenames and scopes keys to each report, tap and answer', async () => {
  const requests: Request[] = []
  const api = createReportApi(createApi(base, async input => {
    requests.push((input as Request).clone())
    return fetch(input)
  }))
  const image = new File(['jpeg bytes'], 'private.jpg', { type: 'image/jpeg' })
  const report = api.report({ lat: 0, lng: -180, image, note: 'stairs' })
  const tap = api.handoff('cas_01', 'whatsapp')
  const answer = api.followup('cas_01', 'unknown')
  for (const action of [report, tap, answer]) {
    expect((await action(signal)).response.ok).toBe(true)
    await action(signal)
  }
  const form = await requests[0]!.formData()
  expect(form.get('lat')).toBe('0')
  expect(form.get('lng')).toBe('-180')
  expect(form.get('note')).toBe('stairs')
  const file = form.get('image') as File
  expect(file.name).toBe('report.jpg')
  expect(await file.text()).toBe('jpeg bytes')
  expect(await requests[2]!.json()).toEqual({ channel: 'whatsapp' })
  expect(await requests[4]!.json()).toEqual({ answer: 'unknown' })
  const keys = requests.map(r => r.headers.get('Idempotency-Key'))
  expect(new Set(keys).size).toBe(3)
  for (const i of [0, 2, 4]) {
    expect(keys[i]).toBeTruthy()
    expect(keys[i]).toBe(keys[i + 1])
  }
})

it('validates reports and handles unknown case IDs', async () => {
  const api = createReportApi(createApi(base))
  const input = { lat: 20, lng: 70 }
  for (const extra of [{ lat: 91 }, { lng: -181 }, { note: 'x'.repeat(501) }]) {
    expect((await api.report({ ...input, ...extra })(signal)).response.status).toBe(422)
  }
  expect((await api.report({ ...input, image: new File(['x'], 'x.txt') })(signal)).response.status).toBe(415)
  expect((await api.handoff('cas_unknown', 'call')(signal)).response.status).toBe(404)
  expect((await api.followup('cas_unknown', 'yes')(signal)).response.status).toBe(404)
})
