import { Panel } from '../ui/Kit'
import { useEffect, useState } from 'react'
import type { Copy } from '../lib/i18n'
import { publicClient, type S } from './api'

export function Measures({ data, copy }: { data: S['NightMetrics'] | S['Invariants']; copy: Copy }) {
  const t = copy.desk
  return <dl className="measures">
    {(Object.keys(t.measures) as (keyof typeof t.measures)[]).filter(key => key in data).map(key => {
      const value = (data as Partial<S['NightMetrics'] & S['Invariants']>)[key]
      return <div key={key}><dt>{t.measures[key]}</dt><dd>{typeof value === 'boolean'
        ? value ? t.balanced : t.unbalanced : value ?? '—'}</dd></div>
    })}
  </dl>
}

export function Metrics({ copy, revision }: { copy: Copy; revision: number }) {
  const [night, setNight] = useState('')
  const [data, setData] = useState<S['NightMetrics']>()
  const [failed, setFailed] = useState(false)
  const [attempt, retry] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    setFailed(false)
    async function load() {
      try {
        const result = await publicClient.metrics(night, AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]))
        if (controller.signal.aborted) return
        if (result.data) setData(result.data)
        setFailed(!result.data)
      } catch { if (!controller.signal.aborted) setFailed(true) }
    }
    void load()
    const timer = window.setInterval(load, 20000)
    return () => { clearInterval(timer); controller.abort() }
  }, [night, attempt, revision])
  return <Panel className="metrics">
    <div className="row"><h2>{copy.desk.metrics}</h2>
      {data && <small>{data.night_of} · {copy.zone}</small>}
      <label>{copy.desk.night}<input type="date" value={night} onChange={e => {
        setData(undefined)
        setNight(e.target.value)
      }} /></label>
    </div>
    {failed && <p role="alert">{copy.food.failed} <button onClick={() => retry(n => n + 1)}>{copy.retry}</button></p>}
    {data ? <Measures data={data} copy={copy} /> :
      !failed && <p role="status">{copy.food.loading}</p>}
  </Panel>
}
