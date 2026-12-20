import { useEffect, useRef, useState } from 'react'
import { Button, Icon, Notice } from '../ui/Kit'
import type { Copy } from '../lib/i18n'
import { agentEndpoint, ask, maxQuestion } from './agent'

export function Assistant({ copy, token }: { copy: Copy; token: string }) {
  const t = copy.ui
  const enabled = !!token && !!agentEndpoint(import.meta.env.VITE_AGENT_ASK_URL)
  const [question, edit] = useState('')
  const [history, setHistory] = useState<{ question: string; answer: string }[]>([])
  const [status, setStatus] = useState<'idle' | 'busy' | 'failed'>('idle')
  const busy = status === 'busy'
  const active = useRef<AbortController | null>(null)
  const log = useRef<HTMLDivElement>(null)
  useEffect(() => () => active.current?.abort(), [])
  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight
  }, [history])

  return <details className="assistant">
    <summary><Icon name="activity" /> {t.assistant}</summary>
    <p id="assistant-privacy">{t.privacy}</p>
    {!enabled ? <p>{t.noAgent}</p> : <>
      <div role="log" aria-label={t.assistant} ref={log} tabIndex={0}>
        {!history.length && <p>{t.emptyChat}</p>}
        {history.map((pair, i) => <div key={i}>
          <p dir="auto"><strong>{t.you}</strong> · {pair.question}</p>
          <p dir="auto"><strong>{t.assistant}</strong> · {pair.answer}</p>
        </div>)}
      </div>
      <form aria-busy={busy} onSubmit={async e => {
        e.preventDefault()
        if (!question.trim() || active.current) return
        const request = new AbortController()
        active.current = request
        setStatus('busy')
        try {
          const answer = await ask(token, question, request.signal)
          if (request.signal.aborted) return
          setHistory(previous => [...previous.slice(-19), { question, answer }])
          edit('')
          setStatus('idle')
        } catch {
          if (!request.signal.aborted) setStatus('failed')
        } finally { active.current = null }
      }}>
        <label>{t.question}
          <input value={question} onChange={e => edit(e.target.value)} required maxLength={maxQuestion}
            aria-describedby="assistant-privacy" autoComplete="off" readOnly={busy} />
        </label>
        <div className="row">
          <Button type="submit" className="primary" icon="arrow" disabled={busy || !question.trim()}>{t.ask}</Button>
          {!!history.length && <Button disabled={busy} onClick={() => {
            setHistory([]); edit(''); setStatus('idle')
          }}>{t.clearChat}</Button>}
        </div>
      </form>
      {busy && <Notice>{t.asking}</Notice>}
      {status === 'failed' && <Notice error>{t.failedChat}</Notice>}
    </>}
  </details>
}
