import { useState, type Dispatch } from 'react'
import type { Copy, Language } from '../../lib/i18n'
import type { DonationAction, DonationState } from './donationReducer'
import { itemTypes, sizes, validQuantity } from './donationDetails'

type Props = {
  state: Extract<DonationState, { status: 'checked' }>
  dispatch: Dispatch<DonationAction>
  copy: Copy
  language: Language
}

export function AssessmentResult({ state, dispatch, copy, language }: Props) {
  const labels = copy.donation.assessment
  const types = copy.donation.photo.types
  const { facts, decision } = state.check
  const { details } = state
  const message = language === 'hi' ? decision.message_hi : decision.message_en
  const other = language === 'hi' ? 'en' : 'hi'
  const [attempted, setAttempted] = useState(false)
  const quantityInvalid = attempted && !validQuantity(details.quantity)

  return <div className="assessment">
    <div className={'decision ' + decision.decision}>
      <h3>{labels.decisions[decision.decision]}</h3>
      {message?.trim() ? <p>{message}</p> : <>
        <p>{labels.missing}</p>
        <p lang={other}>{other === 'en' ? decision.message_en : decision.message_hi}</p>
      </>}
      <strong>{labels.reasons}</strong>
      {decision.reasons.length
        ? <ul>{decision.reasons.map((reason, index) => <li key={index}>{reason}</li>)}</ul>
        : <p>{labels.noReasons}</p>}
    </div>
    {facts && <>
      <h3>{labels.facts}</h3>
      <dl className="detected-facts">
        <div><dt>{labels.type}</dt><dd>{facts.item_type === 'unclear' ? labels.unknown :
          facts.item_type === 'not_warm_item' ? labels.not_warm_item : types[facts.item_type]}</dd></div>
        <div><dt>{labels.size}</dt><dd>{facts.size ? labels.sizes[facts.size] : labels.unknown}</dd></div>
        <div><dt>{labels.quantity}</dt><dd>{facts.quantity}</dd></div>
        <div><dt>{labels.condition}</dt><dd>{facts.condition ? labels.conditions[facts.condition] : labels.unknown}</dd></div>
        <div><dt>{labels.stains}</dt><dd>{facts.stains ? labels.yes : labels.no}</dd></div>
        <div><dt>{labels.confidence}</dt><dd>{facts.confidence.toLocaleString(language, { style: 'percent', maximumFractionDigits: 2 })}</dd></div>
      </dl>
    </>}

    {decision.decision !== 'reject' && <form noValidate onSubmit={event => {
      event.preventDefault()
      setAttempted(true)
      event.currentTarget.querySelector<HTMLElement>(':invalid')?.focus()
      dispatch({ type: 'confirmDetails', now: Date.now() })
    }}>
      <h3>{labels.details}</h3>
      {!facts && <p>{labels.manual}</p>}
      <label htmlFor="donation-type">{labels.type}</label>
      <select id="donation-type" required value={details.item_type}
        aria-invalid={attempted && !details.item_type}
        aria-describedby={attempted && !details.item_type ? 'type-error' : undefined}
        onChange={event => dispatch({ type: 'editDetails', changes: {
          item_type: itemTypes.find(type => type === event.target.value) ?? '',
        } })}>
        <option value="">{labels.choose}</option>
        {itemTypes.map(type => <option key={type} value={type}>{types[type]}</option>)}
      </select>
      {attempted && !details.item_type && <span role="alert" id="type-error">{labels.typeError}</span>}

      <label htmlFor="donation-size">{labels.size}</label>
      <select id="donation-size" required value={details.size}
        aria-invalid={attempted && !details.size}
        aria-describedby={attempted && !details.size ? 'size-error' : undefined}
        onChange={event => dispatch({ type: 'editDetails', changes: {
          size: sizes.find(size => size === event.target.value) ?? '',
        } })}>
        <option value="">{labels.choose}</option>
        {sizes.map(size => <option key={size} value={size}>{labels.sizes[size]}</option>)}
      </select>
      {attempted && !details.size && <span role="alert" id="size-error">{labels.sizeError}</span>}

      <label htmlFor="donation-quantity">{labels.quantity}</label>
      <input id="donation-quantity" required inputMode="numeric" pattern="0*[1-9][0-9]*"
        value={details.quantity} aria-invalid={quantityInvalid}
        aria-describedby={quantityInvalid ? 'quantity-error' : undefined}
        onChange={event => dispatch({ type: 'editDetails', changes: { quantity: event.target.value } })} />
      {quantityInvalid && <span role="alert" id="quantity-error">{labels.quantityError}</span>}
      <button className="continue-donation" type="submit">{labels.continue}</button>
    </form>}
  </div>
}
