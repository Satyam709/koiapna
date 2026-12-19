import { Badge, Icon, StepMeter } from '../../ui/Kit'
import { useEffect, useReducer, useRef } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import type { Copy, Language } from '../../lib/i18n'
import { mockMode } from '../../lib/api'
import { donationReducer, initialDonation, steps, type Receipt } from './donationReducer'
import { PhotoCapture } from './PhotoCapture'
import { AssessmentResult } from './AssessmentResult'
import { Handoff } from './Handoff'
import { NearbyNeeds } from './Location'
import './give-warmth.css'

export function GiveWarmth({ copy, language, onCreated }: {
  copy: Copy; language: Language; onCreated: (receipt: Receipt) => void
}) {
  const [state, dispatch] = useReducer(donationReducer, initialDonation)
  const navigate = useNavigate()
  const location = useLocation()
  const labels = copy.donation
  const index = steps.indexOf(state.step)
  const previous = steps[index - 1]
  const next = steps[index + 1]
  const screen = labels[state.step]
  const check = 'check' in state ? state.check : undefined
  const heading = useRef<HTMLHeadingElement>(null)
  const handoff = state.step === 'handoff' && state.status !== 'preview'
  const wasHandoff = useRef(false)
  const saving = state.status === 'creating'

  useEffect(() => {
    if (state.status === 'created') {
      onCreated({ item: state.item, site: state.site })
      navigate('/give-warmth/success/' + state.item.item_code, { replace: true })
    }
  }, [state, onCreated, navigate])

  // History contains only a step marker. Browser Back restores the in-memory draft.
  useEffect(() => {
    if (handoff && !location.state?.handoff) {
      if (!wasHandoff.current || saving) navigate('/give-warmth', { state: { handoff: true } })
      else dispatch({ type: 'backToDetails' })
    } else if (!handoff && location.state?.handoff && state.status !== 'created') {
      if (wasHandoff.current && state.status === 'checked') navigate(-1)
      else navigate('/give-warmth', { replace: true })
    }
    wasHandoff.current = handoff
  }, [handoff, location.state, navigate, saving, state.status])

  useEffect(() => {
    // Clear private fields even when the browser retains the document for Back.
    function clear() { dispatch({ type: 'reset' }) }
    window.addEventListener('pagehide', clear)
    return () => window.removeEventListener('pagehide', clear)
  }, [])

  const previousStep = useRef(state.step)
  useEffect(() => {
    if (previousStep.current !== state.step) heading.current?.focus()
    previousStep.current = state.step
  }, [state.step])

  useEffect(() => {
    if (!check || saving) return
    const remaining = Date.parse(check.expires_at) - Date.now()
    if (!(remaining > 0)) {
      dispatch({ type: 'expire', check })
      return
    }
    const timer = window.setTimeout(() => dispatch({ type: 'expire', check }), remaining)
    return () => window.clearTimeout(timer)
  }, [check, saving])

  return <main className="donation">
    {mockMode && <Badge>{copy.journey.demo}</Badge>}
    {index > 1 && state.status === 'preview' && <p>{labels.preview}</p>}
    <h1>{labels.title}</h1>
    <div className="donation-card">
      <StepMeter label={labels.step} current={index + 1} total={steps.length} />
      <h2 ref={heading} tabIndex={-1}>{screen.title}</h2>
      {state.status === 'checked' ? <>
        <p role="status">{labels.photo.complete}</p>
        <AssessmentResult copy={copy} state={state} language={language} dispatch={dispatch} />
      </> : handoff ? <Handoff copy={copy} state={state} dispatch={dispatch} /> : <p>{screen.text}</p>}
      {state.step === 'needs' && <NearbyNeeds copy={copy} />}
      {state.step === 'photo' && <PhotoCapture state={state} dispatch={dispatch} copy={copy} />}
      {state.status === 'preview' && state.step === 'handoff' && <ul><li>{labels.dropOff}</li><li>{labels.pickup}</li></ul>}
    </div>
    {state.status === 'checked' && <nav aria-label={labels.title}>
      <button onClick={() => dispatch({ type: 'retake' })}>{labels.photo.retake}</button>
      <button onClick={() => dispatch({ type: 'reset' })}>{labels.restart}</button>
    </nav>}
    {state.status === 'preview' && state.step !== 'photo' && <nav aria-label={labels.title}>
      {previous
        ? <button onClick={() => dispatch({ type: 'preview', step: previous })}>{labels.back}</button>
        : <Link to="/">{copy.home}</Link>}
      {next
        ? <button className="primary" onClick={() => dispatch({ type: 'preview', step: next })}>{labels.next}<Icon name="arrow" size={17} /></button>
        : <button onClick={() => dispatch({ type: 'reset' })}>{labels.restart}</button>}
    </nav>}
  </main>
}
