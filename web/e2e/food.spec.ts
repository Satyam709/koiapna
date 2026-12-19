import { expect, test, type Page } from '@playwright/test'
import zxing from '@zxing/library'
import received from '../../contracts/fixtures/item_received.json' with { type: 'json' }

async function mobile(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
}
async function fillFood(page: Page) {
  await page.getByLabel('Dishes').fill('dal, rice')
  await page.getByLabel('Portions').fill('80')
  await page.getByLabel('Food type').selectOption('yes')
  await page.getByLabel('Storage').selectOption('room_temp')
  await page.getByLabel('Cooked at').fill('2026-12-18T00:30')
  await page.getByLabel('Latitude').fill('28.56')
  await page.getByLabel('Longitude').fill('77.25')
  await page.getByRole('checkbox').check()
}

test('food_offer_too_late_message keeps fields editable and demand is a public aggregate', async ({ page }) => {
  await page.goto('/food-rescue')
  await page.getByText('Meal needs nearby').click()
  await page.getByLabel('Choose a public site').selectOption('sit_shelter_01')
  await expect(page.getByText(/Meals needed within/)).toContainText('100')
  await fillFood(page)
  await page.evaluate(() => localStorage.setItem('mock:food', 'late'))
  await page.getByRole('button', { name: 'Offer food' }).click()
  await expect(page.getByRole('alert')).toContainText('isn’t enough time')
  await page.getByText('हिन्दी').click()
  await expect(page.getByRole('alert')).toContainText('धन्यवाद')
  await expect(page.getByLabel('व्यंजन')).toHaveValue('dal, rice')
  await mobile(page)
  await page.evaluate(() => localStorage.removeItem('mock:food'))
  await page.getByText('English').click()
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.getByText('Offer submitted')).toBeVisible()
  await expect(page.getByText(/Safe until/)).toContainText('2026-12-18 02:30 IST')
  await page.getByText('Refresh status').click()
  await expect(page.getByText('Refresh status')).toBeEnabled()
  await expect(page.locator('form')).toHaveCount(0)
})

test('voice capture creates only an editable draft and requires a fresh checklist', async ({ page }) => {
  await page.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = async () => {
      const ctx = new AudioContext()
      const oscillator = ctx.createOscillator()
      const out = ctx.createMediaStreamDestination()
      oscillator.connect(out)
      oscillator.start()
      return out.stream
    }
  })
  await page.goto('/food-rescue')
  await fillFood(page)
  await page.getByText('Record', { exact: true }).click()
  await page.waitForFunction(() => navigator.mediaDevices && document.querySelector('form fieldset:disabled'))
  await page.waitForTimeout(450)
  await page.getByText('Stop', { exact: true }).click()
  await page.getByText('Get editable draft').click()
  await expect(page.getByLabel('Portions')).toHaveValue('200')
  await expect(page.getByLabel('Storage')).toHaveValue('')
  await expect(page.getByRole('checkbox')).not.toBeChecked()
  await expect(page.getByText('Offer submitted')).toHaveCount(0)
  await page.getByLabel('Portions').fill('175')
  await page.getByLabel('Storage').selectOption('chilled')
  await page.getByRole('checkbox').check()
  const sent = page.waitForRequest(req => req.url().endsWith('/food-offers'))
  await page.getByRole('button', { name: 'Offer food' }).click()
  expect((await sent).postDataJSON()).toMatchObject({ draft_id: 'drf_01', portions: 175, storage: 'chilled' })
  await expect(page.getByText('Offer submitted')).toBeVisible()
})

test('food validation and duplicate protection preserve the retry key', async ({ page }) => {
  await page.addInitScript(() => {
    const original = window.fetch
    const keys: string[] = []
    window.fetch = async (request, init) => {
      if (request instanceof Request && request.url.endsWith('/food-offers')) {
        keys.push(request.headers.get('Idempotency-Key')!)
        document.body.dataset.keys = JSON.stringify(keys)
        if (keys.length === 1) throw new TypeError()
      }
      return original(request, init)
    }
  })
  await page.goto('/food-rescue')
  await fillFood(page)
  await page.getByLabel('Latitude').fill('91')
  await page.getByRole('button', { name: 'Offer food' }).click()
  await expect(page.getByRole('alert')).toContainText('coordinates')
  await page.getByLabel('Latitude').fill('28.56')
  await page.getByRole('button', { name: 'Offer food' }).click()
  await expect(page.getByRole('alert')).toContainText('Request failed')
  await page.evaluate(() => { document.forms[0]!.requestSubmit(); document.forms[0]!.requestSubmit() })
  await expect(page.getByText('Offer submitted')).toBeVisible()
  const keys = JSON.parse((await page.locator('body').getAttribute('data-keys'))!) as string[]
  expect(keys).toHaveLength(2)
  expect(keys[0]).toBe(keys[1])
})

test('need_edit_sends_patch and shows returned quantities', async ({ page }) => {
  await page.goto('/needs')
  await page.getByLabel('Need type').selectOption('items')
  await page.getByText('Edit need').first().click()
  await page.getByLabel('Quantity').fill('10')
  const sent = page.waitForRequest(req => req.method() === 'PATCH')
  await page.getByText('Save changes').click()
  const request = await sent
  expect(request.url()).toMatch(/\/needs\/ned_01$/)
  expect(request.postDataJSON().items).toEqual([{ item_type: 'blanket', size: 'adult', qty: 10 }])
  await expect(page.getByText(/Need saved/)).toBeVisible()
  await expect(page.locator('article').first()).toContainText('× 10')
  await mobile(page)
})

test('meal need filters, empty state, creation and Hindi labels', async ({ page }) => {
  await page.goto('/needs')
  await page.getByLabel('Need type').selectOption('meals')
  await expect(page.locator('article')).toHaveCount(1)
  await page.getByLabel('Status').selectOption('cancelled')
  await expect(page.getByText('No results available.')).toBeVisible()
  await page.getByText('Create need').click()
  await page.getByLabel('Site').selectOption('sit_shelter_02')
  await page.getByLabel('Meals', { exact: true }).fill('45')
  await page.getByLabel('Deadline').fill('2026-12-18T02:30')
  await page.getByText('हिन्दी').click()
  await mobile(page)
  await page.getByRole('button', { name: 'ज़रूरत जोड़ें' }).click()
  await expect(page.getByRole('status')).toContainText('ज़रूरत सहेजी गई')
  await expect(page.locator('article').first()).toContainText('45')
})

test('scan_received_updates_stock after permission failure, invalid and unknown codes', async ({ page }) => {
  await page.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = async () => { throw new DOMException('denied', 'NotAllowedError') }
  })
  await page.goto('/scan')
  await page.getByLabel('Site').selectOption('sit_cp_02')
  await page.getByText('Scan QR').click()
  await expect(page.getByRole('alert')).toContainText('Camera unavailable')
  await page.getByLabel('Item code').fill('https://example.test')
  await page.getByText('Confirm handoff').click()
  await expect(page.getByRole('alert')).toContainText('GM-7K3P')
  await page.getByLabel('Item code').fill('GM-0000')
  await page.getByText('Confirm handoff').click()
  await expect(page.getByRole('alert')).toContainText('No record')
  await page.getByLabel('Item code').fill('GM-7K3P')
  await page.getByText('Confirm handoff').press('Enter')
  await expect(page.getByRole('status').first()).toContainText('Handoff confirmed')
  await expect(page.getByText(/Received 101/)).toContainText('Available 49')
  await mobile(page)
})

test('ZXing decodes camera frames without posting until the operator confirms bundled', async ({ page }) => {
  const matrix = new zxing.QRCodeWriter().encode('GM-7K3P', zxing.BarcodeFormat.QR_CODE, 320, 320, new Map())
  const dots: number[] = []
  for (let y = 0; y < 320; y++) for (let x = 0; x < 320; x++) if (matrix.get(x, y)) dots.push(y * 320 + x)
  await page.addInitScript(pixels => {
    navigator.mediaDevices.getUserMedia = async () => {
      const canvas = document.createElement('canvas')
      canvas.width = canvas.height = 320
      const ctx = canvas.getContext('2d')!
      function draw() {
        ctx.fillStyle = 'white'
        ctx.fillRect(0, 0, 320, 320)
        ctx.fillStyle = 'black'
        for (const p of pixels) ctx.fillRect(p % 320, Math.floor(p / 320), 1, 1)
      }
      draw()
      const stream = canvas.captureStream(10)
      const timer = setInterval(() => stream.active ? draw() : clearInterval(timer), 150)
      return stream
    }
  }, dots)
  await page.goto('/scan')
  await page.getByLabel('Site').selectOption('sit_cp_02')
  await page.getByText('Scan QR').click()
  await expect(page.getByLabel('Item code')).toHaveValue('GM-7K3P', { timeout: 12000 })
  await expect(page.locator('video')).toHaveCount(0)
  await expect(page.getByText(/Handoff confirmed/)).toHaveCount(0)
  await page.getByLabel('Action').selectOption('bundled')
  await page.getByText('Confirm handoff').click()
  await expect(page.getByText(/Handoff confirmed/)).toContainText('Bundled')
})

test('mismatched scan response cannot confirm handoff', async ({ page }) => {
  await page.addInitScript(item => {
    const original = window.fetch
    window.fetch = async (req, init) => req instanceof Request && req.url.endsWith('/scan')
      ? Response.json(item) : original(req, init)
  }, received)
  await page.goto('/scan')
  await page.getByLabel('Site').selectOption('sit_cp_01')
  await page.getByLabel('Item code').fill('GM-7K3P')
  await page.getByText('Confirm handoff').click()
  await expect(page.getByRole('alert')).toContainText('did not confirm')
  await expect(page.getByText('Site stock')).toHaveCount(0)
})

test('desktop scanner recovers from a failed request without a second logical handoff', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 })
  await page.addInitScript(() => {
    const original = window.fetch
    const keys: string[] = []
    window.fetch = async (req, init) => {
      if (req instanceof Request && req.url.endsWith('/scan')) {
        keys.push(req.headers.get('Idempotency-Key')!)
        document.body.dataset.keys = JSON.stringify(keys)
        if (keys.length === 1) throw new TypeError('offline')
      }
      return original(req, init)
    }
  })
  await page.goto('/scan')
  await page.getByLabel('Site').selectOption('sit_cp_02')
  await page.getByLabel('Item code').fill('GM-7K3P')
  await page.getByText('Confirm handoff').click()
  await expect(page.getByRole('alert')).toContainText('Request failed')
  await expect(page.getByLabel('Item code')).toHaveValue('GM-7K3P')
  await page.evaluate(() => { document.forms[0]!.requestSubmit(); document.forms[0]!.requestSubmit() })
  await expect(page.getByText(/Handoff confirmed/)).toBeVisible()
  const keys = JSON.parse((await page.locator('body').getAttribute('data-keys'))!) as string[]
  expect(keys).toHaveLength(2)
  expect(keys[0]).toBe(keys[1])
  await page.getByText('Scan another item').click()
  await page.getByLabel('Item code').fill('GM-7K3P')
  await page.getByText('Confirm handoff').click()
  await expect(page.getByRole('alert')).toContainText('already recorded')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1280)
})

test('needs list recovers from a loading failure and supports an empty response', async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('mock:food', 'empty')
    const original = window.fetch
    let fail = true
    window.fetch = async (req, init) => {
      if (fail && req instanceof Request && req.url.endsWith('/needs')) {
        fail = false
        throw new TypeError('offline')
      }
      return original(req, init)
    }
  })
  await page.goto('/needs')
  await expect(page.getByRole('alert')).toContainText('Request failed')
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.getByText('No results available.')).toBeVisible()
  await expect(page.getByText('Create need')).toBeEnabled()
})
