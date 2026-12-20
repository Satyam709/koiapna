import { unsafeMeal } from './foodSafety'
import { Badge, Button, Dialog, Notice, Toast } from '../ui/Kit'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams } from 'react-router'
import { mockMode } from '../lib/api'
import { StaffAccess } from '../lib/StaffAccess'
import { problem } from '../lib/offlineQueue'
import type { Copy } from '../lib/i18n'
import { useLoad } from '../features/give-warmth/useLoad'
import { displayTime } from '../lib/time'
import { clientFor, type Client, type Task } from './api'
import { Actions, type Context } from './Actions'
import { useQueue, type Queue } from './useQueue'
import './volunteer.css'

function QueuePanel({ queue, copy }: { queue: Queue; copy: Copy }) {
  const t = copy.volunteer
  const head = queue.rows[0]
  const dialog = useRef<HTMLDialogElement>(null)
  const panel = useRef<HTMLElement>(null)
  return <aside ref={panel} tabIndex={-1} aria-label={t.queued} aria-live="polite">
    {!queue.online && <p>{t.offline}</p>}
    {queue.busy && <p role="status">{t.syncing}</p>}
    {queue.notice && <Toast>{t[queue.notice]} {queue.id}</Toast>}
    {queue.failure && <p role="alert">{t.failed} · {queue.id} {t[queue.failure]}</p>}
    {head && <>
      <strong>{t.queued}</strong>
      <ol>{queue.rows.map(row => <li key={row.key}>
        {row.task} · {row.action === 'pickup' ? t.pickup : t.drop} · {displayTime(row.time)}
      </li>)}</ol>
    </>}
    {(head || queue.failure === 'storage') && <button disabled={queue.busy || !queue.online} onClick={queue.sync}>{t.sync}</button>}
    {head && queue.failure && <div key={head.key}>
      <button disabled={queue.busy} onClick={() => dialog.current?.showModal()}>{t.discard} · {head.task}</button>
      <Dialog dialogRef={dialog} title={t.discard + ' · ' + head.task + '?'}>
        <h2 id="discard-title">{t.discard} · {head.task}?</h2>
        <button onClick={() => dialog.current?.close()}>{copy.cancel}</button>
        <button disabled={queue.busy} onClick={() => {
          dialog.current?.close()
          panel.current?.focus()
          void queue.discard(head.key)
        }}>{t.discard}</button>
      </Dialog>
    </div>}
  </aside>
}

export function remaining(deadline: string, now: number) {
  const seconds = Math.max(0, Math.ceil((Date.parse(deadline) - now) / 1000))
  return [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
    .map(n => String(n).padStart(2, '0')).join(':')
}

function useClock(enabled: boolean) {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    if (!enabled) return
    const tick = () => setNow(Date.now())
    const timer = window.setInterval(tick, 1000)
    document.addEventListener('visibilitychange', tick)
    return () => { clearInterval(timer); document.removeEventListener('visibilitychange', tick) }
  }, [enabled])
  return now
}

function Deadline({ task, copy, now }: { task: Task; copy: Copy; now: number }) {
  return <p role="timer">{Date.parse(task.deadline) <= now ? copy.volunteer.past :
    copy.volunteer.due + ' · ' + remaining(task.deadline, now)}</p>
}

function Card({ task, copy, detail, pickupRecorded }: {
  task: Task; copy: Copy; detail?: Context; pickupRecorded: boolean
}) {
  const now = useClock(!!detail || task.kind === 'meals')
  const unsafe = unsafeMeal(task, pickupRecorded, now)
  const t = copy.volunteer
  const assigned = detail && task.volunteer_id === detail.owner
  return <article className="donation-card">
    <small>{task.task_id} · {t.states[task.status]}</small>
    <h2>{t.kinds[task.kind]} · {task.qty}</h2>
    {unsafe && <p className="unsafe-meal" role="alert">{t.unsafe}</p>}
    {task.item_type && <strong>{copy.donation.photo.types[task.item_type]} {task.size && copy.donation.assessment.sizes[task.size]}</strong>}
    <p>{copy.food.deadline} · {displayTime(task.deadline)}</p>
    {task.safe_until && <p>{copy.food.safe} · {displayTime(task.safe_until)}</p>}
    {task.status === 'offered' && <p>{t.offer}</p>}
    {detail && ['offered','claimed','picked'].includes(task.status) && <Deadline now={now} copy={copy} task={task} />}
    {detail && <p>{t.private}</p>}
    <ol className="stops">
      {(['pickup', 'drop'] as const).map(k => <li key={k}>
        <strong>{t[k]}</strong> · {task[k].name}
        {detail && <div>{assigned && task[k].address && <div>{task[k].address}</div>}
          {task[k].lat}, {task[k].lng}</div>}
      </li>)}
    </ol>
    {detail ? <>
      {task.item_codes.length > 0 && <p>{task.item_codes.join(', ')}</p>}
      <h3>{t.why}</h3><p>{task.explanation}</p>
      {task.outcome && <p>{t.outcomes[task.outcome]}</p>}
      {!unsafe && <Actions {...detail} />}
    </> : <Link className="donate-link" to={'/volunteer/' + task.task_id}>{t.details} · {task.task_id}</Link>}
  </article>
}

function Board({ copy, client, owner }: { copy: Copy; client: Client; owner: string }) {
  const { taskId } = useParams()
  const t = copy.volunteer
  const [tasks, setTasks] = useState<Task[]>([])
  const [filter, filterBy] = useState('')
  const [kind, category] = useState('')
  const [sort, sortBy] = useState('deadline')
  const [refresh, reload] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, fail] = useState<number>()
  const [notice, message] = useState<Parameters<Context['message']>[0]>()
  const update = useCallback((next: Task) => setTasks(old => {
    const current = old.find(task => task.task_id === next.task_id)
    if (current && current.version > next.version) return old
    return [...old.filter(task => task.task_id !== next.task_id), next]
  }), [])
  const queue = useQueue(owner, client, update)
  // An expired task has no pickup timestamp. Retain observed custody only
  // for this board session, including a locally confirmed offline pickup.
  const [picked, remember] = useState<Set<string>>(() => new Set())
  useEffect(() => {
    const ids = tasks.filter(task => task.kind === 'meals' && task.volunteer_id === owner &&
      task.status === 'picked').map(task => task.task_id)
    for (const row of queue.rows) {
      if (row.action === 'deliver') ids.push(row.task)
    }
    if (ids.some(id => !picked.has(id))) remember(new Set([...picked, ...ids]))
  }, [tasks, owner, picked, queue.rows])
  const recorded = (task: Task) => task.volunteer_id === owner && (picked.has(task.task_id) ||
    queue.rows.some(row => row.task === task.task_id && row.action === 'pickup'))
  useEffect(() => {
    const controller = new AbortController()
    let revision = 0
    setLoading(navigator.onLine)
    fail(undefined)
    message(undefined)
    async function load(attempt: number) {
      const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(15000)])
      if (taskId && !/^tsk_[0-9A-Za-z_]{2,40}$/.test(taskId)) return fail(404)
      if (!navigator.onLine) return
      const { response, data } = taskId ? await client.get(taskId, signal) : await client.list(owner, signal)
      if (controller.signal.aborted || attempt !== revision) return
      if (!data) return fail(response.status)
      if (Array.isArray(data)) {
        setTasks(old => data.map(item => old.find(prev => prev.task_id === item.task_id && prev.version > item.version) ?? item))
      } else if (data.task_id === taskId) update(data)
      else fail(404)
    }
    const fetchTasks = async () => {
      const attempt = ++revision
      try {
        await load(attempt)
      } catch {
        if (!controller.signal.aborted && attempt === revision) fail(0)
      } finally {
        if (!controller.signal.aborted && attempt === revision) setLoading(false)
      }
    }
    void fetchTasks()
    const reconnect = () => { fail(undefined); void fetchTasks() }
    window.addEventListener('online', reconnect)
    return () => {
      controller.abort()
      window.removeEventListener('online', reconnect)
    }
  }, [taskId, client, owner, refresh, update])

  const current = tasks.find(task => task.task_id === taskId)
  const visible = tasks.filter(task => {
    const offered = task.status === 'offered' && task.offered_to === owner
    const assigned = task.volunteer_id === owner
    return (filter === 'available' ? offered : filter === 'mine' ? assigned : offered || assigned) &&
      (!kind || task.kind === kind)
  }).sort((a,b) => sort === 'deadline' ? Date.parse(a.deadline) - Date.parse(b.deadline) :
    Date.parse(b.updated_at) - Date.parse(a.updated_at))
  return <>
    <QueuePanel copy={copy} queue={queue} />
    <div className="toolbar">
      {taskId && <Link to="/volunteer">{t.list}</Link>}
      <Button icon="refresh" disabled={loading || queue.busy || !queue.online} onClick={() => reload(n => n + 1)}>
        {error !== undefined ? copy.retry : t.refresh}
      </Button>
    </div>
    {notice && <p role={notice === 'released' || notice === 'declined' ? 'status' : 'alert'}>{t[notice]}</p>}
    {loading ? <p role="status">{copy.food.loading}</p> : error !== undefined ?
      <p role="alert">{t[problem(error)]}</p> : taskId ? current ?
        <Card pickupRecorded={recorded(current)} key={current.task_id} task={current} copy={copy} detail={{ task: current, copy, owner, client, queue, message, update }} />
        : <p role="alert">{t.missing}</p> : <>
      <div className="filter-bar">
        <label>{copy.food.state}<select value={filter} onChange={e => filterBy(e.target.value)}>
          <option value="">{t.list}</option><option value="available">{t.available}</option><option value="mine">{t.mine}</option>
        </select></label>
        <label>{t.kind}<select value={kind} onChange={e => category(e.target.value)}>
          <option value="">{copy.food.all}</option>
          {Object.entries(t.kinds).map(([k,v]) => <option key={k} value={k}>{v}</option>)}
        </select></label>
        <label>{t.sort}<select value={sort} onChange={e => sortBy(e.target.value)}>
          <option value="deadline">{t.deadline}</option><option value="recent">{t.recent}</option>
        </select></label>
      </div>
      {!visible.length && <Notice>{copy.food.empty}</Notice>}
      <div className="task-grid">{visible.map(task => <Card pickupRecorded={recorded(task)} task={task} key={task.task_id} copy={copy} />)}</div>
    </>}
  </>
}

function Identity({ token, copy }: { token: string; copy: Copy }) {
  const client = useMemo(() => clientFor(token), [token])
  const { resource, retry } = useLoad(client.me)
  useEffect(() => {
    if (resource.status === 'ready') return
    window.addEventListener('online', retry)
    return () => window.removeEventListener('online', retry)
  }, [resource.status, retry])
  if (resource.status === 'loading') return <p role="status">{copy.food.loading}</p>
  if (resource.status !== 'ready') return <>
    <p role="alert">{copy.volunteer[problem(resource.httpStatus ?? 0)]}</p>
    <button onClick={retry}>{copy.retry}</button>
  </>
  if (!resource.data.volunteer_id || resource.data.role !== 'volunteer') return <p role="alert">{copy.volunteer.auth}</p>
  return <Board owner={resource.data.volunteer_id} client={client} copy={copy} />
}

export function Volunteer({ copy }: { copy: Copy }) {
  return <main className="donation rescue volunteer">
    <Link to="/">{copy.home}</Link>
    <div className="toolbar"><h1>{copy.volunteer.title}</h1>
      {mockMode && <Badge>{copy.mock}</Badge>}</div>
    <StaffAccess copy={copy}>{token => <Identity token={token} copy={copy} />}</StaffAccess>
  </main>
}
