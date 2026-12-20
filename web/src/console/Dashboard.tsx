import { Assistant } from './Assistant'
import { Badge, Button, Icon, Panel, Notice, Field } from '../ui/Kit'
import { useEffect, useMemo, useState } from 'react'
import { Link, NavLink, useParams } from 'react-router'
import { mockMode } from '../lib/api'
import { StaffAccess } from '../lib/StaffAccess'
import type { Copy } from '../lib/i18n'
import { displayTime } from '../lib/time'
import { useLoad } from '../features/give-warmth/useLoad'
import { asUTC } from '../features/give-warmth/handoffRequest'
import { coordinatorApi, type Change, type Client } from './api'
import { compare } from './events'
import { useOperations } from './useOperations'
import { Metrics } from './Metrics'
import { MapView } from './MapView'
import { Queues } from './Queues'
import './console.css'

function Activity({ copy, history }: { copy: Copy; history: Change[] }) {
  const [example, set] = useState<Change[]>([])
  const [type, choose] = useState('')
  const [from, start] = useState('')
  const [to, end] = useState('')
  useEffect(() => {
    if (mockMode) void import('../../../contracts/fixtures/events_night.json')
      .then(m => set([...(m.default as Change[])].sort((a,b) => compare(b,a))))
  }, [])
  const events = mockMode ? example : history
  const t = copy.desk
  const begin = asUTC(from)
  const finish = asUTC(to)
  const visible = events.filter(e => (!type || type === e.type) && (!begin || Date.parse(e.ts) >= Date.parse(begin)) &&
    (!finish || Date.parse(e.ts) <= Date.parse(finish)))
  return <Panel className="activity">
    <h2>{t.tabs.events}</h2><p>{mockMode ? t.examples : t.activity}</p>
    <div className="row">
      <label>{t.event}<select value={type} onChange={e => choose(e.target.value)}>
        <option value="">{copy.food.all}</option>
        {[...new Set(events.map(e => e.type))].sort().map(value => <option key={value}>{value}</option>)}
      </select></label>
      <Field label={t.from} type="datetime-local" value={from} onChange={e => start(e.target.value)} />
      <Field label={t.to} type="datetime-local" value={to} onChange={e => end(e.target.value)} />
    </div>
    {!visible.length && <p role="status">{copy.food.empty}</p>}
    <ol>{visible.map(e => <li key={e.event_id}>{displayTime(e.ts)} · {e.type} · {e.entity_id} · {e.event_id}</li>)}</ol>
  </Panel>
}

function Operations({ copy, client, token }: { copy: Copy; client: Client; token: string }) {
  const { view = 'overview', id } = useParams()
  const { snapshot: state, history, busy, error, refresh, connection, denied } = useOperations(client,token)
  const t = copy.desk
  const [revision, bump] = useState(0)
  return <>
    <nav className="tabs" aria-label={t.title}>{Object.entries(t.tabs).map(([k,label]) =>
      <NavLink key={k} end={k === 'overview'} to={k === 'overview' ? '/coordinator' : '/coordinator/' + k}><Icon name={k === 'cases' ? 'pin' : k === 'overview' ? 'grid' : k === 'tasks' ? 'list' : 'activity'} size={17} />{label}</NavLink>)}</nav>
    <div className="row sync">
      {!denied && <span role="status">{t.connections[connection]}</span>}
      {state && !denied && <span>{t.snapshot} · {displayTime(state.generated_at)}</span>}
      {state?.cold_night && !denied && <Badge>{t.cold}</Badge>}
      <Button icon="refresh" aria-live="polite" disabled={busy} onClick={() => { void refresh(); bump(n => n + 1) }}>{busy ? copy.food.loading : t.refresh}</Button>
    </div>
    {error !== undefined && <p role="alert">{denied ? t.denied : copy.food.failed}</p>}
    {!denied && state && <>
      <Assistant copy={copy} token={token} />
      <div className="alerts" aria-live="polite" aria-relevant="additions">
        {state.tasks.filter(row => row.status === 'escalated').map(row =>
          <Link key={row.task_id} to={'/coordinator/tasks/' + row.task_id}>{copy.volunteer.states.escalated} · {row.task_id}</Link>)}
        {state.cases.filter(c => c.triage.escalate_child && !['closed','merged'].includes(c.status)).map(c =>
          <Link key={c.case_id} to={'/coordinator/cases/' + c.case_id}>{copy.report.child} · {c.case_id}</Link>)}
      </div>
      {view === 'overview' ? <>
        <Metrics copy={copy} revision={revision} />
        <MapView copy={copy} state={state} />
      </> : view === 'tasks' || view === 'cases' ?
        <Queues key={view} cases={view === 'cases'} copy={copy} client={client} state={state} id={id} refresh={refresh} /> :
        view === 'events' ? <Activity copy={copy} history={history} /> : <p>{copy.missing}</p>}
    </>}
  </>
}

function Gate({ copy, token }: { copy: Copy; token: string }) {
  const client = useMemo(() => coordinatorApi(token), [token])
  const { resource, retry } = useLoad(client.me)
  if (resource.status === 'loading') return <Notice>{copy.food.loading}</Notice>
  if (resource.status !== 'ready') return <>
    <p role="alert">{[401,403].includes(resource.httpStatus ?? 0) ? copy.desk.denied : copy.food.failed}</p>
    <button onClick={retry}>{copy.retry}</button>
  </>
  return resource.data.role === 'coordinator' ? <Operations copy={copy} token={token} client={client} /> :
    <p role="alert">{copy.desk.denied}</p>
}

export default function Dashboard({ copy }: { copy: Copy }) {
  return <main className="desk">
    <div className="row desk-title">
      <Link to="/">{copy.home}</Link>
      <h1>{copy.desk.title}</h1>
      {mockMode && <Badge>{copy.mock}</Badge>}
      <Link className="donate-link" to="/replay"><Icon name="activity" size={17} />{copy.desk.replay}</Link>
    </div>
    <StaffAccess copy={copy}>{token => <Gate copy={copy} token={token} />}</StaffAccess>
  </main>
}
