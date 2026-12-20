import { unsafeMeal } from './foodSafety'
import { Icon } from '../ui/Kit'
import { useEffect, useRef, useState } from 'react'
import { IMAGE_CONTENT_TYPES } from '../../../contracts/ts/constants'
import { compressPhoto, PhotoError } from '../lib/imageCompression'
import { useSubmission } from '../lib/useSubmission'
import { problem, type SyncResult } from '../lib/offlineQueue'
import type { Copy } from '../lib/i18n'
import { actionBody, confirmed, type Client, type Task, type Schema } from './api'
import type { Queue } from './useQueue'

export type Context = {
  copy: Copy; client: Client; owner: string; task: Task; queue: Queue
  update: (task: Task) => void
  message: (value?: SyncResult['failure'] | 'declined' | 'released') => void
}

function Decision({ client, copy, task, owner, queue, update, message }: Context) {
  const t = copy.volunteer
  const [choice, choose] = useState<'claim' | 'decline' | 'release'>()
  const request = useSubmission<Task>(update)
  const keys = useRef(new Map<string, string>())

  function act(action: NonNullable<typeof choice>) {
    if (request.busy || !navigator.onLine) return
    if (action !== choice) request.reset()
    choose(action)
    message()
    void request.submit(() => {
      const scope = task.task_id + ':' + task.version + ':' + action
      const key = keys.current.get(scope) ?? crypto.randomUUID()
      keys.current.set(scope, key)
      const body = actionBody(owner, task.version)
      return async signal => {
        const result = await client.action(task.task_id, action, body, key, signal)
        if (!signal.aborted) {
          if (result.data) {
            if (!confirmed(result.data, task.task_id, action, body)) {
              message('unconfirmed')
              return { response: result.response }
            }
            if (action !== 'claim') message(action === 'decline' ? 'declined' : 'released')
          } else if (result.response.status === 409) {
            message(problem(409, result.error?.error?.code))
            if (result.error && 'current' in result.error && result.error.current?.task_id === task.task_id) update(result.error.current)
          }
        }
        return result
      }
    })
  }
  const actions = task.status === 'offered' ? ['claim', 'decline'] as const : ['release'] as const
  return <>
    {task.status === 'claimed' && <button className="primary" disabled={queue.busy || request.busy}
      onClick={() => queue.save(task, 'pickup')}>{t.picked}</button>}
    {request.error !== undefined && request.error !== 200 && request.error !== 409 &&
      <p role="alert">{t[problem(request.error, request.code)]}</p>}
    <div className="photo-actions">
      {actions.map(action => <button aria-live="polite" key={action} type="button"
        disabled={!queue.online || queue.busy || request.busy} onClick={() => act(action)}>
        {choice === action && request.busy ? copy.food.sending : t[action]}
      </button>)}
    </div>
  </>
}

function DeliveryForm({ copy, client, task, queue }: Context) {
  const t = copy.volunteer
  const photo = copy.donation.photo
  const [qty, setQty] = useState(String(task.qty))
  const [outcome, select] = useState<Schema['Outcome'] | ''>('')
  const [file, setFile] = useState<File>()
  const [processing, process] = useState(false)
  const [key, setKey] = useState<string>()
  const [error, fail] = useState<PhotoError['reason']>()
  const [invalid, setInvalid] = useState(false)
  const validation = { 'aria-invalid': invalid, 'aria-describedby': invalid ? 'delivery-error' : undefined }
  const version = useRef(0)
  useEffect(() => () => { version.current++ }, [])
  const upload = useSubmission<Schema['UploadResponse']>(result => {
    if (!result.key) return fail('invalid')
    setKey(result.key)
    setFile(undefined)
  })
  async function pick(image?: File) {
    const id = ++version.current
    upload.reset()
    setFile(undefined)
    setKey(undefined)
    fail(undefined)
    process(!!image)
    if (!image) return
    try {
      const compressed = await compressPhoto(image)
      if (id === version.current) setFile(compressed)
    } catch (e) {
      if (id === version.current) fail(e instanceof PhotoError ? e.reason : 'compression')
    } finally {
      if (id === version.current) process(false)
    }
  }
  const outreach = task.kind === 'outreach'
  const blocked = !!file || !!error || processing || upload.busy
  return <form noValidate onSubmit={e => {
    e.preventDefault()
    if (blocked || queue.busy || unsafeMeal(task, true, Date.now())) return
    if (outreach ? !outcome : !qty || !Number.isSafeInteger(+qty) || +qty < 0) {
      setInvalid(true)
      e.currentTarget.querySelector<HTMLElement>('select:invalid,input:invalid')?.focus()
      return
    }
    void queue.save(task, 'deliver', { outcome: outcome || null, delivered_qty: outreach ? null : +qty, proof_key: key ?? null })
  }}>
    <fieldset disabled={queue.busy || upload.busy}>
      {outreach ? <label>{t.outcome}
        <select {...validation} required value={outcome} onChange={e => { select(e.target.value as typeof outcome); setInvalid(false) }}>
          <option value="">{copy.food.select}</option>
          {Object.entries(t.outcomes).map(([k,v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      </label> : <label>{t.quantity}<input {...validation} type="number" min="0" required value={qty}
        onChange={e => { setQty(e.target.value); setInvalid(false) }} /></label>}
      {invalid && <p id="delivery-error" role="alert">{t.invalid}</p>}
      <h3>{t.proof}</h3>
      <p>{t.hint}</p>
      <div className="photo-actions">
        {[true, false].map(camera => <label key={String(camera)}>
          <Icon name={camera ? 'camera' : 'photo'} />{camera ? photo.camera : photo.gallery}
          <input type="file" disabled={!queue.online} accept={IMAGE_CONTENT_TYPES.join(',')}
            capture={camera ? 'environment' : undefined} onChange={e => {
              const image = e.target.files?.[0]
              e.target.value = ''
              if (image) void pick(image)
            }} />
        </label>)}
        {(file || error || processing || key) && <button type="button" onClick={() => void pick()}>{photo.remove}</button>}
      </div>
      {processing && <p role="status">{photo.processing}</p>}
      {error && <p role="alert">{photo[error]}</p>}
      {file && <>
        <p>{t.required}</p>
        <button type="button" disabled={!queue.online} onClick={() => upload.submit(() => client.upload(file))}>
          {upload.busy ? copy.food.sending : upload.error !== undefined ? copy.retry : t.upload}
        </button>
      </>}
      {upload.error !== undefined && <p role="alert">{[413,415].includes(upload.error)
        ? photo.rejectedUpload : t[problem(upload.error, upload.code)]}</p>}
      {key && <p role="status">{t.uploaded}</p>}
      <button className="primary" disabled={blocked}>{t.deliver}</button>
    </fieldset>
  </form>
}

export function Actions(props: Context) {
  const { copy, task, owner, queue } = props
  const pending = queue.rows.filter(row => row.task === task.task_id)
  if (task.status === 'offered' && task.offered_to === owner) return <Decision key={task.version} {...props} />
  if (task.volunteer_id !== owner) return <p>{copy.volunteer.unavailable}</p>
  if (pending.some(row => row.action === 'deliver')) return <p role="status">{copy.volunteer.pending}</p>
  if (task.status === 'claimed' && !pending.length) return <Decision key={task.version} {...props} />
  if (task.status === 'picked' || (task.status === 'claimed' && pending.length)) return <>
    {task.status === 'claimed' && <p role="status">{copy.volunteer.waiting}</p>}
    <DeliveryForm {...props} />
  </>
  return null
}
