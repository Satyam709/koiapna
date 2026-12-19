import { RecordTable } from '../ui/RecordTable'
import { Panel, Notice } from '../ui/Kit'
import { useRef, useState } from 'react'
import { Link } from 'react-router'
import { TASK_ACTIONS } from '../../../contracts/ts/constants'
import { displayTime } from '../lib/time'
import { Failure } from '../features/food/Shared'
import { useSubmission } from '../lib/useSubmission'
import type { Copy } from '../lib/i18n'
import type { Client, Snapshot, Task, Incident } from './api'
import { validLocation } from './locations'

type ChangeNotice = 'saved' | 'verify' | 'conflict'
type Props = { copy: Copy; state: Snapshot; client: Client; id?: string; refresh: () => void }
type ActionProps = Props & { finish: (n: ChangeNotice) => void }

function Picker({ title, options, all, change, value }: {
  title: string; options: Record<string,string>; all: string; change: (v:string) => void; value: string
}) {
  return <label>{title}<select value={value} onChange={e => change(e.target.value)}>
    <option value="">{all}</option>
    {Object.entries(options).map(([k,v]) => <option value={k} key={k}>{v}</option>)}
  </select></label>
}

function TaskActions({ task, copy, client, state, finish }: ActionProps & { task: Task }) {
  const t = copy.desk
  const assignable = TASK_ACTIONS.assign.from.some(s => s === task.status)
  const cancellable = TASK_ACTIONS.cancel.from.some(s => s === task.status)
  const [volunteer, choose] = useState('')
  const [reason, explain] = useState('')
  const action = useRef<'assign'|'cancel'|null>(null)
  const request = useSubmission<Task>(next => {
    const matches = action.current === 'assign' ? next.status === 'claimed' && next.volunteer_id === volunteer : next.status === 'cancelled'
    finish(matches && next.task_id === task.task_id && next.version > task.version ? 'saved' : 'verify')
  })
  const [complete, done] = useState(false)
  function send(kind: 'assign'|'cancel') {
    if (request.busy) return
    if (kind !== action.current) request.reset()
    action.current = kind
    void request.submit(() => {
      const run = kind === 'assign' ? client.assign(task,volunteer) : client.cancel(task,reason.trim())
      return async signal => {
        const result = await run(signal)
        if (!signal.aborted && (result.data || result.response.status === 409)) {
          done(!!result.data)
          if (!result.data) finish('conflict')
        }
        return result
      }
    })
  }
  if (!assignable && !cancellable) return null
  return <fieldset disabled={request.busy || complete}>
    {assignable && <div className="row">
      <Picker title={t.volunteer} value={volunteer} change={v => { request.reset(); choose(v) }} all={copy.food.select}
        options={Object.fromEntries(state.volunteers.map(v => [v.volunteer_id, v.display_name + ' · ' + (v.on_shift ? t.shift : t.off)]))} />
      <button disabled={!state.volunteers.some(v => v.volunteer_id === volunteer)} onClick={() => send('assign')}>{t.assign}</button>
    </div>}
    {cancellable && <div className="row">
      <label>{t.reason}<input maxLength={500} value={reason} autoComplete="off"
        onChange={e => { request.reset(); explain(e.target.value) }} /></label>
      <button disabled={!reason.trim()} onClick={() => send('cancel')}>{t.cancel}</button>
    </div>}
    {request.busy && <p role="status">{copy.food.sending}</p>}
    {request.error !== 409 && <Failure copy={copy} request={request} />}
  </fieldset>
}

function Review({ incident, state, client, copy, finish }: ActionProps & { incident: Incident }) {
  const [target, setTarget] = useState('')
  const [done, stop] = useState(false)
  const request = useSubmission<Incident>(next => {
    stop(true)
    const matches = target === 'keep_separate' ? !next.merged_into && !next.possible_duplicate_of :
      next.status === 'merged' && next.merged_into === target
    finish(next.case_id === incident.case_id && matches ? 'saved' : 'verify')
  })
  return <fieldset disabled={done || request.busy}>
    <div className="row">
      <Picker title={copy.desk.details} all={copy.food.select} value={target} change={id => { request.reset(); setTarget(id) }}
        options={{ keep_separate: copy.desk.keep, ...Object.fromEntries(state.cases.filter(c => c.case_id !== incident.case_id)
          .map(c => [c.case_id, copy.desk.merge + ' ' + c.case_id])) }} />
      <button disabled={!target} onClick={() => request.submit(() => client.review(incident.case_id,
        target === 'keep_separate' ? { action: 'keep_separate', merge_into: null } : { action: 'merge', merge_into: target }))}>
        {request.busy ? copy.food.sending : copy.desk.review}
      </button>
    </div>
    <Failure copy={copy} request={request} />
  </fieldset>
}

export function Queues(props: Props & { cases: boolean }) {
  const { copy, state, id, cases, refresh } = props
  const t = copy.desk
  const v = copy.volunteer
  const r = copy.report
  const [query, search] = useState('')
  const [status, filter] = useState('')
  const [category, select] = useState('')
  const [site, locate] = useState('')
  const [urgency, prioritize] = useState('')
  const [sort, order] = useState('deadline')
  const [notice, setNotice] = useState<{ id: string; value: ChangeNotice }>()
  const path = cases ? '/coordinator/cases' : '/coordinator/tasks'
  const task = state.tasks.find(row => row.task_id === id)
  const incident = state.cases.find(row => row.case_id === id)
  const priorities = new Map(state.needs.map(n => [n.need_id, n.urgency]))
  const priority = (row: Task) => priorities.get(row.need_id)
  const tasks = state.tasks.filter(x => (!query || x.task_id.toLowerCase().includes(query.trim().toLowerCase())) &&
    (!category || x.kind === category) && (!site || x.pickup.site_id === site || x.drop.site_id === site) &&
    (!urgency || priority(x) === Number(urgency)) && (!status || x.status === status))
    .sort((a,b) => (sort === 'urgency' ? (priority(b) ?? 0) - (priority(a) ?? 0) : 0) ||
      Date.parse(a.deadline) - Date.parse(b.deadline))
  const reports = state.cases.filter(c => (!status || status === c.status) && (!category || c.triage.risk === category))
  const finish = (value: ChangeNotice) => { if (id) setNotice({ id, value }); refresh() }
  return <Panel className="queue">
    <h2>{cases ? t.tabs.cases : t.tabs.tasks}</h2>
    {id && <div className="selection">
      <Link to={path}>{copy.food.cancel}</Link>
      {notice?.id === id && <p role={notice.value === 'saved' ? 'status' : 'alert'}>{t[notice.value]}</p>}
      {cases && incident ? <>
        <h3>{incident.case_id} · {r.states[incident.status]}</h3>
        {incident.triage.escalate_child && <p role="alert">{r.child} · {r.escalation}</p>}
        <p>{r.risk} · {r.risks[incident.triage.risk]} · {incident.triage.score}</p>
        {incident.triage.needs_review && <strong>{r.review}</strong>}
        {!incident.has_photo && <strong>{r.unverified}</strong>}
        <ul>{incident.triage.reasons.map((text,i) => <li key={i}>{text}</li>)}</ul>
        <p>{t.reported} · {displayTime(incident.reported_at)} · {validLocation(incident) ? incident.lat + ', ' + incident.lng : t.location}</p>
        <p>{incident.note}</p>
        <p>{incident.handed_to_dusib_at ? t.tap + ' · ' + displayTime(incident.handed_to_dusib_at) : t.noTap} · {t.handoff}</p>
        {incident.followup_answer && <p>{r.follow} {r.answer[incident.followup_answer]}</p>}
        {incident.outcome && <p>{v.outcome} · {v.outcomes[incident.outcome]}</p>}
        {incident.merged_into && <p>{t.merge} {incident.merged_into}</p>}
        {incident.status === 'possible_duplicate' && <>
          <p>{r.states.possible_duplicate} · {incident.possible_duplicate_of}</p>
          <Review key={id + incident.updated_at} {...props} incident={incident} finish={finish} />
        </>}
      </> : !cases && task ? <>
        <h3>{task.task_id} · {v.states[task.status]}</h3>
        <p>{v.kinds[task.kind]} · {task.item_type && copy.donation.photo.types[task.item_type]} {task.size && copy.donation.assessment.sizes[task.size]} × {task.qty}</p>
        <p>{v.pickup} · {task.pickup.name}<br />{v.drop} · {task.drop.name}</p>
        <p>{copy.food.deadline} · {displayTime(task.deadline)} · {copy.food.urgency} {priority(task) ?? '—'}</p>
        {task.safe_until && <p>{copy.food.safe} · {displayTime(task.safe_until)}</p>}
        <p>{t.volunteer} · {task.volunteer_name ?? task.volunteer_id ?? '—'}</p>
        {task.offered_to && <p>{v.states.offered} · {task.offered_to}</p>}
        {task.receipt && <p>{copy.food.received} · {task.receipt.qty_received} · {displayTime(task.receipt.confirmed_at)}</p>}
        {task.outcome && <p>{v.outcomes[task.outcome]}</p>}
        <p>{task.explanation}</p>
        <TaskActions key={id + ':' + task.version} {...props} task={task} finish={finish} />
      </> : <p role="alert">{copy.food.missing}</p>}
    </div>}
    <div className="row filters">
      {!cases && <label>{t.search}<input type="search" value={query} onChange={e => search(e.target.value)} /></label>}
      <Picker title={copy.food.state} options={cases ? r.states : v.states} value={status} change={filter} all={copy.food.all} />
      <Picker title={cases ? r.risk : v.kind} options={cases ? r.risks : v.kinds} value={category} change={select} all={copy.food.all} />
      {!cases && <>
        <Picker title={copy.food.site} options={Object.fromEntries(state.sites.map(s => [s.site_id,s.name]))} value={site} change={locate} all={copy.food.all} />
        <Picker title={copy.food.urgency} options={{1:'1',2:'2',3:'3'}} value={urgency} change={prioritize} all={copy.food.all} />
        <label>{v.sort}<select value={sort} onChange={e => order(e.target.value)}>
          <option value="deadline">{v.deadline}</option><option value="urgency">{copy.food.urgency}</option>
        </select></label>
      </>}
    </div>
    {!(cases ? reports : tasks).length ? <Notice>{copy.food.empty}</Notice> :
      <RecordTable path={path} title={cases ? t.tabs.cases : t.tabs.tasks}
        columns={[copy.ui.record, cases ? copy.food.state : v.kind, cases ? r.risk : copy.food.state,
          cases ? t.reported : copy.food.deadline]}
        rows={cases ? reports.map(c => ({
          id: c.case_id, cells: [r.states[c.status],
            r.risks[c.triage.risk] + (c.triage.escalate_child ? ' · ' + r.child : ''), displayTime(c.reported_at)],
        })) : tasks.map(x => ({
          id: x.task_id, cells: [v.kinds[x.kind] + ' × ' + x.qty, v.states[x.status], displayTime(x.deadline)],
        }))} />}
  </Panel>
}
