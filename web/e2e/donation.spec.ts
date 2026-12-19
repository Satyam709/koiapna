import { expect, test, type Page } from '@playwright/test'
import { resolve } from 'node:path'
import tracking from '../../contracts/fixtures/item_tracking.json' with { type: 'json' }
import drop from '../../contracts/fixtures/create_item_request_drop_off.json' with { type: 'json' }
import pickup from '../../contracts/fixtures/create_item_request_pickup.json' with { type: 'json' }
import internal from '../../contracts/fixtures/error_internal.json' with { type: 'json' }
import invalid from '../../contracts/fixtures/error_validation.json' with { type: 'json' }
import type { CreateItemRequest } from '../src/features/give-warmth/donationApi'

type Submission = { body: CreateItemRequest; key: string; cache: string }
type Override = { path: string; body?: unknown; status?: number; offline?: boolean; delay?: number }
declare function recordDonation(submission: Submission): Promise<void>

// Observe the real serialized request and allow individual calls to fail before MSW.
async function observe(page: Page, overrides: Override[] = []) {
  const requests: Submission[] = []
  await page.exposeFunction('recordDonation', (entry: Submission) => { requests.push(entry) })
  await page.addInitScript(list => {
    const send = window.fetch.bind(window)
    window.fetch = async (input, init) => {
      if (input instanceof Request) {
        const path = new URL(input.url).pathname
        if (path === '/items' && input.method === 'POST') {
          await recordDonation({
            body: await input.clone().json(), key: input.headers.get('Idempotency-Key') ?? '', cache: input.cache,
          })
        }
        const index = list.findIndex(entry => entry.path === path)
        if (index >= 0) {
          const [override] = list.splice(index, 1)
          if (override?.delay) await new Promise(resolve => setTimeout(resolve, override.delay))
          if (override?.offline) throw new TypeError('offline')
          if (override?.body) return Response.json(override.body, { status: override.status ?? 200 })
        }
      }
      return send(input, init)
    }
  }, overrides)
  return requests
}

async function assess(page: Page, scenario = 'accept') {
  await page.goto('/give-warmth')
  await page.evaluate(value => localStorage.setItem('mock:item-check', value), scenario)
  await page.getByRole('button', { name: 'Next' }).click()
  await page.getByLabel('Choose photo').setInputFiles(resolve('../contracts/fixtures/media/blanket.jpg'))
  await page.getByRole('button', { name: 'Check photo' }).click()
  await expect(page.getByText('Photo check complete.')).toBeVisible()
}

async function handoff(page: Page) {
  await assess(page)
  await page.getByRole('button', { name: 'Continue to hand-off' }).click()
  await expect(page.getByText('Details reviewed.', { exact: false })).toBeVisible()
}

const create = (page: Page) => page.getByRole('button', { name: 'Create donation' })
const point = (page: Page) => page.getByRole('radio', { name: /Lajpat Nagar/ })
const retry = (page: Page) => page.getByRole('button', { name: 'Try again' })
const widthCheck = async (page: Page) => {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
}

async function fillPickup(page: Page) {
  await page.getByLabel('Pickup address').fill(pickup.pickup.address)
  await page.getByLabel('Latitude').fill(String(pickup.pickup.lat))
  await page.getByLabel('Longitude').fill(String(pickup.pickup.lng))
  await page.getByLabel('Requested start').fill('2026-12-17T19:00')
  await page.getByLabel('Requested end').fill('2026-12-17T21:00')
}

test('give_warmth_accept_flow: collection point to confirmation and tracking', async ({ page }) => {
  const requests = await observe(page, [{ path: '/items', delay: 500 }])
  await handoff(page)
  await expect(page.getByText('18:00-23:00 daily')).toBeVisible()
  await create(page).click()
  await expect(page.getByRole('alert')).toContainText('Choose a collection point')
  await point(page).check()
  await widthCheck(page)
  await page.locator('form.handoff').evaluate((form: HTMLFormElement) => {
    form.requestSubmit()
    form.requestSubmit()
  })
  await expect(page.getByRole('button', { name: 'Submitting donation…' })).toBeDisabled()
  await expect(page).toHaveURL(/give-warmth\/success\/GM-7K3P$/)
  expect(requests).toHaveLength(1)
  expect(requests[0]?.body).toEqual({ ...drop, notify: null })
  expect(requests[0]?.key).toMatch(/^[a-f0-9-]{36}$/)
  await expect(page.getByText('GM-7K3P')).toBeVisible()
  await expect(page.getByText('Checked', { exact: true })).toBeVisible()
  await expect(page.getByText(/Lajpat Nagar RWA/)).toBeVisible()
  await widthCheck(page)
  await page.getByRole('link', { name: 'Track donation' }).click()
  await expect(page.getByText(/sample tracking record/)).toBeVisible()
  await expect(page.locator('ol li')).toHaveCount(tracking.timeline.length)
  await page.reload()
  await expect(page.locator('ol li')).toHaveCount(tracking.timeline.length)
  expect(requests).toHaveLength(1)
})

test('sites loading, server error and empty list allow recovery', async ({ page }) => {
  await observe(page, [
    { path: '/sites', body: internal, status: 500, delay: 500 },
    { path: '/sites', body: [] },
  ])
  await handoff(page)
  await expect(page.getByText('Loading collection points…')).toBeVisible()
  await expect(page.getByRole('alert')).toContainText('Could not load')
  await expect(create(page)).toBeDisabled()
  await retry(page).click()
  await expect(page.getByRole('alert')).toContainText('No collection points')
  await retry(page).click()
  await expect(point(page)).toBeVisible()
})

test('pickup validates coordinates and times, preserves edits and clears private data', async ({ page }) => {
  const requests = await observe(page, [{ path: '/items', offline: true }])
  await handoff(page)
  await page.getByRole('radio', { name: 'Request pickup' }).check()
  await create(page).click()
  await expect(page.getByRole('alert')).toHaveCount(5)
  await fillPickup(page)
  await page.getByLabel('Latitude').fill('91')
  await page.getByLabel('Requested end').fill('2026-12-17T17:00')
  await create(page).click()
  await expect(page.getByRole('alert')).toHaveCount(2)
  expect(requests).toHaveLength(0)
  await fillPickup(page)
  await page.getByRole('button', { name: 'हिन्दी' }).click()
  await expect(page.getByLabel('पिकअप का पता')).toHaveValue(pickup.pickup.address)
  await widthCheck(page)
  await page.getByRole('button', { name: 'English' }).click()
  await page.goBack()
  await page.getByLabel('Quantity').fill('2')
  await page.getByRole('button', { name: 'Continue to hand-off' }).click()
  await expect(page.getByLabel('Pickup address')).toHaveValue(pickup.pickup.address)
  await create(page).click()
  await expect(page.getByRole('alert')).toContainText('couldn’t confirm')
  await expect(page.getByLabel('Pickup address')).toHaveValue(pickup.pickup.address)
  await retry(page).click()
  await expect(page.getByText('Pickup requested', { exact: true })).toBeVisible()
  expect(requests).toHaveLength(2)
  expect(requests[0]).toEqual(requests[1])
  expect(requests[0]?.cache).toBe('no-store')
  expect(requests[0]?.body).toEqual({
    ...pickup, pickup: { ...pickup.pickup, slot_start: '2026-12-17T13:30:00.000Z', slot_end: '2026-12-17T15:30:00.000Z' },
  })
  await expect(page.locator('body')).not.toContainText(pickup.pickup.address)
  const stored = await page.evaluate(() => JSON.stringify([history.state, localStorage, sessionStorage, location.href]))
  expect(stored).not.toContain(pickup.pickup.address)
  await page.goBack()
  await expect(page.getByText('Most needed now')).toBeVisible()
  await expect(page.locator('input#address')).toHaveCount(0)
})

test('API errors retain selection and changed payloads invalidate keys', async ({ page }) => {
  const requests = await observe(page, [
    { path: '/items', body: internal, status: 500 },
    { path: '/items', body: invalid, status: 422 },
  ])
  await handoff(page)
  await point(page).check()
  await create(page).click()
  await expect(page.getByRole('alert')).toContainText('couldn’t confirm')
  await expect(point(page)).toBeChecked()
  await page.getByRole('radio', { name: /North Campus/ }).check()
  await create(page).click()
  await expect(page.getByRole('alert')).toContainText('Check your item')
  await page.getByRole('button', { name: 'Edit details' }).click()
  await page.getByLabel('Quantity').fill('4')
  await page.getByRole('button', { name: 'Continue to hand-off' }).click()
  await expect(page.getByRole('radio', { name: /North Campus/ })).toBeChecked()
  await create(page).click()
  await expect(page.getByText('GM-7K3P')).toBeVisible()
  expect(new Set(requests.map(entry => entry.key)).size).toBe(3)
  expect(requests[2]?.body.quantity).toBe(4)
  await expect(page.getByText(/Blanket · Adult × 4/)).toBeVisible()
})

test('expired check at creation restores photo and prevents an automatic retry', async ({ page }) => {
  const requests = await observe(page, [{ path: '/items', status: 422,
    body: { error: { ...internal.error, code: 'CHECK_EXPIRED' } } }])
  await handoff(page)
  await point(page).check()
  await create(page).click()
  await expect(page.getByRole('alert')).toContainText('expired')
  await expect(page.getByAltText('Photo ready for upload')).toBeVisible()
  expect(requests).toHaveLength(1)
})

test('rejection offers no hand-off or creation path', async ({ page }) => {
  const requests = await observe(page)
  await assess(page, 'reject')
  await expect(page.getByRole('button', { name: 'Continue to hand-off' })).toHaveCount(0)
  await expect(create(page)).toHaveCount(0)
  expect(requests).toHaveLength(0)
})

test('tracking handles failure, empty history and out-of-order events in both languages', async ({ page }) => {
  const path = '/items/GM-7K3P'
  await observe(page, [
    { path, status: 500, body: internal },
    { path, body: { ...tracking, timeline: [] } },
    { path, body: { ...tracking, timeline: [...tracking.timeline].reverse() } },
  ])
  await page.goto('/track/GM-7K3P')
  await expect(page.getByRole('alert')).toContainText('Could not load')
  await retry(page).click()
  await expect(page.getByText(/No tracking events/)).toBeVisible()
  await page.getByRole('button', { name: 'Refresh tracking' }).click()
  await expect(page.locator('ol time')).toHaveCount(tracking.timeline.length)
  expect(await page.locator('ol time').evaluateAll(times => times.map(time => time.getAttribute('datetime'))))
    .toEqual(tracking.timeline.map(event => event.ts))
  await expect(page.locator('ol li').last()).toContainText('Kasturba Nagar shelter')
  await expect(page.locator('ol li').last()).toContainText('11:42')
  await page.getByRole('button', { name: 'हिन्दी' }).click()
  await expect(page.getByText('दान का इतिहास')).toBeVisible()
  await widthCheck(page)
  await page.setViewportSize({ width: 1280, height: 800 })
  await widthCheck(page)
})

test('nearby needs and pickup location are opt-in and support desktop use', async ({ page, context }) => {
  await page.setViewportSize({ width: 1280, height: 800 })
  await context.grantPermissions(['geolocation'])
  await context.setGeolocation({ latitude: 28.569, longitude: 77.244 })
  await page.goto('/give-warmth')
  await page.getByRole('button', { name: 'Show needs near me' }).click()
  await expect(page.getByText('Blanket · Adult × 40')).toBeVisible()
  await handoff(page)
  await page.getByRole('radio', { name: 'Request pickup' }).check()
  await page.getByRole('button', { name: 'Use my current location' }).click()
  await expect(page.getByLabel('Latitude')).toHaveValue('28.569')
  await expect(page.getByLabel('Longitude')).toHaveValue('77.244')
  await widthCheck(page)
  await page.getByLabel('Pickup address').fill(pickup.pickup.address)
  await page.getByRole('radio', { name: 'Drop off' }).check()
  await page.getByRole('radio', { name: 'Request pickup' }).check()
  await expect(page.getByLabel('Pickup address')).toHaveValue('')
  await fillPickup(page)
  await page.reload()
  await expect(page.getByText('Most needed now')).toBeVisible()
  expect(await page.evaluate(() => JSON.stringify([history.state, sessionStorage, localStorage])))
    .not.toContain(pickup.pickup.address)
})

test('pickup changes after failure use a new action without losing the request window', async ({ page }) => {
  const requests = await observe(page, [{ path: '/items', offline: true }])
  await handoff(page)
  await page.getByRole('radio', { name: 'Request pickup' }).check()
  await fillPickup(page)
  await create(page).click()
  await expect(page.getByRole('alert')).toContainText('couldn’t confirm')
  await page.getByLabel('Pickup address').fill('Fictional building 2')
  await expect(page.getByLabel('Requested start')).toHaveValue('2026-12-17T19:00')
  await create(page).click()
  await expect(page.getByText('Pickup requested', { exact: true })).toBeVisible()
  expect(requests).toHaveLength(2)
  expect(requests[0]?.key).not.toBe(requests[1]?.key)
  await expect(page.getByText('No pickup appointment has been confirmed.')).toBeVisible()
})
