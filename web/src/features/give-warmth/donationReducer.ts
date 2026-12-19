import type { components } from '../../../../contracts/ts/api'
import { detectedDetails, validatedDetails, type DonationDraft } from './donationDetails'
import type { HandoffDraft, Site } from './handoffRequest'

type Schema = components['schemas']
export const steps = ['needs', 'photo', 'assessment', 'handoff', 'code', 'tracking'] as const
type Step = typeof steps[number]
type Photo = { file: File; declared?: Schema['ItemType'] }
type Assessment = {
  check: Schema['ItemCheckResponse']
  details: DonationDraft
  photo?: Photo
  draft?: HandoffDraft
  submissionKey?: string
}
export type Receipt = { item: Schema['Item']; site?: Site }

// Browsing placeholders must never imply that a check or donation succeeded.
export type DonationState =
  | { status: 'preview'; step: Step }
  | { status: 'checking'; step: 'photo'; requestId?: symbol }
  | { status: 'checkFailed'; step: 'photo'; error?: Schema['ErrorCode']; photo?: Photo }
  | (Assessment & { status: 'checked'; step: 'assessment' })
  | (Assessment & { status: 'reviewed'; step: 'handoff' })
  | (Assessment & {
      status: 'ready' | 'creating' | 'createFailed'
      step: 'handoff'
      handoff: Schema['Handoff']
      attempt?: symbol
      error?: Schema['ErrorCode']
    })
  | (Receipt & { status: 'created'; step: 'code' })

export type DonationAction =
  | { type: 'preview'; step: Step }
  | { type: 'startCheck'; requestId?: symbol }
  | { type: 'checkSucceeded'; requestId?: symbol; check: Schema['ItemCheckResponse']; photo?: Photo }
  | { type: 'checkFailed'; requestId?: symbol; error?: Schema['ErrorCode'] }
  | { type: 'editDetails'; changes: Partial<DonationDraft> }
  | { type: 'confirmDetails'; now: number }
  | { type: 'backToDetails' }
  | { type: 'expire'; check: Schema['ItemCheckResponse'] }
  | { type: 'chooseHandoff'; handoff: Schema['Handoff']; draft?: HandoffDraft }
  | { type: 'startCreation'; key?: string; attempt?: symbol }
  | ({ type: 'creationSucceeded'; attempt?: symbol } & Receipt)
  | { type: 'creationFailed'; attempt?: symbol; error?: Schema['ErrorCode'] }
  | { type: 'retake' }
  | { type: 'reset' }

export const initialDonation: DonationState = { step: 'needs', status: 'preview' }

function expired(state: Assessment): DonationState {
  return { step: 'photo', status: 'checkFailed', error: 'CHECK_EXPIRED', photo: state.photo }
}

export function donationReducer(state: DonationState, action: DonationAction): DonationState {
  switch (action.type) {
    case 'preview':
      return state.status === 'preview' ? { ...state, step: action.step } : state
    case 'startCheck':
      return state.step === 'photo' && state.status !== 'checking'
        ? { step: 'photo', status: 'checking', requestId: action.requestId } : state
    case 'checkSucceeded':
      if (state.status !== 'checking' || action.requestId !== state.requestId) return state
      return {
        step: 'assessment', status: 'checked', check: action.check,
        details: detectedDetails(action.check.facts), photo: action.photo,
      }
    case 'checkFailed':
      return state.status === 'checking' && action.requestId === state.requestId
        ? { step: 'photo', status: 'checkFailed', error: action.error } : state
    case 'editDetails':
      if (state.status !== 'checked' || state.check.decision.decision === 'reject') return state
      return { ...state, details: { ...state.details, ...action.changes }, submissionKey: undefined }
    case 'confirmDetails':
      if (state.status !== 'checked' || state.check.decision.decision === 'reject') return state
      if (!(Date.parse(state.check.expires_at) > action.now)) return expired(state)
      if (!validatedDetails(state.details)) return state
      if (state.draft) return { ...state, step: 'handoff', status: 'ready', handoff: state.draft.method }
      return { ...state, step: 'handoff', status: 'reviewed' }
    case 'backToDetails':
      if (state.status !== 'reviewed' && state.status !== 'ready' && state.status !== 'createFailed') return state
      return {
        step: 'assessment', status: 'checked', check: state.check, details: state.details,
        photo: state.photo, draft: state.draft, submissionKey: state.submissionKey,
      }
    case 'expire':
      return 'check' in state && state.status !== 'creating' && state.check === action.check ? expired(state) : state
    case 'chooseHandoff':
      if (state.status !== 'reviewed' && state.status !== 'ready' && state.status !== 'createFailed') return state
      if (action.draft && action.draft.method !== action.handoff) return state
      return {
        ...state, step: 'handoff', status: 'ready', handoff: action.handoff, draft: action.draft,
        submissionKey: undefined, error: undefined,
      }
    case 'startCreation':
      return (state.status === 'ready' || state.status === 'createFailed') && validatedDetails(state.details)
        ? { ...state, status: 'creating', attempt: action.attempt, submissionKey: action.key, error: undefined } : state
    case 'creationSucceeded':
      return state.status === 'creating' && state.attempt === action.attempt && action.item.check_id === state.check.check_id
        ? { step: 'code', status: 'created', item: action.item, site: action.site } : state
    case 'creationFailed':
      if (state.status !== 'creating' || action.attempt !== state.attempt) return state
      if (action.error === 'CHECK_EXPIRED') return expired(state)
      if (action.error === 'ITEM_REJECTED' || action.error === 'NOT_FOUND') {
        return { step: 'photo', status: 'checkFailed', error: action.error, photo: state.photo }
      }
      return { ...state, status: 'createFailed', error: action.error, attempt: undefined }
    case 'retake':
      return ('check' in state && state.status !== 'creating') || state.status === 'checkFailed'
        ? { step: 'photo', status: 'preview' } : state
    case 'reset':
      return initialDonation
  }
}
