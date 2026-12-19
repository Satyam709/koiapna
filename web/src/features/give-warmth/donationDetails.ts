import type { components } from '../../../../contracts/ts/api'
import type { CreateItemRequest } from './donationApi'

type Details = Pick<CreateItemRequest, 'item_type' | 'size' | 'quantity'>
export const itemTypes = ['blanket', 'jacket', 'sweater', 'cap_socks'] satisfies Details['item_type'][]
export const sizes = ['adult', 'child'] satisfies Details['size'][]

export type DonationDraft = {
  item_type: Details['item_type'] | ''
  size: Details['size'] | ''
  quantity: string
}

export function detectedDetails(facts: components['schemas']['ItemFacts'] | null): DonationDraft {
  return {
    item_type: itemTypes.find(value => value === facts?.item_type) ?? '',
    size: sizes.find(value => value === facts?.size) ?? '',
    quantity: facts && Number.isSafeInteger(facts.quantity) && facts.quantity > 0 ? String(facts.quantity) : '',
  }
}

export function validQuantity(value: string) {
  return /^[0-9]+$/.test(value) && Number.isSafeInteger(Number(value)) && Number(value) > 0
}

export function validatedDetails(draft: DonationDraft): Details | null {
  const { item_type, size, quantity } = draft
  if (!item_type || !itemTypes.includes(item_type) || !size || !sizes.includes(size) || !validQuantity(quantity)) {
    return null
  }
  return { item_type, size, quantity: Number(quantity) }
}
