import type { Copy } from '../lib/i18n'
import { displayTime } from '../features/food/foodApi'
import type { Snapshot } from './api'
import type { Labels } from './copy'

export type Layer = keyof Labels['layers']
export type Point = {
  id: string; label: string; info: string; layer: Layer; lat: number; lng: number; link?: string; until?: string
}
export function validLocation(p: Pick<Point,'lat'|'lng'>) {
  return Number.isFinite(p.lat) && Math.abs(p.lat) <= 90 && Number.isFinite(p.lng) && Math.abs(p.lng) <= 180
}
export function locations(state: Snapshot, copy: Copy, layer: Layer | '') {
  const t = copy.desk
  const rows: Point[] = []
  for (const site of state.sites) {
    const occupancy = site.capacity && site.last_night_occupancy !== null
      ? Math.round(100 * site.last_night_occupancy / site.capacity) + '%' : '—'
    const lines = state.stock.filter(s => s.site_id === site.site_id).map(s =>
      copy.donation.photo.types[s.item_type] + ' · ' + copy.donation.assessment.sizes[s.size] + ' · ' +
      copy.food.available + ' ' + s.available + ' · ' + copy.food.reserved + ' ' + s.reserved)
    if (site.kind === 'shelter') lines.unshift(t.occupancy + ' ' + occupancy)
    rows.push({ id: site.site_id, label: site.name, lat: site.lat, lng: site.lng,
      layer: site.kind === 'shelter' ? 'shelter' : site.kind === 'outreach_point' ? 'outreach' : 'stock', info: lines.join(' / ') })
  }
  for (const c of state.cases) rows.push({ id: c.case_id, label: c.case_id, lat: c.lat, lng: c.lng, layer: 'cases',
    info: copy.report.risks[c.triage.risk] + ' · ' + copy.report.states[c.status],
    link: '/coordinator/cases/' + c.case_id })
  for (const v of state.volunteers) rows.push({ id: v.volunteer_id, label: v.display_name, lat: v.lat, lng: v.lng,
    layer: 'vans', info: (v.on_shift ? t.shift : t.off) + (v.location_updated_at ? ' · ' + displayTime(v.location_updated_at) : '') })
  for (const f of state.food_lots) rows.push({ id: f.offer_id, label: f.offer_id, lat: f.lat, lng: f.lng, layer: 'food',
    info: [f.dishes.join(', '), f.portions, copy.food.lots[f.status], copy.food.safe, displayTime(f.safe_until)].join(' · '),
    until: f.safe_until })
  for (const task of state.tasks) {
    if (!['offered','claimed','picked','escalated'].includes(task.status)) continue
    for (const k of ['pickup', 'drop'] as const) rows.push({ id: task.task_id + '-' + k, label: task.task_id + ' · ' + copy.volunteer[k],
      layer: 'tasks', lat: task[k].lat, lng: task[k].lng, info: task[k].name + ' · ' + copy.volunteer.states[task.status],
      link: '/coordinator/tasks/' + task.task_id })
  }
  if (layer === 'mismatch') return rows.filter(p => p.layer === 'cases' || p.layer === 'shelter')
  if (layer === 'hotspots') {
    const areas = new Map<string, Point & { count: number }>()
    if (state.cold_night) for (const c of state.cases) {
      const id = c.geohash?.slice(0,6)
      if (id?.length !== 6) continue
      const area = areas.get(id) ?? { id, label: id, layer, lat: c.lat, lng: c.lng, count: 0, info: '' }
      area.info = t.tabs.cases + ' · ' + ++area.count
      areas.set(id, area)
    }
    return [...areas.values()]
  }
  return rows.filter(p => !layer || p.layer === layer)
}
