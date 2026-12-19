import { layoutMarkers } from './markerLayout'
import { Panel, Button } from '../ui/Kit'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router'
import type { Map as MapLibre, Marker } from 'maplibre-gl'
import { mockMode } from '../lib/api'
import type { Copy } from '../lib/i18n'
import type { Snapshot } from './api'
import { locations, validLocation, type Layer, type Point } from './locations'

const styleUrl = URL.parse(import.meta.env.VITE_LOCATION_STYLE_URL || '')
const key = import.meta.env.VITE_LOCATION_BROWSER_KEY
const configured = styleUrl?.protocol === 'https:' && /^maps\.geo\.[a-z0-9-]+\.amazonaws\.com$/.test(styleUrl.hostname) && !!key

function Canvas({ points, selected, select, copy }: {
  points: Point[]; selected: string; select: (id: string) => void; copy: Copy
}) {
  const host = useRef<HTMLDivElement>(null)
  const [map, setMap] = useState<MapLibre>()
  const [failed, fail] = useState(false)
  const markers = useRef(new Map<string, Marker>())
  const lib = useRef<typeof import('maplibre-gl') | null>(null)
  const fitted = useRef(false)
  useEffect(() => {
    let closed = false
    let instance: MapLibre | undefined
    const pins = markers.current
    async function mount() {
      const [gl, worker] = await Promise.all([import('maplibre-gl'),
        import('maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'), import('maplibre-gl/dist/maplibre-gl.css')])
      if (closed || !host.current) return
      lib.current = gl
      gl.setWorkerUrl(worker.default)
      instance = new gl.Map({
        container: host.current,
        locale: {
          'Map.Title': copy.desk.map,
          'NavigationControl.ZoomIn': copy.desk.zoomIn,
          'NavigationControl.ZoomOut': copy.desk.zoomOut,
          'AttributionControl.ToggleAttribution': copy.desk.attribution,
        },
        style: mockMode ? { version: 8, sources: {}, layers: [
          { id: 'plain', type: 'background', paint: { 'background-color': '#e6efe9' } },
        ] } : styleUrl!.href,
        transformRequest(url) {
          const target = URL.parse(url)
          if (!mockMode && target && target.origin === styleUrl?.origin) {
            target.searchParams.set('key', key)
            return { url: target.href }
          }
          return { url }
        },
      })
      instance.on('error', () => { if (!closed) fail(true) })
      instance.addControl(new gl.NavigationControl({ showCompass: false }))
      setMap(instance)
    }
    if (!failed) void mount().catch(() => { if (!closed) fail(true) })
    return () => {
      closed = true
      pins.forEach(pin => pin.remove())
      pins.clear()
      instance?.remove()
    }
  }, [failed])
  useEffect(() => {
    if (!map || !lib.current || failed) return
    const valid = points.filter(validLocation)
    const visible = new Set(valid.map(p => p.id))
    const bounds = new lib.current.LngLatBounds()
    markers.current.forEach((marker,id) => {
      if (!visible.has(id)) { marker.remove(); markers.current.delete(id) }
    })
    for (const p of valid) {
      let marker = markers.current.get(p.id)
      if (!marker) {
        const element = document.createElement('button')
        element.type = 'button'
        element.onfocus = () => {
          const point = markers.current.get(p.id)?.getLngLat()
          if (point && !map.getBounds().contains(point)) map.panTo(point, { duration: 0 })
        }
        element.onclick = () => select(p.id)
        marker = new lib.current.Marker({ element }).setLngLat([p.lng,p.lat]).addTo(map)
        markers.current.set(p.id, marker)
      }
      const el = marker.getElement()
      el.classList.add('pin', p.layer)
      el.setAttribute('aria-label', copy.desk.layers[p.layer] + ' · ' + p.label)
      el.setAttribute('aria-pressed', String(p.id === selected))
      el.textContent = p.layer === 'hotspots' ? p.info.split(' · ')[1] ?? '' : copy.desk.layers[p.layer].slice(0,1)
      marker.setLngLat([p.lng, p.lat])
      bounds.extend([p.lng,p.lat])
    }
    const fit = () => {
      if (valid.length) map.fitBounds(bounds, { padding: 48, duration: 0, maxZoom: 14 })
    }
    if (valid.length && !fitted.current) {
      fit()
      fitted.current = true
    }
    const arrange = () => layoutMarkers(map, markers.current.values())
    arrange()
    map.on('moveend', arrange)
    map.on('resize', fit)
    return () => {
      map.off('moveend', arrange)
      map.off('resize', fit)
    }
  }, [map, points, select, selected, copy, failed])
  useEffect(() => {
    const marker = markers.current.get(selected)
    if (map && marker && !failed) map.panTo(marker.getLngLat(), { duration: 0 })
  }, [selected, map, failed])
  if (failed) return <p role="status">{copy.desk.fallback}</p>
  return <div role="region" ref={host} className="operations-canvas" aria-label={copy.desk.map} />
}

function Countdown({ iso }: { iso: string }) {
  const [now, tick] = useState(Date.now)
  useEffect(() => {
    const timer = window.setInterval(() => tick(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  const seconds = Math.max(0, Math.ceil((Date.parse(iso) - now) / 1000))
  return <span role="timer"> · {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2,'0')}</span>
}

export function MapView({ state, copy }: { state: Snapshot; copy: Copy }) {
  const [filter, setLayer] = useState<Layer | ''>('')
  const layer = filter === 'hotspots' && !state.cold_night ? '' : filter
  const [list, setList] = useState(false)
  const [selected, select] = useState('')
  const t = copy.desk
  const points = useMemo(() => locations(state, copy, layer), [state,copy,layer])
  const current = points.find(p => p.id === selected)
  return <Panel className="map-panel">
    <div className="row"><h2>{t.map}</h2>
      <label>{t.layer}<select value={layer} onChange={e => { setLayer(e.target.value as Layer); select('') }}>
        <option value="">{copy.food.all}</option>
        {Object.entries(t.layers).map(([k,v]) => k !== 'hotspots' || state.cold_night ? <option key={k} value={k}>{v}</option> : null)}
      </select></label>
      {(configured || mockMode) && <Button icon="list" aria-pressed={list} onClick={() => setList(!list)}>{t.list}</Button>}
    </div>
    {layer === 'mismatch' && <p>{t.comparison}</p>}
    {layer === 'hotspots' && <p>{t.areas}</p>}
    {!points.length && <p role="status">{copy.food.empty}</p>}
    {current && <div className="selection" aria-live="polite">
      <strong>{current.label}</strong> · {current.info}
      {current.until && <Countdown iso={current.until} />}
      {current.link && <> · <Link to={current.link}>{t.details}</Link></>}
    </div>}
    <div className="locations">
      {!list && (configured || mockMode) && points.some(validLocation) ?
        <Canvas key={layer + copy.language} points={points} copy={copy} selected={selected} select={select} /> :
        !configured && !mockMode && <p>{t.fallback}</p>}
      <div className="places" role="group" aria-label={t.map + " · " + t.list}>
        {points.map(p => <button key={p.id} aria-pressed={selected === p.id} onClick={() => select(p.id)}>
          <span className={'legend ' + p.layer}>{t.layers[p.layer]}</span> {p.label}
          <span>{p.info}{p.until && <Countdown iso={p.until} />}</span>
          <span>{validLocation(p) ? p.lat + ', ' + p.lng : t.location}</span>
        </button>)}
      </div>
    </div>
    <small>{mockMode && !list ? t.sample : t.credit}</small>
  </Panel>
}
