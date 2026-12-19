import { Icon } from '../../ui/Kit'
import { useEffect, useRef, useState, type ChangeEvent, type Dispatch } from 'react'
import { IMAGE_CONTENT_TYPES } from '../../../../contracts/ts/constants'
import type { components } from '../../../../contracts/ts/api'
import { compressPhoto, PhotoError } from '../../lib/imageCompression'
import type { Copy } from '../../lib/i18n'
import { donationApi } from './donationApi'
import { itemTypes } from './donationDetails'
import type { DonationAction, DonationState } from './donationReducer'

type ItemType = components['schemas']['ItemType']
const formats = IMAGE_CONTENT_TYPES.join(',')

type Selection =
  | { status: 'empty' | 'processing' }
  | { status: 'invalid'; reason: PhotoError['reason'] }
  | { status: 'ready'; file: File }

type Props = {
  copy: Copy
  state: DonationState
  dispatch: Dispatch<DonationAction>
}

export function PhotoCapture({ copy, state, dispatch }: Props) {
  const labels = copy.donation.photo
  const restored = state.status === 'checkFailed' ? state.photo : undefined
  const [selection, setSelection] = useState<Selection>(() =>
    restored ? { status: 'ready', file: restored.file } : { status: 'empty' })
  const [declared, setDeclared] = useState<ItemType | undefined>(restored?.declared)
  const prepared = useRef<ReturnType<typeof donationApi.prepareItemCheck> | null>(null)
  const active = useRef<AbortController | null>(null)
  const checking = state.status === 'checking'
  const failed = state.status === 'checkFailed'
  const preview = selection.status === 'ready' ? selection.file : undefined
  const image = useRef<HTMLImageElement>(null)

  useEffect(() => () => active.current?.abort(), [])
  useEffect(() => {
    if (!preview || !image.current) return
    const url = URL.createObjectURL(preview)
    image.current.src = url
    return () => URL.revokeObjectURL(url)
  }, [preview])

  function discardAction() {
    prepared.current = null
    if (failed) dispatch({ type: 'retake' })
  }

  async function select(file?: File) {
    // A previous decode can finish after replacement, removal or navigation.
    active.current?.abort()
    discardAction()
    if (!file) {
      setSelection({ status: 'empty' })
      setDeclared(undefined)
      return
    }
    const controller = new AbortController()
    active.current = controller
    setSelection({ status: 'processing' })
    try {
      const compressed = await compressPhoto(file)
      if (controller.signal.aborted) return
      setSelection({ status: 'ready', file: compressed })
    } catch (error) {
      if (controller.signal.aborted) return
      setSelection({ status: 'invalid', reason: error instanceof PhotoError ? error.reason : 'compression' })
    }
  }

  function choose(event: ChangeEvent<HTMLInputElement>) {
    const file = event.currentTarget.files?.[0]
    event.currentTarget.value = ''
    if (file) void select(file)
  }

  async function submit() {
    if (selection.status !== 'ready' || checking) return
    const controller = new AbortController()
    active.current = controller
    const requestId = Symbol()
    dispatch({ type: 'startCheck', requestId })
    try {
      prepared.current ??= donationApi.prepareItemCheck(selection.file, declared)
      const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(30000)])
      const { data, error } = await prepared.current(signal)
      if (controller.signal.aborted) return
      if (data) {
        dispatch({ type: 'checkSucceeded', requestId, check: data, photo: { file: selection.file, declared } })
      } else {
        const code = error?.error.code
        if (code === 'CHECK_EXPIRED' || code === 'NOT_FOUND') prepared.current = null
        dispatch({ type: 'checkFailed', requestId, error: code })
      }
    } catch {
      if (!controller.signal.aborted) dispatch({ type: 'checkFailed', requestId })
    }
  }

  const error = failed ? state.error : undefined
  const mustReplace = error === 'ITEM_REJECTED' || error === 'UNSUPPORTED_MEDIA_TYPE' || error === 'PAYLOAD_TOO_LARGE' ||
    error === 'VALIDATION_ERROR' || error === 'IDEMPOTENCY_KEY_REUSED'
  const errors: Partial<Record<components['schemas']['ErrorCode'], string>> = {
    CHECK_EXPIRED: labels.expired,
    ITEM_REJECTED: copy.journey.rejected,
    NOT_FOUND: copy.journey.checkMissing,
    UNSUPPORTED_MEDIA_TYPE: labels.unsupported,
    PAYLOAD_TOO_LARGE: labels.compression,
    VALIDATION_ERROR: labels.validation,
    IDEMPOTENCY_KEY_REUSED: labels.rejectedUpload,
    RATE_LIMITED: labels.limited,
    INTERNAL: labels.server,
  }

  return <div className="photo-capture">
    {failed && <p role="alert">{(error && errors[error]) || labels.uploadFailed}</p>}
    {preview && <img ref={image} alt={labels.alt} />}
    <fieldset disabled={checking}>
      <div className="photo-actions">
        <label>
          <Icon name="camera" />{labels.camera}
          <input type="file" aria-describedby="photo-formats" accept={formats} capture="environment" onChange={choose} />
        </label>
        <label>
          <Icon name="photo" />{preview ? labels.replace : labels.gallery}
          <input type="file" aria-describedby="photo-formats" accept={formats} onChange={choose} />
        </label>
        {selection.status !== 'empty' &&
          <button type="button" onClick={() => void select()}>{labels.remove}</button>}
      </div>
      <p className="photo-hint" id="photo-formats">{labels.formats}</p>
      <label>
        {labels.type}
        <select value={declared ?? ''} onChange={event => {
          discardAction()
          setDeclared(itemTypes.find(type => type === event.target.value))
        }}>
          <option value="">{labels.unspecified}</option>
          {itemTypes.map(type => <option key={type} value={type}>{labels.types[type]}</option>)}
        </select>
      </label>
    </fieldset>
    {selection.status === 'processing' && <p role="status">{labels.processing}</p>}
    {selection.status === 'invalid' && <p role="alert">{labels[selection.reason]}</p>}
    {preview && <p className="photo-hint">{labels.hint}</p>}
    <nav aria-label={labels.title}>
      <button disabled={checking} onClick={() => dispatch({ type: 'reset' })}>{copy.donation.back}</button>
      {selection.status === 'empty' &&
        <button onClick={() => dispatch({ type: 'preview', step: 'assessment' })}>{labels.skip}</button>}
      {preview && !mustReplace &&
        <button className="photo-submit" aria-live="polite" disabled={checking} onClick={submit}>
          {checking ? labels.checking : error === 'CHECK_EXPIRED' ? labels.recheck : failed ? copy.retry : labels.submit}
        </button>}
    </nav>
  </div>
}
