import { Icon } from '../../ui/Kit'
import { useCallback, useEffect, useRef, useState } from 'react'
import type { Copy } from '../../lib/i18n'
import { donationApi } from './donationApi'
import { useLoad } from './useLoad'

type Position = { lat: number; lng: number }

export function LocateButton({ copy, pickup, onPosition }: {
  copy: Copy; pickup?: boolean; onPosition: (position: Position) => void
}) {
  const [status, setStatus] = useState<'idle' | 'locating' | 'error'>('idle')
  const active = useRef(false)
  const labels = copy.journey
  useEffect(() => () => { active.current = false }, [])

  function locate() {
    if (!navigator.geolocation) return setStatus('error')
    active.current = true
    setStatus('locating')
    navigator.geolocation.getCurrentPosition(({ coords }) => {
      if (!active.current) return
      setStatus('idle')
      onPosition({ lat: coords.latitude, lng: coords.longitude })
    }, () => {
      if (active.current) setStatus('error')
    }, { timeout: 10000 })
  }

  return <>
    <button type="button" aria-live="polite" disabled={status === 'locating'} onClick={locate}>
      <Icon name="pin" size={18} />
      {status === 'locating' ? labels.locating : pickup ? labels.useLocation : labels.nearby}
    </button>
    {status === 'error' && <p role="alert">{labels.noLocation} {pickup && labels.manual}</p>}
  </>
}

export function NearbyNeeds({ copy }: { copy: Copy }) {
  const [point, setPoint] = useState<Position>()
  return point ? <Summary point={point} copy={copy} /> : <LocateButton copy={copy} onPosition={setPoint} />
}

function Summary({ point, copy }: { point: Position; copy: Copy }) {
  const load = useCallback((signal: AbortSignal) => donationApi.getNeedsSummary(point, signal), [point])
  const { resource, retry } = useLoad(load)
  if (resource.status === 'loading') return <p role="status">{copy.loading}</p>
  if (resource.status !== 'ready') return <>
    <p role="alert">{copy.journey.needsError}</p>
    <button onClick={retry}>{copy.retry}</button>
  </>
  if (!resource.data.lines.length) return <p role="status">{copy.journey.noNeeds}</p>
  return <ul>{resource.data.lines.map(({ size, item_type, qty }) =>
    <li key={item_type + size}>{copy.donation.photo.types[item_type]} · {copy.donation.assessment.sizes[size]} × {qty}</li>
  )}</ul>
}
