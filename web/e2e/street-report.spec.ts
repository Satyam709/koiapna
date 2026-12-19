import { expect, test, type Page } from '@playwright/test'
import { resolve } from 'node:path'
import high from '../../contracts/fixtures/report_response_high.json' with { type: 'json' }
import child from '../../contracts/fixtures/report_response_child.json' with { type: 'json' }
import internal from '../../contracts/fixtures/error_internal.json' with { type: 'json' }

const photo = resolve('../contracts/fixtures/media/blanket.jpg')
const width = async (page: Page) =>
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)

async function fill(page: Page) {
  await page.getByLabel('Latitude').fill('28.59')
  await page.getByLabel('Longitude').fill('77.1')
}

test('report_shows_dusib_buttons with only blurred media and no real contact', async ({ page, context }) => {
  await context.grantPermissions(['geolocation'])
  await context.setGeolocation({ latitude: 28.56, longitude: 77.22 })
  await page.goto('/')
  await page.getByRole('link', { name: 'Street report' }).click()
  await page.getByText('Use my current location').click()
  await expect(page.getByLabel('Longitude')).toHaveValue('77.22')
  await expect(page.getByLabel('Take photo')).toHaveAttribute('capture', 'environment')
  await page.getByLabel('Choose photo').setInputFiles(photo)
  await expect(page.getByText('Photo ready for upload')).toBeVisible()
  await page.getByLabel('Observations').fill('private test landmark')
  await width(page)
  const media = page.waitForRequest(request => new URL(request.url()).pathname === '/media')
  await page.getByText('Send report').click()
  expect(new URL((await media).url()).searchParams.get('key')).toBe(high.case.blurred_image_key)
  await expect(page.getByText('Blurred photo unavailable.')).toBeVisible()
  await expect(page.locator('main img, main input, main textarea')).toHaveCount(0)
  await expect(page.getByText('private test landmark')).toHaveCount(0)
  expect(await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))).not.toContain('private test landmark')
  for (const reason of high.case.triage.reasons) await expect(page.getByText(reason, { exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Report submitted' })).toBeFocused()
  await expect(page.locator('a[href^="tel:"], a[href*="wa.me"]')).toHaveCount(0)
  await page.getByText('Call DUSIB 14461').click()
  await expect(page.getByText('Contact tap recorded', { exact: true })).toBeVisible()
  await expect(page.getByText('Case status · DUSIB contact tap recorded')).toBeVisible()
  await page.getByText('WhatsApp DUSIB', { exact: true }).click()
  await expect(page.getByText('Contact tap recorded', { exact: true })).toBeVisible()
  expect(new URL(page.url()).pathname).toBe('/street-report')
  expect(new URL(page.url()).search).toBe('')
  expect(await page.evaluate(() => JSON.stringify([localStorage, sessionStorage, history.state])))
    .not.toMatch(/28\.56|77\.22|private test landmark/)
  await width(page)
  await page.getByText('Did help arrive?').click()
  await page.getByText('I don’t know').click()
  await expect(page.getByText('Follow-up recorded I don’t know')).toBeVisible()
  await page.goBack()
  await expect(page.getByLabel('Observations')).toHaveValue('')
})

test('child_escalation_banner follows language and keeps entered data at 360px', async ({ page }) => {
  await page.goto('/street-report')
  await page.evaluate(() => localStorage.setItem('mock:report', 'child'))
  await fill(page)
  await page.getByLabel('Choose photo').setInputFiles(photo)
  await expect(page.getByText('Photo ready for upload')).toBeVisible()
  await page.getByText('हिन्दी').click()
  await width(page)
  await expect(page.locator('#lat')).toHaveValue('28.59')
  await page.getByText('सूचना भेजें', { exact: true }).click()
  await expect(page.getByRole('alert')).toContainText(child.child_escalation.message_hi)
  await width(page)
  await page.getByText('English').click()
  await expect(page.getByRole('alert')).toContainText(child.child_escalation.message_en)
  await page.reload()
  await expect(page.getByLabel('Latitude')).toHaveValue('')
  await expect(page.getByText('Possible child at risk')).toHaveCount(0)
})

test('denied GPS, invalid coordinates and photo recover to an unverified report', async ({ page }) => {
  await page.addInitScript(() => Object.defineProperty(navigator, 'geolocation', { value: undefined }))
  await page.goto('/street-report')
  await page.getByText('Use my current location').click()
  await expect(page.getByText(/Enter the coordinates manually/)).toBeVisible()
  await page.getByLabel('Longitude').fill('181')
  await page.getByText('Send report').click()
  await expect(page.getByLabel('Latitude')).toBeFocused()
  await expect(page.getByText(/Enter a longitude/)).toBeVisible()
  await fill(page)
  await page.getByLabel('Choose photo').setInputFiles({ name: 'bad.jpg', mimeType: 'image/jpeg', buffer: Buffer.from('bad') })
  await expect(page.getByText(/could not be opened/)).toBeVisible()
  await expect(page.getByText('Send report')).toBeDisabled()
  await page.getByText('Remove photo').click()
  await page.getByText('Send report').press('Enter')
  await expect(page.getByText('Unverified · No photo')).toBeVisible()
  await page.getByText('New report').click()
  await expect(page.getByLabel('Longitude')).toHaveValue('')
})

test('retry retains input and keys, edits rotate keys and pending sends cannot duplicate', async ({ page }) => {
  await page.addInitScript(error => {
    const original = window.fetch
    const keys: string[] = []
    window.fetch = async (input, init) => {
      if (input instanceof Request && input.method === 'POST') {
        keys.push(input.headers.get('Idempotency-Key')!)
        document.documentElement.dataset.keys = JSON.stringify(keys)
        if (keys.length === 1) throw new TypeError('offline')
        if ([2, 4].includes(keys.length)) return Response.json(error, { status: 500 })
        await new Promise(resolve => setTimeout(resolve, 200))
      }
      return original(input, init)
    }
  }, internal)
  await page.goto('/street-report')
  await fill(page)
  await page.getByLabel('Observations').fill('stairs')
  await page.getByText('Send report').click()
  await expect(page.getByRole('alert')).toContainText('Connection lost')
  await expect(page.getByLabel('Observations')).toHaveValue('stairs')
  await page.getByText('Try again', { exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('Could not save')
  await page.getByLabel('Observations').fill('west stairs')
  await page.locator('form').evaluate(form => { if (form instanceof HTMLFormElement) { form.requestSubmit(); form.requestSubmit() } })
  await expect(page.getByLabel('Observations')).toBeDisabled()
  await page.getByText('Call DUSIB 14461').click()
  await page.getByText('Retry recording only').click()
  await expect(page.getByText('Contact tap recorded', { exact: true })).toBeVisible()
  const keys = JSON.parse((await page.locator('html').getAttribute('data-keys'))!) as string[]
  expect(keys).toHaveLength(5)
  expect(keys[0]).toEqual(keys[1])
  expect(keys[3]).toEqual(keys[4])
  expect(new Set(keys).size).toBe(3)
})

test('follow-up links support direct entry, missing cases and localized answers', async ({ page }) => {
  await page.goto('/street-report/invalid/followup')
  await expect(page.getByRole('alert')).toContainText('Case not found')
  await page.goto('/street-report/cas_missing/followup')
  await page.getByText('Yes', { exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('Case not found')
  await page.goto('/street-report/cas_01/followup')
  await page.getByText('हिन्दी').click()
  await page.getByText('नहीं', { exact: true }).click()
  await expect(page.getByRole('status')).toContainText('जवाब दर्ज हुआ नहीं')
  await width(page)
})

test('late GPS cannot overwrite a manual correction and review status stays visible on desktop', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 })
  await page.addInitScript(example => {
    Object.defineProperty(navigator, 'geolocation', { value: {
      getCurrentPosition(success: PositionCallback) {
        window.addEventListener('lateposition', () => success({
          coords: { latitude: 12, longitude: 13 },
        } as GeolocationPosition))
      },
    } })
    const original = window.fetch
    window.fetch = async (input, init) => {
      if (input instanceof Request && new URL(input.url).pathname === '/reports') {
        return Response.json(example, { status: 201 })
      }
      return original(input, init)
    }
  }, { ...high, case: { ...high.case, status: 'possible_duplicate', has_photo: false, blurred_image_key: null,
    triage: { ...high.case.triage, needs_review: true, facts: null, reasons: [] } } })
  await page.goto('/street-report')
  await page.getByText('Use my current location').click()
  await fill(page)
  await page.evaluate(() => window.dispatchEvent(new Event('lateposition')))
  await expect(page.getByLabel('Latitude')).toHaveValue('28.59')
  await page.getByText('Send report').click()
  await expect(page.getByText('Case status · Possible duplicate')).toBeVisible()
  await expect(page.getByText('Needs manual review')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1280)
})
