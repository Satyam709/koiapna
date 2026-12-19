import { http, HttpResponse } from 'msw'
import high from '../../../contracts/fixtures/report_response_high.json'
import child from '../../../contracts/fixtures/report_response_child.json'
import invalid from '../../../contracts/fixtures/error_validation.json'
import missing from '../../../contracts/fixtures/error_not_found.json'
import unsupported from '../../../contracts/fixtures/error_unsupported_media_type.json'
import large from '../../../contracts/fixtures/error_payload_too_large.json'
import { IMAGE_CONTENT_TYPES, MAX_UPLOAD_BYTES } from '../../../contracts/ts/constants'
import { coordinate, type Case, type Report } from '../features/street-report/reportApi'

export function reportHandlers(base = '') {
  // Keep only fixture data and demo status, never the uploaded file, note or coordinates.
  const examples = [high, child] as Report[]
  const cases = new Map(examples.map(example => [example.case.case_id, example.case]))
  const validation = () => HttpResponse.json(invalid, { status: 422 })
  const notFound = () => HttpResponse.json(missing, { status: 404 })

  return [
    http.post(base + '/reports', async ({ request }) => {
      const form = await request.formData().catch(() => null)
      if (!form || coordinate(String(form.get('lat')), 90) === undefined ||
          coordinate(String(form.get('lng')), 180) === undefined ||
          String(form.get('note') ?? '').length > 500) return validation()
      const image = form.get('image')
      if (image !== null) {
        if (typeof image === 'string' || !IMAGE_CONTENT_TYPES.some(type => type === image.type)) {
          return HttpResponse.json(unsupported, { status: 415 })
        }
        if (image.size > MAX_UPLOAD_BYTES) return HttpResponse.json(large, { status: 413 })
      }
      const useChild = globalThis.localStorage?.getItem('mock:report') === 'child'
      const response = structuredClone((useChild ? child : high) as Report)
      if (!image) {
        response.case.has_photo = false
        response.case.blurred_image_key = null
        response.case.triage.facts = null
        response.case.triage.reasons = []
      }
      cases.set(response.case.case_id, response.case)
      return HttpResponse.json(response, { status: 201 })
    }),
    http.post(base + '/reports/:id/dusib-handoff', async ({ params, request }) => {
      const record = cases.get(String(params.id))
      if (!record) return notFound()
      const body = await request.json().catch(() => null)
      if (!body || typeof body !== 'object' || !('channel' in body) ||
          (body.channel !== 'call' && body.channel !== 'whatsapp')) return validation()
      const now = new Date().toISOString()
      const updated: Case = { ...record, status: 'handed_to_dusib', handed_to_dusib_at: now, updated_at: now }
      cases.set(record.case_id, updated)
      return HttpResponse.json(updated)
    }),
    http.post(base + '/reports/:id/followup', async ({ params, request }) => {
      const record = cases.get(String(params.id))
      if (!record) return notFound()
      const body = await request.json().catch(() => null)
      if (!body || typeof body !== 'object' || !('answer' in body) ||
          (body.answer !== 'yes' && body.answer !== 'no' && body.answer !== 'unknown')) return validation()
      const updated: Case = { ...record, followup_answer: body.answer, updated_at: new Date().toISOString() }
      cases.set(record.case_id, updated)
      return HttpResponse.json(updated)
    }),
    http.get(base + '/media', notFound),
  ]
}
