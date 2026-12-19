import { Badge, Notice } from '../../ui/Kit'
import { StaffAccess } from '../../lib/StaffAccess'
import { useCallback, useMemo } from 'react'
import { Link } from 'react-router'
import { api, mockMode } from '../../lib/api'
import type { Copy } from '../../lib/i18n'
import { donationApi } from '../give-warmth/donationApi'
import { useLoad } from '../give-warmth/useLoad'
import { foodClient } from './foodApi'
import { OfferPage } from './Offer'
import { ScanPage } from './Scan'
import { Needs } from './Needs'
import './food.css'

type Props = { copy: Copy; page: 'title' | 'needs' | 'scan' }

function Workspace({ copy, page, token }: Props & { token: string }) {
  const client = useMemo(() => foodClient(api, token), [token])
  const { resource, retry } = useLoad(useCallback((signal: AbortSignal) => donationApi.listSites(undefined, signal), []))
  if (resource.status === 'loading') return <Notice>{copy.food.loading}</Notice>
  if (resource.status !== 'ready') return <button onClick={retry}>{copy.food.failed} {copy.retry}</button>
  const Screen = page === 'needs' ? Needs : ScanPage
  return <Screen copy={copy} client={client} sites={resource.data} />
}

export function Rescue(props: Props) {
  const { copy, page } = props
  return <main className="donation rescue">
    <nav className="subnav">
      <Link to="/">{copy.home}</Link>
      {page !== 'title' && <Link to="/food-rescue">{copy.food.title}</Link>}
      {page !== 'needs' && <Link to="/needs">{copy.food.needs}</Link>}
      {page !== 'scan' && <Link to="/scan">{copy.food.scan}</Link>}
    </nav>
    {mockMode && <Badge>{copy.mock}</Badge>}
    <h1>{copy.food[page]}</h1>
    {page === 'title' ? <OfferPage copy={copy} /> : <StaffAccess key={page} copy={copy}>{token => <Workspace {...props} token={token} />}</StaffAccess>}
  </main>
}
