import { Icon } from '../../ui/Kit'
import { useEffect, useRef, useState } from 'react'
import { IMAGE_CONTENT_TYPES } from '../../../../contracts/ts/constants'
import type { Copy } from '../../lib/i18n'
import { compressPhoto, PhotoError } from '../../lib/imageCompression'
import { LocateButton } from '../give-warmth/Location'
import { coordinate, reportApi, type Report } from './reportApi'
import { useSubmission } from '../../lib/useSubmission'

export function Failure({ code, copy }: { code?: number; copy: Copy }) {
  if (code === undefined) return null
  const t = copy.report
  const p = copy.donation.photo
  const message = code === 0 ? t.network : code === 404 ? t.missing : code === 429 ? p.limited :
    code === 415 ? p.unsupported : code === 413 ? p.rejectedUpload : code === 422 ? t.validation : t.server
  return <p role="alert" className="error">{message}</p>
}

export function ReportForm({ copy, onSuccess }: { copy: Copy; onSuccess: (report: Report) => void }) {
  const t = copy.report
  const p = copy.donation.photo
  const request = useSubmission(onSuccess)
  const [point, setPoint] = useState({ lat: '', lng: '' })
  const [note, setNote] = useState('')
  const [attempted, setAttempted] = useState(false)
  const [image, setImage] = useState<File>()
  const [processing, setProcessing] = useState(false)
  const [failure, setFailure] = useState<PhotoError['reason']>()
  const version = useRef(0)
  useEffect(() => () => { version.current++ }, [])

  async function select(file?: File) {
    const current = ++version.current
    request.reset()
    setImage(undefined)
    setFailure(undefined)
    setProcessing(!!file)
    if (!file) return
    try {
      const compressed = await compressPhoto(file)
      if (current === version.current) setImage(compressed)
    } catch (error) {
      if (current === version.current) setFailure(error instanceof PhotoError ? error.reason : 'compression')
    } finally {
      if (current === version.current) setProcessing(false)
    }
  }

  const coords = { lat: coordinate(point.lat, 90), lng: coordinate(point.lng, 180) }
  return <>
    <h1>{t.title}</h1>
    <p>{t.intro}</p>
    <form className="donation-card photo-capture" noValidate onSubmit={event => {
      event.preventDefault()
      const { lat, lng } = coords
      setAttempted(true)
      if (lat === undefined || lng === undefined) {
        event.currentTarget.querySelector<HTMLInputElement>(lat === undefined ? '#lat' : '#lng')?.focus()
        return
      }
      if (processing || failure || request.busy) return
      void request.submit(() => reportApi.report({ lat, lng, note: note.trim() || undefined, image }))
    }}>
      <fieldset disabled={request.busy}>
        <legend>{t.location}</legend>
        <p>{t.manual}</p>
        {/* Invalidate an outstanding GPS callback on manual edits or submission. */}
        <LocateButton key={JSON.stringify([point, request.busy])} pickup copy={copy} onPosition={({ lat, lng }) => {
          request.reset()
          setPoint({ lat: String(lat), lng: String(lng) })
        }} />
        <div className="coordinates">
          {(['lat', 'lng'] as const).map(key => {
            const invalid = attempted && coords[key] === undefined
            return <div key={key}>
              <label htmlFor={key}>{copy.journey.fields[key]}</label>
              <input id={key} required inputMode="decimal" autoComplete="off" value={point[key]}
                aria-invalid={invalid} aria-describedby={invalid ? key + '-error' : undefined}
                onChange={e => { request.reset(); setPoint({ ...point, [key]: e.target.value }) }} />
              {invalid && <span className="error" role="alert" id={key + '-error'}>{copy.journey.errors[key]}</span>}
            </div>
          })}
        </div>
        <label htmlFor="note">{t.note}</label>
        <p id="privacy">{t.privacy}</p>
        <textarea id="note" rows={3} maxLength={500} autoComplete="off" aria-describedby="privacy"
          value={note} onChange={e => { request.reset(); setNote(e.target.value) }} />
        <div className="count">{note.length}/500</div>
        <h2>{t.photo}</h2>
        <p>{t.hint}</p>
        <p className="photo-hint" id="report-formats">{p.formats}</p>
        <div className="photo-actions">
          {[true, false].map(camera => <label key={String(camera)}>
            <Icon name={camera ? 'camera' : 'photo'} />{camera ? p.camera : image ? p.replace : p.gallery}
            <input type="file" aria-describedby="report-formats" accept={IMAGE_CONTENT_TYPES.join(',')} capture={camera ? 'environment' : undefined}
              onChange={e => {
                const file = e.target.files?.[0]
                e.target.value = ''
                if (file) void select(file)
              }} />
          </label>)}
          {(image || failure || processing) && <button type="button" onClick={() => void select()}>{p.remove}</button>}
        </div>
        {(processing || image) && <p role="status">{processing ? p.processing : p.alt}</p>}
        {failure && <p role="alert">{p[failure]}</p>}
        <p>{t.confirm}</p>
        <Failure copy={copy} code={request.error} />
        <button className="photo-submit" disabled={!!failure || processing} aria-live="polite">
          {request.busy ? t.busy : request.error !== undefined ? copy.retry : t.send}
        </button>
      </fieldset>
    </form>
  </>
}
