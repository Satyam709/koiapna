import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { api, mockMode } from '../../lib/api'
import type { Copy } from '../../lib/i18n'
import { publicClient } from '../../console/api'
import { useLoad } from '../give-warmth/useLoad'
import { Badge, Button, Icon } from '../../ui/Kit'
import artwork from './warmth.webp'
import './home.css'

async function checkHealth(signal: AbortSignal) {
  const result = await api.get('/health', { signal })
  return result.data?.status === 'ok'
}

const nightly = (signal: AbortSignal) => publicClient.metrics('', signal)

function Impact({ copy }: { copy: Copy }) {
  const { resource, retry } = useLoad(nightly)
  const labels = copy.desk.measures
  return <section id="impact" className="impact" aria-label={copy.ui.impact} aria-live="polite">
    <div>
      <strong>{copy.ui.night}</strong>
      {resource.status === 'ready' && <time dateTime={resource.data.night_of}>{resource.data.night_of} · {copy.zone}</time>}
      {mockMode && <Badge>{copy.mock}</Badge>}
    </div>
    {resource.status === 'loading' ? <p>{copy.food.loading}</p> : resource.status !== 'ready' ?
      <p>{copy.ui.noStats} <Button onClick={retry}>{copy.retry}</Button></p> :
      <dl>{([
        ['blankets_delivered', 'blanket'], ['meals_rescued', 'meal'], ['median_minutes_to_help', 'clock'],
      ] as const).map(([key, icon]) => <div key={key}>
        <dt><Icon name={icon} size={26} />{labels[key]}</dt><dd>{resource.data[key] ?? '—'}</dd>
      </div>)}</dl>}
  </section>
}

export function Home({ copy }: { copy: Copy }) {
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading')
  const [attempt, setAttempt] = useState(0)
  const t = copy.ui
  useEffect(() => {
    const controller = new AbortController()
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(10000)])
    checkHealth(signal).catch(() => false).then(ok => {
      if (!controller.signal.aborted) setStatus(ok ? 'ready' : 'error')
    })
    return () => controller.abort()
  }, [attempt])

  return <>
    <main className="home wrap">
      <div className="hero">
        <div>
          <small className="eyebrow">{t.city}</small>
          <h1>{t.lead} <em>{t.emphasis}</em></h1>
          <p>{t.purpose}</p>
          <div className="hero-actions">
            <Link className="donate-link" to="/give-warmth"><Icon name="heart" />{copy.donation.title}</Link>
            <a href="#ways">{t.start} <Icon name="down" size={17} /></a>
          </div>
        </div>
        <img src={artwork} alt="" width="1536" height="1024" fetchPriority="high" />
      </div>
      <section id="ways" aria-label={t.more}>
        <strong className="section-title">{t.more}</strong>
        <div className="home-actions">
          {([
            ['/food-rescue', 'meal', copy.food.title, t.meals],
            ['/street-report', 'pin', copy.report.title, t.report],
            ['/volunteer', 'people', copy.volunteer.title, t.tasks],
          ] as const).map(([to, icon, title, description]) =>
            <Link key={to} to={to}>
              <span className={'tile ' + icon}><Icon name={icon} size={25} /></span>
              <strong>{title}</strong>
              <Icon name="diagonal" size={18} />
              <span>{description}</span>
            </Link>)}
        </div>
      </section>
      <Impact copy={copy} />
    </main>
    <footer className="wrap">
      <strong>{copy.brand}</strong>
      <Link to="/coordinator">{copy.desk.title}</Link>
      <Link to="/replay">{copy.desk.replay}</Link>
      <section aria-label={copy.status}>
        <span role="status" className={status}>{copy[status]}</span>
        {status === 'error' && <Button onClick={() => {
          setStatus('loading')
          setAttempt(n => n + 1)
        }}>{copy.retry}</Button>}
      </section>
    </footer>
  </>
}
