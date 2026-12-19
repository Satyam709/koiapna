import { useEffect, useRef, useState, type Dispatch, type FormEvent } from 'react'
import type { Copy } from '../../lib/i18n'
import { donationApi } from './donationApi'
import type { DonationAction, DonationState } from './donationReducer'
import { creationRequest, emptyPickup, pickupErrors, type HandoffDraft, type PickupFields, type Site } from './handoffRequest'
import { LocateButton } from './Location'
import { useLoad } from './useLoad'

type HandoffState = Extract<DonationState, { step: 'handoff' }>
type Props = { copy: Copy; state: HandoffState; dispatch: Dispatch<DonationAction> }
const loadSites = (signal: AbortSignal) => donationApi.listSites({ kind: 'collection_point' }, signal)

export function SiteDetails({ site }: { site: Site }) {
  return <span className="site-details">
    <strong>{site.name}</strong>
    {site.address && <span>{site.address}</span>}
    {site.opening_hours && <span>{site.opening_hours}</span>}
  </span>
}

function PickupForm({ copy, fields, onChange, attempted }: {
  copy: Copy; fields: PickupFields; onChange: (fields: PickupFields) => void; attempted: boolean
}) {
  const labels = copy.journey
  const errors = pickupErrors(fields)
  const latest = useRef(fields)
  useEffect(() => { latest.current = fields }, [fields])
  function field(key: keyof PickupFields, type = 'text') {
    const error = attempted && errors[key]
    return <div className="pickup-field">
      <label htmlFor={key}>{labels.fields[key]}</label>
      <input id={key} type={type} required autoComplete="off" value={fields[key]}
        maxLength={key === 'address' ? 500 : undefined}
        inputMode={key === 'lat' || key === 'lng' ? 'decimal' : undefined}
        aria-invalid={error} aria-describedby={error ? key + '-error' : undefined}
        onChange={event => onChange({ ...fields, [key]: event.target.value })} />
      {error && <span role="alert" id={key + '-error'}>{labels.errors[key]}</span>}
    </div>
  }
  return <div className="pickup-fields">
    <p>{labels.request}</p>
    {field('slot_start', 'datetime-local')}
    {field('slot_end', 'datetime-local')}
    {field('address')}
    <p>{labels.private}</p>
    <LocateButton key={fields.lat + ':' + fields.lng} copy={copy} pickup
      onPosition={({ lat, lng }) => onChange({ ...latest.current, lat: String(lat), lng: String(lng) })} />
    {field('lat')}
    {field('lng')}
  </div>
}

export function Handoff({ copy, state, dispatch }: Props) {
  const labels = copy.journey
  const { resource, retry } = useLoad(loadSites)
  const sites = resource.status === 'ready' ? resource.data.filter(site => site.kind === 'collection_point') : []
  const [attempted, setAttempted] = useState(false)
  const active = useRef<AbortController | null>(null)
  const saving = state.status === 'creating'
  const draft: HandoffDraft = state.draft ?? { method: 'drop_off', siteId: '' }
  const drop = draft.method === 'drop_off'
  const selected = drop ? sites.find(site => site.site_id === draft.siteId) : undefined
  const details = state.details
  const code = state.status === 'createFailed' ? state.error : undefined
  const conflict = code === 'IDEMPOTENCY_KEY_REUSED'
  useEffect(() => () => active.current?.abort(), [])

  function update(next: HandoffDraft) {
    if (active.current) return
    dispatch({ type: 'chooseHandoff', draft: next, handoff: next.method })
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (active.current || saving || conflict) return
    setAttempted(true)
    if (Date.parse(state.check.expires_at) <= Date.now()) {
      dispatch({ type: 'expire', check: state.check })
      return
    }
    const body = creationRequest(state.check, details, draft, sites)
    if (!body || state.status === 'reviewed') {
      const form = event.currentTarget
      requestAnimationFrame(() => form.querySelector<HTMLInputElement>('[aria-invalid=true], :invalid')?.focus())
      return
    }
    const controller = new AbortController()
    active.current = controller
    const attempt = Symbol()
    const key = state.submissionKey ?? crypto.randomUUID()
    dispatch({ type: 'startCreation', attempt, key })
    try {
      const send = donationApi.prepareItemCreation(body, key)
      const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(30000)])
      const { data, error } = await send(signal)
      if (controller.signal.aborted) return
      if (data && data.check_id === body.check_id && /^GM-[A-Z0-9]{4}$/.test(data.item_code)) {
        const site = data.drop_site_id === selected?.site_id ? selected : undefined
        dispatch({ type: 'creationSucceeded', attempt, item: data, site })
        return
      }
      dispatch({ type: 'creationFailed', attempt, error: error?.error.code })
    } catch {
      if (!controller.signal.aborted) dispatch({ type: 'creationFailed', attempt })
    }
    active.current = null
  }

  return <form className="handoff" noValidate autoComplete="off" onSubmit={submit}>
    {state.status === 'reviewed' && <p className="review-note">{copy.donation.assessment.saved}</p>}
    <div className="handoff-summary">
      <strong>{details.item_type && copy.donation.photo.types[details.item_type]} · {details.size &&
        copy.donation.assessment.sizes[details.size]} × {details.quantity}</strong>
      <button type="button" disabled={saving} onClick={() => dispatch({ type: 'backToDetails' })}>
        {copy.donation.assessment.edit}
      </button>
    </div>
    <fieldset disabled={saving}>
      <legend>{labels.choose}</legend>
      <div className="method-options">
        {(['drop_off', 'pickup'] as const).map(method => <label key={method}>
          <input type="radio" name="method" checked={draft.method === method} onChange={() => {
            setAttempted(false)
            update(method === 'drop_off' ? { method, siteId: '' } : { method, fields: emptyPickup })
          }} />
          {method === 'drop_off' ? copy.donation.dropOff : copy.donation.pickup}
        </label>)}
      </div>
      {drop ? <fieldset className="sites">
        <legend>{labels.points}</legend>
        {resource.status === 'loading' ? <p role="status">{labels.loadingSites}</p>
          : !sites.length ? <>
            <p role="alert">{resource.status === 'ready' ? labels.noSites : labels.sitesError}</p>
            <button type="button" onClick={retry}>{copy.retry}</button>
          </> : sites.map(site => <label key={site.site_id}>
            <input type="radio" name="site" required
              aria-invalid={attempted && !selected} aria-describedby={attempted && !selected ? 'site-error' : undefined} checked={draft.siteId === site.site_id}
              onChange={() => update({ method: 'drop_off', siteId: site.site_id })} />
            <SiteDetails site={site} />
          </label>)}
        {attempted && !!sites.length && !selected && <p role="alert" id="site-error">{labels.selectSite}</p>}
      </fieldset> : <PickupForm copy={copy} fields={draft.fields} attempted={attempted}
        onChange={fields => update({ method: 'pickup', fields })} />}
    </fieldset>
    {state.status === 'createFailed' && <p role="alert">{conflict ? labels.conflict :
      code === 'VALIDATION_ERROR' ? labels.validation :
      code === 'RATE_LIMITED' ? copy.donation.photo.limited : labels.submitError}</p>}
    <button type="submit" aria-live="polite" className="continue-donation" disabled={saving || conflict || (drop && !sites.length)}>
      {saving ? labels.saving : state.status === 'createFailed' ? copy.retry : labels.submit}
    </button>
  </form>
}
