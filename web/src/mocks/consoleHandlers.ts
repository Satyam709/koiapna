import { http, HttpResponse } from 'msw'
import { TASK_ACTIONS } from '../../../contracts/ts/constants'
import me from '../../../contracts/fixtures/me_coordinator.json'
import snapshot from '../../../contracts/fixtures/map_state.json'
import metrics from '../../../contracts/fixtures/night_metrics.json'
import start from '../../../contracts/fixtures/replay_started.json'
import running from '../../../contracts/fixtures/replay_status_running.json'
import done from '../../../contracts/fixtures/replay_status_done.json'
import already from '../../../contracts/fixtures/error_replay_already_running.json'
import denied from '../../../contracts/fixtures/error_not_demo_stage.json'
import forbidden from '../../../contracts/fixtures/error_forbidden.json'
import failure from '../../../contracts/fixtures/error_internal.json'
import conflict from '../../../contracts/fixtures/error_conflict_invalid_transition.json'
import invalid from '../../../contracts/fixtures/error_validation.json'
import missing from '../../../contracts/fixtures/error_not_found.json'
import type { S, Snapshot, Task, Incident } from '../console/api'

const scenario = () => globalThis.localStorage?.getItem('mock:console')
const absent = () => HttpResponse.json(missing, { status: 404 })
const bad = () => HttpResponse.json(invalid, { status: 422 })
const failed = () => HttpResponse.json(failure, { status: 500 })

export function consoleHandlers(base = '') {
  const state = structuredClone(snapshot) as Snapshot
  const responses = new Map<string, Task | Incident>()
  let polls = 0
  return [
    http.get(base + '/me', () => {
      // Other routes use the volunteer identity from the next handler.
      if (base || (globalThis.location?.pathname.startsWith('/coordinator') && scenario() !== 'volunteer')) {
        return HttpResponse.json(me)
      }
    }),
    http.get(base + '/map/state', () => {
      if (scenario() === 'forbidden') return HttpResponse.json(forbidden, { status: 403 })
      if (scenario() === 'error') return failed()
      if (scenario() === 'empty') return HttpResponse.json({ ...state, sites: [], tasks: [], cases: [], food_lots: [], needs: [], stock: [], volunteers: [] })
      return HttpResponse.json(state)
    }),
    http.get(base + '/metrics/night', () => scenario() === 'metrics-error' ? failed() : HttpResponse.json(metrics)),
    ...(['assign','cancel'] as const).map(action => http.post(base + '/tasks/:id/' + action, async ({ request, params }) => {
      const task = state.tasks.find(t => t.task_id === params.id)
      if (!task) return absent()
      const key = request.headers.get('Idempotency-Key')
      if (key && responses.has(key)) return HttpResponse.json(responses.get(key))
      const rule = TASK_ACTIONS[action]
      const body = await request.json() as S['AssignRequest'] | S['CancelRequest']
      if (scenario() === 'conflict' || task.version !== body.version || !rule.from.some(s => s === task.status)) {
        return HttpResponse.json({ ...conflict, current: task }, { status: 409 })
      }
      const volunteer = 'volunteer_id' in body && state.volunteers.find(v => v.volunteer_id === body.volunteer_id)
      if (action === 'assign' ? !volunteer : !('reason' in body && body.reason?.trim() && body.reason.length <= 500)) return bad()
      task.volunteer_id = volunteer ? volunteer.volunteer_id : null
      task.volunteer_name = volunteer ? volunteer.display_name : null
      task.offered_to = null
      task.status = rule.to
      task.version++
      task.updated_at = state.generated_at = new Date().toISOString()
      if (key) responses.set(key, structuredClone(task))
      return HttpResponse.json(task)
    })),
    http.post(base + '/cases/:id/review', async ({ params, request }) => {
      const key = request.headers.get('Idempotency-Key')
      if (key && responses.has(key)) return HttpResponse.json(responses.get(key))
      const c = state.cases.find(row => row.case_id === params.id)
      if (!c) return absent()
      const body = await request.json() as S['CaseReviewRequest']
      if (c.status !== 'possible_duplicate' || !['merge','keep_separate'].includes(body.action)) return bad()
      if (body.action === 'merge' && !state.cases.some(row => row !== c && row.case_id === body.merge_into)) return bad()
      c.status = body.action === 'merge' ? 'merged' : 'new'
      c.merged_into = body.merge_into
      c.possible_duplicate_of = null
      c.updated_at = state.generated_at = new Date().toISOString()
      if (key) responses.set(key, structuredClone(c))
      return HttpResponse.json(c)
    }),
    http.post(base + '/replay/start', async ({ request }) => {
      const body = await request.json() as S['ReplayStartRequest']
      if (!Number.isInteger(body.speed) || body.speed < 1 || body.speed > 60 || !Number.isInteger(body.seed)) return bad()
      if (scenario() === 'not-demo') return HttpResponse.json(denied, { status: 403 })
      if (scenario() === 'running') return HttpResponse.json(already, { status: 409 })
      polls = 0
      return HttpResponse.json(start, { status: 202 })
    }),
    http.get(base + '/replay/:id', ({ params }) =>
      params.id !== start.replay_id ? absent() : HttpResponse.json(polls++ === 0 ? running : done)),
  ]
}
