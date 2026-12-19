import { useState } from 'react'
import { mockMode } from './api'
import type { Copy } from './i18n'

export function StaffAccess({ copy, children }: { copy: Copy; children: (token: string) => React.ReactNode }) {
  const [token, setToken] = useState('')
  const t = copy.food
  if (!mockMode && !token) return <form className="donation-card" autoComplete="off" onSubmit={e => {
    e.preventDefault()
    setToken(e.currentTarget.querySelector('input')!.value.trim())
  }}>
    <p>{t.staff}</p>
    <label>{t.token}<input type="password" required autoComplete="off" /></label>
    <button>{t.enter}</button>
  </form>
  return <>
    {!mockMode && <button onClick={() => setToken('')}>{t.exit}</button>}
    {children(token)}
  </>
}
