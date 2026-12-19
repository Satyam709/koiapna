import { expect, test, type Page } from '@playwright/test'
import { resolve } from 'node:path'
import accept from '../../contracts/fixtures/item_check_accept.json' with { type: 'json' }
import wash from '../../contracts/fixtures/item_check_wash_first.json' with { type: 'json' }
import reject from '../../contracts/fixtures/item_check_reject.json' with { type: 'json' }
import review from '../../contracts/fixtures/item_check_needs_review.json' with { type: 'json' }
import validation from '../../contracts/fixtures/error_validation.json' with { type: 'json' }
import unsupported from '../../contracts/fixtures/error_unsupported_media_type.json' with { type: 'json' }
import limited from '../../contracts/fixtures/error_rate_limited.json' with { type: 'json' }
import internal from '../../contracts/fixtures/error_internal.json' with { type: 'json' }

const blanket = resolve('../contracts/fixtures/media/blanket.jpg')
const day = 86_400_000

async function start(page: Page, decision = 'accept') {
  await page.goto('/give-warmth')
  await page.evaluate(value => localStorage.setItem('mock:item-check', value), decision)
  await page.getByRole('button', { name: 'Next' }).click()
  await page.getByLabel('Choose photo').setInputFiles(blanket)
  await page.getByRole('button', { name: 'Check photo' }).click()
}

async function checkWidth(page: Page) {
  expect(page.viewportSize()?.width).toBe(360)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
}

for (const [example, title] of [
  [accept, 'Accepted'], [wash, 'Wash first'], [reject, 'Not accepted'], [review, 'Volunteer review needed'],
] as const) {
  test('shows both supplied messages and reasons for ' + example.decision.decision, async ({ page }) => {
    await start(page, example.decision.decision)
    await expect(page.getByRole('heading', { name: title })).toBeVisible()
    await expect(page.getByText(example.decision.message_en)).toBeVisible()
    for (const reason of example.decision.reasons) await expect(page.getByText(reason, { exact: true })).toBeVisible()
    if (example.facts) {
      await expect(page.locator('dl')).toContainText(example.facts.confidence * 100 + '%')
      if (example !== reject) {
        await expect(page.getByLabel('Item type')).toHaveValue(example.facts.item_type)
        await expect(page.getByLabel('Size')).toHaveValue(example.facts.size)
        await expect(page.getByLabel('Quantity')).toHaveValue(String(example.facts.quantity))
      }
    } else await expect(page.locator('dl')).toHaveCount(0)
    await checkWidth(page)
    await page.getByRole('button', { name: 'हिन्दी' }).click()
    await expect(page.getByText(example.decision.message_hi)).toBeVisible()
    await checkWidth(page)
    if (example === wash) {
      await page.getByRole('button', { name: 'सामान देने के लिए आगे बढ़ें' }).click()
      await expect(page.getByText('अभी दान दर्ज नहीं हुआ है।')).toBeVisible()
    }
  })
}

test('corrections persist across languages and hand-off preview without creating an item', async ({ page }) => {
  const creations: string[] = []
  page.on('request', req => {
    if (new URL(req.url()).pathname === '/items' && req.method() === 'POST') creations.push(req.url())
  })
  await start(page)
  await page.getByLabel('Item type').selectOption('jacket')
  await page.getByLabel('Size').selectOption('child')
  await page.getByLabel('Quantity').fill('3')
  await expect(page.locator('dl')).toContainText('Blanket')
  await page.getByRole('button', { name: 'हिन्दी' }).click()
  await expect(page.getByLabel('सामान का प्रकार')).toHaveValue('jacket')
  await expect(page.getByLabel('साइज़')).toHaveValue('child')
  await expect(page.getByLabel('संख्या')).toHaveValue('3')
  await page.getByRole('button', { name: 'English' }).click()
  await page.getByRole('button', { name: 'Continue to hand-off' }).click()
  await page.getByRole('button', { name: 'Edit details' }).click()
  await expect(page.getByLabel('Quantity')).toHaveValue('3')
  expect(creations).toHaveLength(0)
})

test('manual review requires valid details and never inherits a previous correction', async ({ page }) => {
  await start(page)
  await page.getByLabel('Quantity').fill('8')
  await page.getByRole('button', { name: 'Check another photo' }).click()
  await page.evaluate(() => localStorage.setItem('mock:item-check', 'needs_review'))
  await page.getByLabel('Choose photo').setInputFiles(blanket)
  await page.getByRole('button', { name: 'Check photo' }).click()
  for (const name of ['Item type', 'Size', 'Quantity']) await expect(page.getByLabel(name)).toHaveValue('')
  const next = page.getByRole('button', { name: 'Continue to hand-off' })
  await next.click()
  await expect(page.getByRole('alert')).toHaveCount(3)
  await page.getByLabel('Item type').selectOption('cap_socks')
  await page.getByLabel('Size').selectOption('adult')
  for (const value of ['0', '-1', '2.5']) {
    await page.getByLabel('Quantity').fill(value)
    await next.click()
    await expect(page.getByRole('alert')).toContainText('whole number')
  }
  await page.getByLabel('Quantity').fill('2')
  await next.click()
  await expect(page.getByText('Details reviewed.', { exact: false })).toBeVisible()
})

test('rejection blocks continuation and permits a fresh photo assessment', async ({ page }) => {
  await start(page, 'reject')
  await expect(page.getByText(reject.decision.message_en)).toBeVisible()
  await expect(page.getByRole('button', { name: 'Continue to hand-off' })).toHaveCount(0)
  await expect(page.locator('form')).toHaveCount(0)
  await page.getByRole('button', { name: 'Check another photo' }).click()
  await page.evaluate(() => localStorage.setItem('mock:item-check', 'accept'))
  await page.getByLabel('Choose photo').setInputFiles(blanket)
  await page.getByRole('button', { name: 'Check photo' }).click()
  await expect(page.getByText(accept.decision.message_en)).toBeVisible()
  await expect(page.getByText(reject.decision.message_en)).toHaveCount(0)
})

test('expiry retains the compressed photo for a new check with a fresh key', async ({ page }) => {
  await page.clock.install()
  const keys: string[] = []
  page.on('request', req => {
    if (req.url().endsWith('/items/check')) keys.push(req.headers()['idempotency-key'] ?? '')
  })
  await start(page)
  await expect(page.getByText(accept.decision.message_en)).toBeVisible()
  await page.clock.fastForward(day + 1000)
  await expect(page.getByRole('alert')).toContainText('expired')
  await expect(page.getByAltText('Photo ready for upload')).toBeVisible()
  await page.getByRole('button', { name: 'Check photo again' }).click()
  await expect(page.getByText(accept.decision.message_en)).toBeVisible()
  expect(keys).toHaveLength(2)
  expect(keys.every(Boolean)).toBe(true)
  expect(keys[0]).not.toBe(keys[1])
})

// Exercise exceptional contract values and error fixtures at the fetch boundary.
// The next request goes through the existing MSW handlers.
async function respondOnce(page: Page, status: number, body: unknown) {
  await page.addInitScript(({ status, body }) => {
    const send = window.fetch.bind(window)
    let pending = true
    window.fetch = (input, init) => {
      if (pending && input instanceof Request && new URL(input.url).pathname === '/items/check') {
        pending = false
        return Promise.resolve(Response.json(body, { status }))
      }
      return send(input, init)
    }
  }, { status, body })
}

for (const item_type of ['unclear', 'not_warm_item']) {
  test('leaves invalid detected values blank for ' + item_type, async ({ page }) => {
    await respondOnce(page, 200, {
      ...accept, expires_at: new Date(Date.now() + day).toISOString(),
      facts: { ...accept.facts, item_type, size: null, quantity: 0 },
      decision: { ...accept.decision, message_hi: '' },
    })
    await start(page)
    for (const field of ['Item type', 'Size', 'Quantity']) await expect(page.getByLabel(field)).toHaveValue('')
    await page.getByRole('button', { name: 'हिन्दी' }).click()
    await expect(page.getByText('हिन्दी में संदेश उपलब्ध नहीं है।')).toBeVisible()
    await expect(page.getByText(accept.decision.message_en)).toBeVisible()
  })
}

for (const [status, body, message, retry] of [
  [422, validation, 'Check the item type', false],
  [415, unsupported, 'Choose a JPEG', false],
  [429, limited, 'Too many requests', true],
  [500, internal, 'service could not check', true],
] as const) {
  test('keeps the photo and offers recovery on ' + body.error.code, async ({ page }) => {
    await respondOnce(page, status, body)
    await start(page)
    await expect(page.getByRole('alert')).toContainText(message)
    await expect(page.getByAltText('Photo ready for upload')).toBeVisible()
    if (retry) await page.getByRole('button', { name: 'Try again' }).click()
    else {
      await page.getByLabel('Replace photo').setInputFiles(blanket)
      await page.getByRole('button', { name: 'Check photo' }).click()
    }
    await expect(page.getByText(accept.decision.message_en)).toBeVisible()
  })
}
