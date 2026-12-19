import { Badge, StepMeter } from '../../ui/Kit'
import { useCallback } from 'react'
import { Link, useParams } from 'react-router'
import type { components } from '../../../../contracts/ts/api'
import { mockMode } from '../../lib/api'
import { timeZone } from '../../lib/time'
import type { Copy, Language } from '../../lib/i18n'
import { donationApi } from './donationApi'
import type { Receipt } from './donationReducer'
import { SiteDetails } from './Handoff'
import { useLoad } from './useLoad'

type Tracking = components['schemas']['ItemTracking']
type Props = { copy: Copy; language: Language; step: 'code' | 'tracking'; receipt?: Receipt }

function ItemDetails({ copy, item, site }: Receipt & { copy: Copy }) {
  const labels = copy.journey
  return <>
    <small>{labels.code}</small>
    <strong className="item-code">{item.item_code}</strong>
    <p>{copy.donation.photo.types[item.item_type]} · {copy.donation.assessment.sizes[item.size]} × {item.quantity}</p>
    <dl className="detected-facts">
      <div><dt>{labels.status}</dt><dd>{labels.statuses[item.status]}</dd></div>
      <div><dt>{labels.method}</dt><dd>{item.handoff === 'pickup' ? labels.pickup : copy.donation.dropOff}</dd></div>
    </dl>
    {site && <SiteDetails site={site} />}
    {item.handoff === 'pickup' && <p>{labels.unconfirmed}</p>}
  </>
}

function Timeline({ copy, language, events }: Pick<Props, 'copy' | 'language'> & { events: Tracking['timeline'] }) {
  const labels = copy.journey
  if (!events?.length) return <p role="status">{labels.empty}</p>

  const times = new Intl.DateTimeFormat(language === 'hi' ? 'hi-IN' : 'en-IN', {
    timeZone, day: 'numeric', month: 'short', year: 'numeric',
    hour: 'numeric', minute: '2-digit', timeZoneName: 'short',
  })
  const names: Partial<Record<components['schemas']['EventType'], string>> = labels.events
  const ordered = [...events].sort((a, b) => Date.parse(a.ts) - Date.parse(b.ts))
  return <ol className="timeline">
    {ordered.map(event => <li key={event.event_id}>
      <strong>{names[event.type] ?? event.type}</strong>
      {typeof event.payload.site_name === 'string' && <span>{event.payload.site_name}</span>}
      <time dateTime={event.ts}>{Number.isFinite(Date.parse(event.ts)) ? times.format(new Date(event.ts)) : '—'}</time>
    </li>)}
  </ol>
}

function ItemLookup({ copy, step, code, language }: Props & { code: string }) {
  const load = useCallback((signal: AbortSignal) => donationApi.trackItem(code, signal), [code])
  const { resource, retry } = useLoad(load)
  const labels = copy.donation
  if (resource.status === 'loading') return <p role="status">{labels.loading}</p>
  if (resource.status !== 'ready' || resource.data.item?.item_code !== code) {
    return <>
      <p role="alert">{resource.status === 'missing' ? labels.missing : labels.error}</p>
      <button onClick={retry}>{copy.retry}</button>
    </>
  }
  return <>
    {mockMode && <p className="demo-note">{copy.journey.sample}</p>}
    <ItemDetails copy={copy} item={resource.data.item} />
    {step === 'tracking' ? <>
      <h2>{copy.journey.history}</h2>
      <Timeline language={language} events={resource.data.timeline} copy={copy} />
      <button onClick={retry}>{copy.journey.refresh}</button>
    </> : <Link className="donate-link" to={'/track/' + code}>{labels.tracking.title}</Link>}
  </>
}

export function ItemPage(props: Props) {
  const { step, copy, receipt } = props
  const { itemCode = '' } = useParams()
  const confirmed = step === 'code' && receipt?.item.item_code === itemCode
  return <main className="donation item-page">
    {mockMode && <Badge>{copy.journey.demo}</Badge>}
    <h1>{confirmed ? copy.journey.created : copy.donation[step].title}</h1>
    <div className="donation-card" aria-live="polite">
      <StepMeter label={copy.donation.step} current={step === 'code' ? 5 : 6} total={6} />
      {confirmed ? <>
        <ItemDetails copy={copy} {...receipt} />
        <Link className="donate-link" to={'/track/' + itemCode}>{copy.donation.tracking.title}</Link>
      </> : /^GM-[A-Z0-9]{4}$/.test(itemCode)
        ? <ItemLookup key={itemCode} code={itemCode} {...props} />
        : <p role="alert">{copy.donation.invalid}</p>}
    </div>
    <Link to="/give-warmth">{copy.journey.again}</Link>
  </main>
}
