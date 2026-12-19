import { Icon } from '../../ui/Kit'
import { useCallback, useEffect, useRef, useState } from 'react'
import { useSubmission } from '../../lib/useSubmission'
import { useLoad } from '../give-warmth/useLoad'
import type { StaffProps } from './Needs'
import { validCode, type Scan, type Schema } from './foodApi'
import { Sites, Failure } from './Shared'
import type { Labels } from './copy'

function Camera({ t, read, stop }: { t: Labels; read: (code: string) => void; stop: () => void }) {
  const video = useRef<HTMLVideoElement>(null)
  const [error, fail] = useState(false)
  const callback = useRef(read)
  callback.current = read
  useEffect(() => {
    let closed = false
    let stream: MediaStream | undefined
    let controls: { stop: () => void } | undefined
    const release = () => {
      controls?.stop()
      stream?.getTracks().forEach(track => track.stop())
    }
    async function start() {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: 'environment' } }, audio: false })
        if (closed) return release()
        const { BrowserQRCodeReader } = await import('@zxing/browser')
        if (closed || !video.current) return release()
        video.current.srcObject = stream
        await video.current.play()
        if (closed || !video.current) return release()
        controls = await new BrowserQRCodeReader().decodeFromVideoElement(video.current, result => {
          if (result && !closed) callback.current(result.getText())
        })
        if (closed) release()
      } catch {
        release()
        if (!closed) fail(true)
      }
    }
    void start()
    return () => { closed = true; release() }
  }, [])
  return <>
    {error ? <p role="alert">{t.cameraError}</p> : <>
      <p role="status">{t.reading}</p>
      <video muted playsInline ref={video} aria-label={t.camera} />
    </>}
    <button type="button" autoFocus onClick={stop}>{t.stop}</button>
  </>
}

function Stock({ copy, client, site }: Omit<StaffProps, 'sites'> & { site: string }) {
  const t = copy.food
  const { resource, retry } = useLoad(useCallback((signal: AbortSignal) => client.stock(site, signal), [client, site]))
  if (resource.status === 'loading') return <p role="status">{t.loading}</p>
  if (resource.status !== 'ready') return <><Failure copy={copy} request={{ error: resource.httpStatus ?? 0 }} /><button onClick={retry}>{copy.retry}</button></>
  const rows = resource.data.filter(row => row.site_id === site)
  return <div className="donation-card">
    <h2>{t.stock}</h2>
    {!rows.length && <p>{t.empty}</p>}
    {rows.map((row, i) => <p key={i}>{copy.donation.photo.types[row.item_type]} · {copy.donation.assessment.sizes[row.size]}
      <br />{t.received} {row.received} · {t.available} {row.available} · {t.reserved} {row.reserved} · {t.delivered} {row.delivered}</p>)}
  </div>
}

export function ScanPage({ copy, client, sites }: StaffProps) {
  const t = copy.food
  const input = useRef<HTMLInputElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const [camera, open] = useState(false)
  const [code, setCode] = useState('')
  const [invalid, setInvalid] = useState(false)
  const [site, setSite] = useState('')
  const [event, setEvent] = useState<Scan>('received')
  const [item, setItem] = useState<Schema['Item']>()
  const request = useSubmission<Schema['Item']>(setItem)
  function stop() {
    open(false)
    requestAnimationFrame(() => trigger.current?.focus())
  }
  useEffect(() => {
    if (!camera) return
    const escape = (e: KeyboardEvent) => { if (e.key === 'Escape') stop() }
    document.addEventListener('keydown', escape)
    return () => document.removeEventListener('keydown', escape)
  }, [camera])
  function change(value: string, scanned = false) {
    open(false)
    request.reset()
    const bad = scanned && !validCode(value)
    if (scanned) requestAnimationFrame(() => input.current?.focus())
    setInvalid(bad)
    setCode(bad ? '' : value)
  }
  if (item) {
    const confirmed = item.item_code === code && item.status === event && item.holder_site_id === site
    return <>
      {confirmed ? <p role="status">{t.confirmed} · {code} · {t[event]} · {site}</p> : <p role="alert">{t.mismatch}</p>}
      <button onClick={() => { setItem(undefined); change('') }}>{t.next}</button>
      {confirmed && <Stock copy={copy} client={client} site={site} />}
    </>
  }
  return <form className="donation-card" onSubmit={e => {
    e.preventDefault()
    if (!validCode(code)) {
      setInvalid(true)
      input.current?.focus()
      return
    }
    if (!site || request.busy) return
    open(false)
    void request.submit(() => client.scan(code, site, event))
  }}>
    <fieldset disabled={request.busy}>
      <Sites sites={sites.filter(s => s.kind === 'collection_point')} value={site} t={t}
        change={id => { request.reset(); setSite(id) }} />
      <p id="scan-help">{t.permission}</p>
      {camera ? <Camera t={t} read={value => change(value, true)} stop={stop} /> :
        <button type="button" ref={trigger} aria-describedby="scan-help" onClick={() => { change(''); open(true) }}><Icon name="camera" />{t.camera}</button>}
      <label>{t.code}<input autoComplete="off" autoCapitalize="characters" spellCheck={false}
        ref={input} aria-describedby={invalid ? 'code-error' : 'scan-help'} value={code} aria-invalid={invalid} onChange={e => change(e.target.value)} /></label>
      {invalid && <p id="code-error" role="alert">{t.invalidCode}</p>}
      <label>{t.event}<select value={event} onChange={e => { request.reset(); setEvent(e.target.value as Scan) }}>
        <option value="received">{t.received}</option><option value="bundled">{t.bundled}</option>
      </select></label>
      <Failure copy={copy} request={request} />
      <button className="primary" aria-live="polite" disabled={!site}>{request.busy ? t.sending : request.error !== undefined ? copy.retry : t.confirm}</button>
    </fieldset>
  </form>
}
