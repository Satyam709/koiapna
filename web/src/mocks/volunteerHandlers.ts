import { http, HttpResponse } from 'msw'
import { runExclusive } from '../lib/exclusive'
import { IMAGE_CONTENT_TYPES, MAX_UPLOAD_BYTES, TASK_ACTIONS } from '../../../contracts/ts/constants'
import me from '../../../contracts/fixtures/me_volunteer.json'
import tasks from '../../../contracts/fixtures/tasks.json'
import proof from '../../../contracts/fixtures/upload_proof.json'
import claimed from '../../../contracts/fixtures/task_claimed.json'
import taken from '../../../contracts/fixtures/error_conflict_already_claimed.json'
import changed from '../../../contracts/fixtures/error_conflict_invalid_transition.json'
import empty from '../../../contracts/fixtures/error_conflict_kit_empty.json'
import missing from '../../../contracts/fixtures/error_not_found.json'
import invalid from '../../../contracts/fixtures/error_validation.json'
import large from '../../../contracts/fixtures/error_payload_too_large.json'
import unsupported from '../../../contracts/fixtures/error_unsupported_media_type.json'
import failure from '../../../contracts/fixtures/error_internal.json'
import type { Action, Body, Task } from '../volunteer/api'

const absent = () => HttpResponse.json(missing, { status: 404 })
const bad = () => HttpResponse.json(invalid, { status: 422 })
const failed = () => HttpResponse.json(failure, { status: 500 })
const scenario = () => globalThis.localStorage?.getItem('mock:volunteer')
type Change = Pick<Task, 'status' | 'version' | 'outcome' | 'proof_key' | 'offered_to' | 'volunteer_id' | 'updated_at'>
type Replay = { key: string; change: Change }

// Only synthetic fixture changes are shared across demo tabs. Never store requests,
// photos, coordinates, names, or credentials.
export function volunteerHandlers(base = '') {
  const memory = new Map<string, Replay[]>()
  const read = (id: string): Replay[] => {
    const value = globalThis.localStorage?.getItem('mock:actions:' + id)
    return value ? JSON.parse(value) : memory.get(id) ?? []
  }
  function example(source: Task, change?: Change): Task {
    const offered = source.status === 'offered'
    const result = { ...source, offered_to: offered ? me.volunteer_id : null,
      volunteer_id: offered ? null : me.volunteer_id, ...change }
    result.volunteer_name = result.volunteer_id ? me.display_name : null
    return result
  }
  const list = () => (tasks as Task[]).map(t => example(t, read(t.task_id).at(-1)?.change))
  const actions: Action[] = ['claim', 'decline', 'release', 'pickup', 'deliver']
  return [
    http.get(base + '/me', () => HttpResponse.json(me)),
    http.get(base + '/tasks', ({ request }) => {
      if (scenario() === 'error') return failed()
      const query = new URL(request.url).searchParams
      const owner = query.get('volunteer_id')
      const status = query.get('status')
      return HttpResponse.json(scenario() === 'empty' ? [] : list().filter(task =>
        (!owner || task.offered_to === owner || task.volunteer_id === owner) && (!status || task.status === status)))
    }),
    http.get(base + '/tasks/:id', ({ params }) => {
      const task = list().find(t => t.task_id === params.id)
      return task ? HttpResponse.json(task) : absent()
    }),
    http.post(base + '/uploads/proof', async ({ request }) => {
      if (scenario() === 'upload-error') return failed()
      const file = (await request.formData().catch(() => null))?.get('image')
      if (!file || typeof file === 'string' || !file.size) return bad()
      if (file.size > MAX_UPLOAD_BYTES) return HttpResponse.json(large, { status: 413 })
      if (!IMAGE_CONTENT_TYPES.some(t => t === file.type)) return HttpResponse.json(unsupported, { status: 415 })
      return HttpResponse.json(proof, { status: 201 })
    }),
    ...actions.map(action => http.post(base + '/tasks/:id/' + action, async ({ request, params }) => {
      const body = await request.json().catch(() => null) as Body | null
      const key = request.headers.get('Idempotency-Key')
      const source = (tasks as Task[]).find(t => t.task_id === params.id)
      if (!source) return absent()
      if (!body || body.volunteer_id !== me.volunteer_id || !Number.isInteger(body.version)) return bad()
      const apply = () => {
        const history = read(source.task_id)
        const replay = history.find(r => r.key === key)
        if (replay) return HttpResponse.json(example(source, replay.change))
        const current = example(source, history.at(-1)?.change)
        const rule = TASK_ACTIONS[action]
        const mode = scenario()
        if (mode === 'fail-' + action) return failed()
        if (mode === 'expired') return HttpResponse.json({ ...changed, current: {
          ...current, status: 'expired', offered_to: null, version: current.version + 1,
        } }, { status: 409 })
        if (mode === 'taken' && action === 'claim') return HttpResponse.json({ ...taken,
          current: { ...claimed, volunteer_id: source.offered_to, volunteer_name: null },
        }, { status: 409 })
        if (mode === 'kit' && action === 'deliver') return HttpResponse.json({ ...empty, current }, { status: 409 })
        if (mode === 'conflict' || current.version !== body.version || !rule.from.some(s => s === current.status)) {
          const fixture = action === 'claim' && current.status === 'claimed' ? taken : changed
          return HttpResponse.json({ ...fixture, current }, { status: 409 })
        }
        if (action === 'deliver' && current.kind === 'outreach' && !body.outcome) return bad()
        const change: Change = {
          status: rule.to ?? current.status, version: current.version + 1,
          volunteer_id: action === 'release' || action === 'decline' ? null : me.volunteer_id,
          offered_to: null, proof_key: body.proof_key ? proof.key : null, outcome: body.outcome,
          updated_at: new Date().toISOString(),
        }
        if (key) {
          const next = [...history, { key, change }]
          if (globalThis.localStorage) localStorage.setItem('mock:actions:' + source.task_id, JSON.stringify(next))
          else memory.set(source.task_id, next)
        }
        return HttpResponse.json(example(source, change))
      }
      return runExclusive('mock:' + source.task_id, apply)
    })),
  ]
}
