import { Badge, Field } from '../ui/Kit'
import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { REPLAY_SPEED } from '../../../contracts/ts/constants'
import type { Copy } from '../lib/i18n'
import { mockMode } from '../lib/api'
import { useSubmission } from '../lib/useSubmission'
import { displayTime } from '../lib/time'
import { publicClient, type S } from './api'
import { Measures } from './Metrics'
import './console.css'

function Progress({ copy, id }: { copy: Copy; id: string }) {
  const [result, set] = useState<S['ReplayStatus']>()
  const [error, fail] = useState(false)
  const [attempt, retry] = useState(0)
  const t = copy.desk
  useEffect(() => {
    const controller = new AbortController()
    let timer: number
    fail(false)
    async function load() {
      try {
        const { data } = await publicClient.replay(id, AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]))
        if (controller.signal.aborted) return
        if (!data || data.replay_id !== id) return fail(true)
        set(data)
        if (data.status === 'running') timer = window.setTimeout(load, 2000)
      } catch { if (!controller.signal.aborted) fail(true) }
    }
    if (/^rpl_[0-9A-Za-z_]{2,40}$/.test(id)) void load()
    else fail(true)
    return () => { controller.abort(); clearTimeout(timer) }
  }, [id, attempt])
  return <article className="panel">
    <h2>{id}</h2>
    {error && <p role="alert">{copy.food.failed} <button onClick={() => retry(n => n + 1)}>{copy.retry}</button></p>}
    {result ? <>
      <p role="status">{t.phases[result.status]} · {Math.round(result.progress * 100)}%</p>
      <progress aria-label={t.progress} value={result.progress} max={1} />
      <p>{t.started} · {displayTime(result.started_at)} · {result.speed}× · {t.seed} {result.seed}</p>
      {result.finished_at && <p>{t.ended} · {displayTime(result.finished_at)}</p>}
      {result.error && <p role="alert">{result.error}</p>}
      {result.invariants && <Measures data={result.invariants} copy={copy} />}
      {result.status !== 'running' && <Link to="/replay">{t.back}</Link>}
    </> : !error && <p role="status">{copy.food.loading}</p>}
  </article>
}

export default function Replay({ copy }: { copy: Copy }) {
  const { replayId } = useParams()
  const navigate = useNavigate()
  const t = copy.desk
  const [existing, setExisting] = useState('')
  const request = useSubmission<S['ReplayStarted']>(result => navigate('/replay/' + result.replay_id))
  return <main className="desk replay">
    <Link to="/">{copy.home}</Link>
    <h1>{t.replay}</h1>
    {mockMode && <Badge>{copy.mock}</Badge>}
    <p>{t.warning}</p>
    {replayId ? <Progress key={replayId} id={replayId} copy={copy} /> :
      <form className="panel" onChange={() => { request.reset(); setExisting('') }} onSubmit={e => {
        e.preventDefault()
        const form = new FormData(e.currentTarget)
        const body = { speed: Number(form.get('speed')), seed: Number(form.get('seed')) }
        void request.submit(() => {
          const start = publicClient.start(body)
          return async signal => {
            const result = await start(signal)
            const id = result.error?.error?.details?.replay_id
            if (!signal.aborted && result.response.status === 409 && typeof id === 'string' && /^rpl_[0-9A-Za-z_]{2,40}$/.test(id)) setExisting(id)
            return result
          }
        })
      }}>
        <fieldset disabled={request.busy}>
          <div className="row">
            <Field label={t.speed} name="speed" type="number" min="1" max="60" defaultValue={REPLAY_SPEED} required />
            <Field label={t.seed} name="seed" type="number" required defaultValue={42} />
          </div>
          <label className="consent"><input type="checkbox" required /> {t.confirm}</label>
          <button className="primary" aria-live="polite">{request.busy ? copy.food.sending : t.start}</button>
        </fieldset>
        {request.error !== undefined && <p role="alert">{request.error === 403 ? t.demoOnly : request.error === 409 ? t.running : copy.food.failed}</p>}
        {existing && <Link to={'/replay/' + existing}>{t.progress}</Link>}
      </form>}
  </main>
}
