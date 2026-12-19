import { Icon } from '../../ui/Kit'
import { useEffect, useRef, useState } from 'react'
import { AUDIO_CONTENT_TYPES, MAX_UPLOAD_BYTES } from '../../../../contracts/ts/constants'
import type { Copy } from '../../lib/i18n'
import { useSubmission } from '../../lib/useSubmission'
import { food, type Schema } from './foodApi'
import { Failure } from './Shared'

export function Voice({ copy, apply, lock }: {
  copy: Copy; apply: (draft: Schema['FoodLotDraft']) => void; lock: (busy: boolean) => void
}) {
  const t = copy.food
  const [audio, setAudio] = useState<File>()
  const [error, setError] = useState<'micError' | 'audioError'>()
  const [active, setActive] = useState(false)
  const [recording, setRecording] = useState(false)
  const recorder = useRef<MediaRecorder | null>(null)
  const version = useRef(0)
  const request = useSubmission<Schema['FoodLotDraft']>(draft => { setAudio(undefined); apply(draft) })

  function release() {
    const rec = recorder.current
    if (rec && rec.state !== 'inactive') rec.stop()
    rec?.stream.getTracks().forEach(track => track.stop())
    recorder.current = null
  }
  useEffect(() => () => { version.current++; release() }, [])

  async function start() {
    const id = ++version.current
    setError(undefined)
    request.reset()
    setAudio(undefined)
    setRecording(false)
    setActive(true)
    lock(true)
    let stream: MediaStream | undefined
    try {
      const mimeType = AUDIO_CONTENT_TYPES.find(type => MediaRecorder.isTypeSupported(type))
      if (!mimeType) throw new Error()
      stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      if (version.current !== id) {
        stream.getTracks().forEach(track => track.stop())
        return
      }
      const rec = new MediaRecorder(stream, { mimeType })
      recorder.current = rec
      const chunks: Blob[] = []
      let bytes = 0
      rec.ondataavailable = e => {
        if (version.current !== id) return
        bytes += e.data.size
        if (bytes <= MAX_UPLOAD_BYTES) chunks.push(e.data)
        else if (rec.state !== 'inactive') rec.stop()
      }
      rec.onerror = () => {
        if (version.current !== id) return
        version.current++
        release()
        setActive(false)
        lock(false)
        setError('micError')
      }
      rec.onstop = () => {
        if (version.current !== id) return
        release()
        setActive(false)
        lock(false)
        if (!bytes || bytes > MAX_UPLOAD_BYTES) setError('audioError')
        else setAudio(new File(chunks, 'note.' + mimeType.slice(6), { type: mimeType }))
      }
      rec.start(1000)
      setRecording(true)
    } catch {
      stream?.getTracks().forEach(track => track.stop())
      if (version.current !== id) return
      setActive(false)
      lock(false)
      setError('micError')
    }
  }

  return <div className="donation-card voice">
    <h2><Icon name="mic" /> {t.voice}</h2>
    <p id="mic-help">{t.mic}</p>
    {active && <p role="status">{recording ? t.listening : t.permissionPending}</p>}
    <div className="photo-actions">
      {active ? <button onClick={() => {
        if (recorder.current) {
          if (recorder.current.state === 'recording') recorder.current.stop()
        }
        else { version.current++; setActive(false); lock(false) }
      }}>{t.stop}</button> : <button aria-describedby="mic-help" disabled={request.busy} onClick={start}>{t.record}</button>}
      {audio && <button aria-live="polite" disabled={request.busy} onClick={async () => {
        lock(true)
        await request.submit(() => food.draft(audio))
        lock(false)
      }}>{request.busy ? t.sending : request.error !== undefined ? copy.retry : t.draft}</button>}
    </div>
    {error && <p role="alert">{t[error]}</p>}
    <Failure copy={copy} request={request} />
  </div>
}
