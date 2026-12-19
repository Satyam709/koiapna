import type { Labels } from './copy'
import type { Schema } from './foodApi'
import type { Copy } from '../../lib/i18n'

export function Failure({ copy, request }: { copy: Copy; request: { error?: number; code?: string } }) {
  const t = copy.food
  const { error, code } = request
  if (error === undefined) return null
  return <p className="error" role="alert">{code === 'TOO_LATE' ? t.late : code === 'CHECKLIST_REQUIRED' ? t.check :
    error === 401 || error === 403 ? t.auth : error === 404 ? t.missing : error === 409 ? t.conflict :
    error === 413 || error === 415 ? t.audioError : error === 429 ? copy.donation.photo.limited :
    error === 422 ? copy.report.validation : t.failed}</p>
}

export function Sites({ sites, value, change, t, area }: {
  sites: Schema['Site'][]; value: string; change: (id: string) => void; t: Labels; area?: boolean
}) {
  return sites.length ? <label>{area ? t.area : t.site}
    <select required value={value} onChange={e => change(e.target.value)}>
      <option value="">{t.select}</option>
      {sites.map(s => <option key={s.site_id} value={s.site_id}>{s.name}</option>)}
    </select>
  </label> : <p role="status">{t.empty}</p>
}
