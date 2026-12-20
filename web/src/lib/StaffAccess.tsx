import { useState } from 'react'
import { Button, Notice } from '../ui/Kit'
import { mockMode } from './api'
import { canSignIn, signIn } from './cognito'
import type { Copy } from './i18n'

function Login({ copy, enter }: { copy: Copy; enter: (token: string) => void }) {
  const t = copy.ui
  const [visible, show] = useState(false)
  const [busy, wait] = useState(false)
  const [error, fail] = useState<'badEmail' | 'noPassword' | 'failedLogin' | 'challenge'>()
  return <section className="donation-card staff-login" aria-labelledby="staff-title">
    <small>{t.tools}</small>
    <h2 id="staff-title">{t.login}</h2>
    {!canSignIn && <p>{t.noLogin}</p>}
    <form noValidate aria-busy={busy} onSubmit={async event => {
      event.preventDefault()
      if (busy || !canSignIn) return
      const email = event.currentTarget.querySelector<HTMLInputElement>('#staff-email')!
      const password = event.currentTarget.querySelector<HTMLInputElement>('#staff-password')!
      if (!email.validity.valid) { fail('badEmail'); email.focus(); return }
      if (!password.value) { fail('noPassword'); password.focus(); return }
      wait(true)
      fail(undefined)
      try {
        const token = await signIn(email.value, password.value)
        if (token) enter(token)
        else fail('challenge')
      } catch { fail('failedLogin') }
      finally { password.value = ''; show(false); wait(false) }
    }}>
      <fieldset disabled={!canSignIn || busy}>
        <label htmlFor="staff-email">{t.email}</label>
        <input id="staff-email" type="email" autoComplete="username" required autoCapitalize="none" spellCheck={false}
          aria-invalid={error === 'badEmail'} aria-describedby={error === 'badEmail' ? 'login-error' : undefined} />
        <label htmlFor="staff-password">{t.password}</label>
        <div className="password-row">
          <input id="staff-password" type={visible ? 'text' : 'password'} required autoComplete="current-password"
            autoCapitalize="none" spellCheck={false} aria-invalid={error === 'noPassword'}
            aria-describedby={error === 'noPassword' ? 'login-error' : undefined} />
          <Button aria-controls="staff-password" onClick={() => show(!visible)}>{visible ? t.hide : t.show}</Button>
        </div>
        {error && <p id="login-error" role="alert">{t[error]}</p>}
        <button className="primary" type="submit">{t.signIn}</button>
      </fieldset>
    </form>
    {busy && <Notice>{t.signingIn}</Notice>}
    <details open={!canSignIn}>
      <summary>{t.useToken}</summary>
      <form autoComplete="off" onSubmit={e => {
        e.preventDefault()
        enter(e.currentTarget.querySelector('input')!.value.trim())
      }}>
        <p id="staff-info">{copy.food.staff}</p>
        <label>{copy.food.token}<input aria-describedby="staff-info" type="password" required autoComplete="off" /></label>
        <button disabled={busy}>{copy.food.enter}</button>
      </form>
    </details>
  </section>
}

export function StaffAccess({ copy, children }: { copy: Copy; children: (token: string) => React.ReactNode }) {
  const [token, setToken] = useState('')
  if (!mockMode && !token) return <Login copy={copy} enter={setToken} />
  return <>
    {!mockMode && <button onClick={() => setToken('')}>{copy.food.exit}</button>}
    {children(token)}
  </>
}
