import { useValidation } from '../../lib/useValidation'
import { useCallback, useEffect, useRef, useState } from 'react'
import type { Copy } from '../../lib/i18n'
import { useSubmission } from '../../lib/useSubmission'
import { donationApi } from '../give-warmth/donationApi'
import { LocateButton } from '../give-warmth/Location'
import { useLoad } from '../give-warmth/useLoad'
import { displayTime, food, localTime, makeOffer, type FoodFields, type Schema } from './foodApi'
import { Failure, Sites } from './Shared'
import { Voice } from './Voice'

function Area({ copy, site }: { copy: Copy; site: Schema['Site'] }) {
  const t = copy.food
  const load = useCallback((signal: AbortSignal) =>
    donationApi.getNeedsSummary({ lat: site.lat, lng: site.lng }, signal), [site])
  const { resource, retry } = useLoad(load)
  if (resource.status === 'loading') return <p role="status">{t.loading}</p>
  if (resource.status !== 'ready') return <button onClick={retry}>{t.failed} {copy.retry}</button>
  return <p role="status">{t.summary} {resource.data.radius_km} {copy.km} · {resource.data.meals}</p>
}

function Demand({ copy }: { copy: Copy }) {
  const [id, setId] = useState('')
  const { resource, retry } = useLoad(useCallback((signal: AbortSignal) => donationApi.listSites(undefined, signal), []))
  const t = copy.food
  const sites = resource.status === 'ready' ? resource.data : []
  const site = sites.find(s => s.site_id === id)
  return <details className="donation-card">
    <summary>{t.demand}</summary>
    <p>{t.match}</p>
    {resource.status === 'loading' ? <p role="status">{t.loading}</p> : resource.status !== 'ready'
      ? <button onClick={retry}>{t.failed} {copy.retry}</button>
      : <Sites t={t} area sites={sites} value={id} change={setId} />}
    {site && <Area key={id} copy={copy} site={site} />}
  </details>
}

function Receipt({ copy, initial, restart }: { copy: Copy; initial: Schema['FoodLot']; restart: () => void }) {
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => { heading.current?.focus() }, [])
  const [lot, update] = useState(initial)
  const request = useSubmission<Schema['FoodLot']>(update)
  const t = copy.food
  return <div className="donation-card">
    <h2 tabIndex={-1} ref={heading}><span role="status">{t.success}</span></h2>
    <small>{lot.offer_id}</small>
    <h3 aria-live="polite">{t.lots[lot.status]}</h3>
    {lot.status_reason && <p>{lot.status_reason}</p>}
    <p>{lot.dishes.join(', ')} · {lot.portions}</p>
    <p>{t.safe} · {displayTime(lot.safe_until)}</p>
    <p>{t.allocated} · {lot.portions_allocated} · {t.delivered} · {lot.portions_delivered}</p>
    <Failure request={request} copy={copy} />
    <button disabled={request.busy} onClick={() => request.submit(() => signal => food.status(lot.offer_id, signal))}>
      {request.busy ? t.loading : t.refresh}
    </button>
    <button onClick={restart}>{copy.donation.restart}</button>
  </div>
}

export function OfferPage({ copy }: { copy: Copy }) {
  const [lot, setLot] = useState<Schema['FoodLot']>()
  return lot ? <Receipt copy={copy} initial={lot} restart={() => setLot(undefined)} />
    : <OfferForm copy={copy} done={setLot} />
}

function OfferForm({ copy, done }: { copy: Copy; done: (lot: Schema['FoodLot']) => void }) {
  const t = copy.food
  const [fields, set] = useState<FoodFields>({ dishes: '', portions: '', storage: '', veg: '', cooked_at: '',
    pickup_by: '', lat: '', lng: '', address: '', checklist_ok: false })
  const [draft, setDraft] = useState<Schema['FoodLotDraft']>()
  const [locked, lock] = useState(false)
  const validation = useValidation()
  const request = useSubmission(done)
  function edit(patch: Partial<FoodFields>) {
    validation.clear()
    request.reset()
    set(prev => ({ ...prev, ...patch }))
  }
  function input(name: keyof Omit<FoodFields, 'checklist_ok'>) {
    return { value: fields[name], onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
      edit({ [name]: e.target.value }) }
  }
  return <>
    <p>{t.intro}</p>
    <Demand copy={copy} />
    <fieldset disabled={request.busy}>
      <Voice copy={copy} lock={lock} apply={value => {
        setDraft(value)
        edit({ dishes: value.dishes.join(', '), portions: value.portions?.toString() ?? '',
          veg: value.veg === null ? '' : value.veg ? 'yes' : 'no', storage: value.storage ?? '',
          cooked_at: value.cooked_at ? localTime(value.cooked_at) : '', checklist_ok: false })
      }} />
    </fieldset>
    <form ref={validation.form} className="donation-card" autoComplete="off" noValidate onSubmit={e => {
      e.preventDefault()
      if (locked || request.busy) return
      const body = makeOffer(fields, draft?.draft_id ?? null)
      if (!body || !e.currentTarget.checkValidity()) {
        return validation.report()
      }
      void request.submit(() => food.offer(body))
    }}>
      <fieldset disabled={locked || request.busy}>
        <legend>{t.offer}</legend>
        {draft && <div role="status"><blockquote>{draft.transcript}</blockquote>{t.review}</div>}
        <div className="offer-fields">
          <label>{t.dishes}<input required {...input('dishes')} /></label>
          <label>{t.portions}<input type="number" min="1" required {...input('portions')} /></label>
          <label>{t.diet}<select required {...input('veg')}>
            <option value="">{t.select}</option><option value="yes">{t.yes}</option><option value="no">{t.no}</option>
          </select></label>
          <label>{t.storage}<select required {...input('storage')}>
            <option value="">{t.select}</option>
            {Object.entries(t.stores).map(([v, label]) => <option value={v} key={v}>{label}</option>)}
          </select></label>
          <label>{t.cooked}<input type="datetime-local" required {...input('cooked_at')} /></label>
          <label>{t.pickup}<input type="datetime-local" {...input('pickup_by')} /></label>
        </div>
        <h2>{t.place}</h2>
        <LocateButton copy={copy} pickup key={[fields.lat, fields.lng, request.busy].join(':')}
          onPosition={({ lat, lng }) => edit({ lat: String(lat), lng: String(lng) })} />
        <div className="coordinates">
          {(['lat', 'lng'] as const).map(k => <label key={k}>{copy.journey.fields[k]}
            <input required type="number" step="any" min={k === 'lat' ? -90 : -180} max={k === 'lat' ? 90 : 180} inputMode="decimal" {...input(k)} /></label>)}
        </div>
        <label>{t.address}<input maxLength={500} {...input('address')} /></label>
        <label className="check"><input type="checkbox" required checked={fields.checklist_ok}
          onChange={e => edit({ checklist_ok: e.target.checked })} />{t.check}</label>
        {validation.invalid && <p {...validation.errorProps}>{t.invalid}</p>}
        <Failure request={request} copy={copy} />
        <button className="primary" aria-live="polite">{request.busy ? t.sending : request.error !== undefined ? copy.retry : t.offer}</button>
      </fieldset>
    </form>
  </>
}
