import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { api, mockMode } from '../../lib/api'
import type { Copy } from '../../lib/i18n'

async function checkHealth(signal: AbortSignal) {
  const result = await api.get('/health', { signal })
  return result.data?.status === 'ok'
}

export function Home({ copy }: { copy: Copy }) {
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(10000)])
    checkHealth(signal).catch(() => false).then(ok => {
      if (!controller.signal.aborted) setStatus(ok ? 'ready' : 'error')
    })
    return () => controller.abort()
  }, [attempt])

  return <main>
    <small>{copy.tag}</small>
    <h1>{copy.title}</h1>
    <p>{copy.intro}</p>
    <div className="home-actions">
      <Link className="donate-link" to="/give-warmth">{copy.donation.title}</Link>
      <Link className="donate-link" to="/street-report">{copy.report.title}</Link>
      <Link className="donate-link" to="/food-rescue">{copy.food.title}</Link>
      <Link className="donate-link" to="/volunteer">{copy.volunteer.title}</Link>
      <Link className="donate-link" to="/coordinator">{copy.desk.title}</Link>
      <Link className="donate-link" to="/replay">{copy.desk.replay}</Link>
    </div>
    <section aria-label={copy.status}>
      <span role="status" className={status}>{copy[status]}</span>
      {mockMode && <span>{copy.mock}</span>}
      {status === 'error' && <button onClick={() => {
        setStatus('loading')
        setAttempt(n => n + 1)
      }}>{copy.retry}</button>}
    </section>
  </main>
}
