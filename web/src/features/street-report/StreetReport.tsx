import { Badge } from '../../ui/Kit'
import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router'
import { mockMode } from '../../lib/api'
import type { Copy, Language } from '../../lib/i18n'
import { ReportForm, Failure } from './ReportForm'
import { contactUrl, mediaUrl, reportApi, type Answer, type Case, type Channel, type Report } from './reportApi'
import { useSubmission } from '../../lib/useSubmission'
import './report.css'

type Props = { copy: Copy; language: Language }

function BlurredPhoto({ src, copy }: { src: string; copy: Copy }) {
  const [url, setUrl] = useState<string>()
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    let objectUrl: string | undefined
    async function load() {
      const response = await fetch(src, {
        signal: AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]),
        cache: 'no-store', referrerPolicy: 'no-referrer',
      })
      if (!response.ok) throw new Error()
      const image = await response.blob()
      if (!controller.signal.aborted) {
        objectUrl = URL.createObjectURL(image)
        setUrl(objectUrl)
      }
    }
    void load().catch(() => { if (!controller.signal.aborted) setFailed(true) })
    return () => {
      controller.abort()
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [src])
  if (failed) return <p role="status">{copy.report.unavailable}</p>
  return url ? <img src={url} alt={copy.report.blurred} onError={() => setFailed(true)} />
    : <p role="status">{copy.food.loading}</p>
}

function Result({ copy, language, report }: Props & { report: Report }) {
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => { heading.current?.focus() }, [])
  const t = copy.report
  const [current, setCurrent] = useState(report.case)
  const [channel, setChannel] = useState<Channel>()
  const request = useSubmission<Case>(setCurrent)
  const { case_id, triage } = current
  const child = report.child_escalation
  const src = mediaUrl(current.blurred_image_key)

  function record(next: Channel) {
    if (next !== channel) request.reset()
    setChannel(next)
    void request.submit(() => reportApi.handoff(case_id, next))
  }

  return <>
    <h1 tabIndex={-1} ref={heading}>{t.received}</h1>
    {(child || triage.escalate_child) && <aside role="alert" className="escalation">
      <strong>{t.child}</strong>
      {child && <p>{language === 'hi' ? child.message_hi : child.message_en}</p>}
      <p>{t.escalation}</p>
    </aside>}
    <div className="donation-card">
      <small>{case_id}</small>
      <p>{t.status} · {t.states[current.status]}</p>
      <h2>{t.risk} · {t.risks[triage.risk]}</h2>
      {!current.has_photo && <strong>{t.unverified}</strong>}
      {triage.needs_review && <p>{t.review}</p>}
      <ul>{triage.reasons.map((reason, i) => <li key={i}>{reason}</li>)}</ul>
      {current.has_photo && (src
        ? <BlurredPhoto key={src} src={src} copy={copy} />
        : <p>{t.unavailable}</p>)}
    </div>
    <h2>{t.contact}</h2>
    <p>{t.explain}</p>
    <p id="contact-info">{t.share}</p>
    <div className="photo-actions">
      {(['call', 'whatsapp'] as const).map(next => {
        const url = contactUrl(report.dusib, next)
        const label = next === 'call' ? t.call + ' ' + report.dusib.call : t.whatsapp
        if (!url) return <span key={next}>{t.invalidContact}</span>
        const disabled = request.busy || (channel === next && request.error !== undefined)
        return <button key={next} disabled={disabled} aria-describedby={next === 'whatsapp' ? 'contact-info' : undefined} onClick={() => {
          // Never put a location-bearing prefill in a crawlable link.
          if (!mockMode) window.open(url, '_blank', 'noopener,noreferrer')
          record(next)
        }}>{label}</button>
      })}
    </div>
    {channel && <div role="status">{request.busy ? t.busy : request.error === undefined && t.saved}</div>}
    <Failure code={request.error} copy={copy} />
    {request.error !== undefined && channel && <button onClick={() => record(channel)}>{t.retryTap}</button>}
    <p>{t.later}</p>
    {mockMode && <Link to={'/street-report/' + case_id + '/followup'}>{t.follow}</Link>}
  </>
}

function Followup({ id, copy }: { id: string; copy: Copy }) {
  const t = copy.report
  const [answer, setAnswer] = useState<Answer>()
  const [result, setResult] = useState<Case>()
  const request = useSubmission<Case>(setResult)
  if (!/^cas_[0-9A-Za-z_]{2,40}$/.test(id)) return <><h1>{t.follow}</h1><p role="alert">{t.missing}</p></>
  return <div className="donation-card">
    <small>{id}</small>
    <h1>{t.follow}</h1>
    {result ? <>
      <p role="status">{t.thanks} {result.followup_answer && t.answer[result.followup_answer]}</p>
      <p>{t.status} · {t.states[result.status]}</p>
    </> : <>
      <div className="photo-actions">
        {(['yes', 'no', 'unknown'] as const).map(value =>
          <button key={value} disabled={request.busy} onClick={() => {
            if (value !== answer) request.reset()
            setAnswer(value)
            void request.submit(() => reportApi.followup(id, value))
          }}>{t.answer[value]} {request.error !== undefined && value === answer && copy.retry}</button>)}
      </div>
      {request.busy && <p role="status">{t.busy}</p>}
      <Failure copy={copy} code={request.error} />
    </>}
  </div>
}

export function StreetReport(props: Props) {
  const { caseId } = useParams()
  const [report, setReport] = useState<Report>()
  const { copy } = props
  return <main className="donation street">
    {mockMode && <Badge>{copy.report.demo}</Badge>}
    {caseId ? <Followup key={caseId} id={caseId} copy={copy} /> : report
      ? <Result {...props} report={report} />
      : <ReportForm copy={copy} onSuccess={setReport} />}
    <nav>
      <Link to="/">{copy.home}</Link>
      {report && <button onClick={() => setReport(undefined)}>{copy.report.another}</button>}
    </nav>
  </main>
}
