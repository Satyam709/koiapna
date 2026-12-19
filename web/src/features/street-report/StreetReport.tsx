import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router'
import { mockMode } from '../../lib/api'
import type { Copy, Language } from '../../lib/i18n'
import { ReportForm, Failure } from './ReportForm'
import { contactUrl, mediaUrl, reportApi, type Answer, type Case, type Channel, type Report } from './reportApi'
import { useSubmission } from '../../lib/useSubmission'
import './report.css'

type Props = { copy: Copy; language: Language }

function Result({ copy, language, report }: Props & { report: Report }) {
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => { heading.current?.focus() }, [])
  const t = copy.report
  const [current, setCurrent] = useState(report.case)
  const [channel, setChannel] = useState<Channel>()
  const [failed, setFailed] = useState(false)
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
      {current.has_photo && (src && !failed
        ? <img src={src} referrerPolicy="no-referrer" alt={t.blurred} onError={() => setFailed(true)} />
        : <p>{t.unavailable}</p>)}
    </div>
    <h2>{t.contact}</h2>
    <p>{t.explain}</p>
    <p>{t.share}</p>
    <div className="photo-actions">
      {(['call', 'whatsapp'] as const).map(next => {
        const url = contactUrl(report.dusib, next)
        const label = next === 'call' ? t.call + ' ' + report.dusib.call : t.whatsapp
        if (!url) return <span key={next}>{t.invalidContact}</span>
        const disabled = request.busy || (channel === next && request.error !== undefined)
        return mockMode
          ? <button key={next} disabled={disabled} onClick={() => record(next)}>{label}</button>
          : <a className="donate-link" key={next} href={disabled ? undefined : url}
              aria-disabled={disabled} target="_blank" rel="noopener noreferrer"
              onClick={() => { if (!disabled) record(next) }}>{label}</a>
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
  if (!/^cas_[0-9A-Za-z_]{2,40}$/.test(id)) return <p role="alert">{t.missing}</p>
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
    {mockMode && <small>{copy.report.demo}</small>}
    {caseId ? <Followup key={caseId} id={caseId} copy={copy} /> : report
      ? <Result {...props} report={report} />
      : <ReportForm copy={copy} onSuccess={setReport} />}
    <nav>
      <Link to="/">{copy.home}</Link>
      {report && <button onClick={() => setReport(undefined)}>{copy.report.another}</button>}
    </nav>
  </main>
}
