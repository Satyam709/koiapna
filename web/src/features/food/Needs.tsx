import { Notice, Toast } from '../../ui/Kit'
import { useValidation } from '../../lib/useValidation'
import { useState } from 'react'
import type { Copy } from '../../lib/i18n'
import { useSubmission } from '../../lib/useSubmission'
import { itemTypes, sizes } from '../give-warmth/donationDetails'
import { asUTC } from '../give-warmth/handoffRequest'
import { displayTime, localTime, type Client, type Need, type Schema } from './foodApi'
import { Failure, Sites } from './Shared'
import { useLoad } from '../give-warmth/useLoad'

export type StaffProps = { client: Client; copy: Copy; sites: Schema['Site'][] }
type Line = Schema['NeedLineInput']
const blank: Line = { item_type: 'blanket', size: 'adult', qty: 1 }

function Editor({ copy, sites, client, need, close }: StaffProps & { need?: Need; close: (n?: Need) => void }) {
  const t = copy.food
  const a = copy.donation.assessment
  const [kind, setKind] = useState<Need['type']>(need?.type ?? 'meals')
  const [site, setSite] = useState(need?.site_id ?? '')
  const [deadline, setDeadline] = useState(need ? localTime(need.deadline) : '')
  const [urgency, setUrgency] = useState(need?.urgency ?? 2)
  const [note, setNote] = useState(need?.note ?? '')
  const [meals, setMeals] = useState(need?.meals?.toString() ?? '')
  const [status, setStatus] = useState<Schema['PatchNeedRequest']['status']>(null)
  const [lines, setLines] = useState<Line[]>(need?.items?.map(({ item_type, size, qty }) => ({ item_type, size, qty })) ?? [blank])
  const request = useSubmission<Need>(close)
  const validation = useValidation()
  const update = (index: number, patch: Partial<Line>) =>
    setLines(lines.map((line, i) => i === index ? { ...line, ...patch } : line))

  return <form ref={validation.form} className="donation-card" noValidate onChange={() => { request.reset(); validation.clear() }} onSubmit={e => {
    e.preventDefault()
    if (!e.currentTarget.checkValidity()) {
      return validation.report()
    }
    const time = need && localTime(need.deadline) === deadline ? need.deadline : asUTC(deadline)
    if (!time || (!need && !site) || (kind === 'meals' ? !Number.isSafeInteger(+meals) || +meals < 1 :
      lines.some(l => !Number.isSafeInteger(l.qty) || l.qty < 1))) return validation.report()
    const data = { deadline: time, urgency, note: note.trim() || null,
      items: kind === 'items' ? lines : null, meals: kind === 'meals' ? +meals : null }
    void request.submit(() => need ? client.edit(need.need_id, { ...data, status }) :
      client.create({ ...data, type: kind, site_id: site, case_id: null, lat: null, lng: null }))
  }}>
    <fieldset disabled={request.busy}>
      <legend>{need ? t.edit : t.add}</legend>
      {need ? <p>{need.need_id} · {t.kinds[kind]} · {sites.find(s => s.site_id === site)?.name ?? site}</p> : <>
        <Sites sites={sites.filter(s => s.kind === 'shelter' || s.kind === 'outreach_point')} t={t} value={site} change={setSite} />
        <label>{t.type}<select value={kind} onChange={e => setKind(e.target.value as Need['type'])}>
          <option value="meals">{t.kinds.meals}</option><option value="items">{t.kinds.items}</option>
        </select></label>
      </>}
      {kind === 'meals' ? <label>{t.kinds.meals}<input type="number" min="1" required value={meals}
        onChange={e => setMeals(e.target.value)} /></label> : <>
        {lines.map((line, i) => <fieldset className="line" key={i}>
          <legend>{t.kinds.items} {i + 1}</legend>
          <label>{a.type}<select value={line.item_type} onChange={e => update(i, { item_type: e.target.value as Line['item_type'] })}>
            {itemTypes.map(k => <option key={k} value={k}>{copy.donation.photo.types[k]}</option>)}
          </select></label>
          <label>{a.size}<select value={line.size} onChange={e => update(i, { size: e.target.value as Line['size'] })}>
            {sizes.map(k => <option key={k} value={k}>{a.sizes[k]}</option>)}
          </select></label>
          <label>{a.quantity}<input type="number" min="1" required value={line.qty || ''}
            onChange={e => update(i, { qty: Number(e.target.value) })} /></label>
          {lines.length > 1 && <button type="button" onClick={() => {
            request.reset()
            setLines(lines.filter((_, j) => i !== j))
          }}>{t.remove}</button>}
        </fieldset>)}
        <button type="button" onClick={() => { request.reset(); setLines([...lines, blank]) }}>{t.addLine}</button>
      </>}
      <label>{t.deadline}<input required type="datetime-local" value={deadline} onChange={e => setDeadline(e.target.value)} /></label>
      <label>{t.urgency}<select value={urgency} onChange={e => setUrgency(+e.target.value)}>
        {[1, 2, 3].map(n => <option key={n}>{n}</option>)}
      </select></label>
      <label>{t.note}<textarea maxLength={500} value={note} onChange={e => setNote(e.target.value)} /></label>
      {need && <label>{t.state}<select value={status ?? ''} onChange={e => setStatus((e.target.value || null) as typeof status)}>
        <option value="">{t.unchanged}</option>
        <option value="cancelled">{t.states.cancelled}</option><option value="fulfilled">{t.states.fulfilled}</option>
      </select></label>}
      {validation.invalid && <p {...validation.errorProps}>{t.invalidNeed}</p>}
      <Failure request={request} copy={copy} />
      <button className="primary" aria-live="polite">{request.busy ? t.sending : request.error !== undefined ? copy.retry : need ? t.save : t.add}</button>
      <button type="button" onClick={() => close()}>{t.cancel}</button>
    </fieldset>
  </form>
}

export function Needs(props: StaffProps) {
  const { copy, client, sites } = props
  const t = copy.food
  const { resource, retry } = useLoad(client.needs)
  const [editing, edit] = useState<Need | 'new'>()
  const [kind, filter] = useState('')
  const [status, setStatus] = useState('')
  const [saved, save] = useState<Need>()
  if (editing) return <Editor {...props} need={editing === 'new' ? undefined : editing} close={n => {
    edit(undefined)
    if (n) { save(n); filter(''); setStatus(''); retry() }
  }} />
  if (resource.status === 'loading') return <p role="status">{t.loading}</p>
  if (resource.status !== 'ready') return <><Failure copy={copy} request={{ error: resource.httpStatus ?? 0 }} /><button onClick={retry}>{copy.retry}</button></>
  const needs = resource.data.filter(n => (!kind || kind === n.type) && (!status || status === n.status))
  return <>
    {saved && <Toast>{t.saved} · {saved.need_id}</Toast>}
    <button className="primary" onClick={() => edit('new')}>{t.add}</button>
    <div className="filter-bar">
      <label>{t.type}<select value={kind} onChange={e => filter(e.target.value)}>
        <option value="">{t.all}</option>
        {Object.entries(t.kinds).map(([k,v]) => <option key={k} value={k}>{v}</option>)}
      </select></label>
      <label>{t.state}<select value={status} onChange={e => setStatus(e.target.value)}>
        <option value="">{t.all}</option>
        {Object.entries(t.states).map(([k,v]) => <option key={k} value={k}>{v}</option>)}
      </select></label>
    </div>
    {!needs.length && <Notice>{t.empty}</Notice>}
    {needs.map(n => <article key={n.need_id} className="donation-card">
      <small>{n.need_id} · {t.states[n.status]}</small>
      <h2>{t.kinds[n.type]} · {sites.find(s => s.site_id === n.site_id)?.name ?? n.site_id}</h2>
      <p>{t.deadline} · {displayTime(n.deadline)}<br />{t.urgency} · {n.urgency}</p>
      {n.meals !== null && <p>{t.kinds.meals} · {n.meals} ({t.fulfilled} {n.meals_fulfilled})</p>}
      {n.items?.map((line, i) => <p key={i}>{copy.donation.photo.types[line.item_type]} · {copy.donation.assessment.sizes[line.size]}
        {' × '}{line.qty} ({t.fulfilled} {line.fulfilled})</p>)}
      {n.note && <p>{n.note}</p>}
      {n.type !== 'outreach' && <button onClick={() => edit(n)}>{t.edit}</button>}
    </article>)}
  </>
}
