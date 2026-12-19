import { expect, test, type Page } from '@playwright/test'
import { resolve } from 'node:path'

const blanket = resolve('../contracts/fixtures/media/blanket.jpg')
const blank = resolve('../contracts/fixtures/media/blank.jpg')
const preview = 'img[alt="Photo ready for upload"]'

test.use({ isMobile: true, hasTouch: true, viewport: { width: 360, height: 800 } })

test.beforeEach(async ({ page }) => {
  await page.goto('/give-warmth')
  await page.getByRole('button', { name: 'Next' }).click()
  await expect(page.getByRole('heading', { name: 'Item photo' })).toBeVisible()
})

// Use Chromium's own encoders and a repeatable high-detail source, without fixture files.
async function generatePhoto(page: Page, type: string, width: number, height: number) {
  return page.getByLabel('Choose photo').evaluate(async (input: HTMLInputElement, options) => {
    const canvas = document.createElement('canvas')
    canvas.width = options.width
    canvas.height = options.height
    const ctx = canvas.getContext('2d')!
    const pixels = ctx.createImageData(canvas.width, canvas.height)
    let seed = 43
    for (let i = 0; i < pixels.data.length; i++) {
      seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
      pixels.data[i] = i % 4 === 3 ? 255 : seed >>> 24
    }
    ctx.putImageData(pixels, 0, 0)
    const blob = await new Promise<Blob | null>(done => canvas.toBlob(done, options.type, .96))
    if (!blob || blob.type !== options.type) throw new Error('Test image encoding failed')
    const transfer = new DataTransfer()
    transfer.items.add(new File([blob], 'source.' + options.type.split('/')[1], { type: blob.type }))
    input.files = transfer.files
    input.dispatchEvent(new Event('change', { bubbles: true }))
    return blob.size
  }, { type, width, height })
}

async function measurePreview(page: Page) {
  return page.locator(preview).evaluate(async (img: HTMLImageElement) => {
    await img.decode()
    const file = await (await fetch(img.src)).blob()
    return { width: img.naturalWidth, height: img.naturalHeight, bytes: file.size, type: file.type }
  })
}

for (const [type, width, height] of [
  ['image/jpeg', 2400, 1800],
  ['image/png', 1600, 1600],
  ['image/webp', 960, 1920],
] as const) {
  test('Canvas compression for ' + type, async ({ page }) => {
    const bytes = await generatePhoto(page, type, width, height)
    const output = await measurePreview(page)
    console.log('Photo measurement', { type, width, height, bytes, output })
    expect(output.type).toBe('image/jpeg')
    expect(output.bytes).toBeGreaterThan(0)
    expect(output.bytes).toBeLessThanOrEqual(2_000_000)
    expect(Math.max(output.width, output.height)).toBe(1600)
    expect(output.width / output.height).toBeCloseTo(width / height, 3)
    if (type === 'image/png') expect(bytes).toBeGreaterThan(4 * 1024 * 1024)
  })
}

test('camera and gallery inputs support replacement, removal, and reselecting a file', async ({ page }) => {
  const camera = page.getByLabel('Take photo')
  const gallery = page.getByLabel('Choose photo')
  for (const input of [camera, gallery]) {
    await expect(input).toHaveAttribute('accept', 'image/jpeg,image/png,image/webp')
    await expect(input).not.toHaveAttribute('multiple', '')
  }
  await expect(camera).toHaveAttribute('capture', 'environment')
  expect(await gallery.getAttribute('capture')).toBeNull()
  const chooser = page.waitForEvent('filechooser')
  await camera.tap()
  await (await chooser).setFiles(blanket)
  const first = await measurePreview(page)
  expect(first).toMatchObject({ width: 640, height: 480 })
  const oldUrl = await page.locator(preview).getAttribute('src')
  await page.getByLabel('Replace photo').setInputFiles(blank)
  await expect(page.locator(preview)).not.toHaveAttribute('src', oldUrl!)
  const second = await measurePreview(page)
  expect(second.bytes).not.toBe(first.bytes)
  await page.getByRole('button', { name: 'Remove photo' }).tap()
  await expect(page.locator(preview)).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Check photo' })).toHaveCount(0)
  await gallery.setInputFiles(blank)
  expect(await measurePreview(page)).toEqual(second)
  await page.getByRole('button', { name: 'हिन्दी' }).tap()
  await expect(page.getByRole('button', { name: 'फ़ोटो जाँचें' })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
})

test('unsupported and corrupt images never become uploadable', async ({ page }) => {
  const gallery = page.getByLabel('Choose photo')
  await gallery.setInputFiles(resolve('../contracts/fixtures/media/not_an_image.txt'))
  await expect(page.getByRole('alert')).toContainText('JPEG, PNG or WebP')
  await gallery.setInputFiles({ name: 'broken.jpg', mimeType: 'image/jpeg', buffer: Buffer.from([255, 216, 255, 1]) })
  await expect(page.getByRole('alert')).toContainText('could not be opened')
  await expect(page.locator(preview)).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Check photo' })).toHaveCount(0)
  await gallery.setInputFiles(blanket)
  await expect(page.locator(preview)).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('null Canvas output and persistent oversize output fail safely', async ({ page }) => {
  const gallery = page.getByLabel('Choose photo')
  await page.evaluate(() => {
    HTMLCanvasElement.prototype.toBlob = callback => callback(null)
  })
  await gallery.setInputFiles(blanket)
  await expect(page.getByRole('alert')).toContainText('Could not prepare')
  await page.getByRole('button', { name: 'Remove photo' }).click()
  await page.evaluate(() => {
    HTMLCanvasElement.prototype.toBlob = callback =>
      callback(new Blob([new Uint8Array(2_000_001)], { type: 'image/jpeg' }))
  })
  await gallery.setInputFiles(blanket)
  await expect(page.getByRole('alert')).toContainText('Could not prepare')
  await expect(page.getByRole('button', { name: 'Check photo' })).toHaveCount(0)
})

type Upload = {
  key: string | null
  fields: string[]
  declared: FormDataEntryValue | null
  bytes: number
  format: string
  matchesPreview: boolean
}

declare function recordUpload(upload: Upload): Promise<void>

// Inspect the serialized Request at the browser fetch boundary. Fail only the
// specified attempts, then let the existing service worker answer the request.
async function observeUploads(page: Page, failures: number) {
  const uploads: Upload[] = []
  await page.exposeFunction('recordUpload', (upload: Upload) => uploads.push(upload))
  await page.evaluate(remaining => {
    const send = window.fetch.bind(window)
    window.fetch = async (input, init) => {
      if (input instanceof Request && new URL(input.url).pathname === '/items/check') {
        const form = await input.clone().formData()
        const file = form.get('image')
        if (!(file instanceof File)) throw new Error('Expected binary image')
        const img = document.querySelector<HTMLImageElement>('.photo-capture img')!
        const before = new Uint8Array(await (await send(img.src)).arrayBuffer())
        const after = new Uint8Array(await file.arrayBuffer())
        await recordUpload({
          key: input.headers.get('Idempotency-Key'), fields: [...form.keys()],
          declared: form.get('declared_type'), bytes: file.size, format: file.type,
          matchesPreview: before.length === after.length && before.every((byte, i) => byte === after[i]),
        })
        if (remaining-- > 0) throw new TypeError('Simulated connection loss')
      }
      return send(input, init)
    }
  }, failures)
  return uploads
}

test('multipart sends the compressed preview and retries with the same key through MSW', async ({ page }) => {
  const uploads = await observeUploads(page, 1)
  const inputBytes = await generatePhoto(page, 'image/png', 1800, 1350)
  const output = await measurePreview(page)
  expect(output.bytes).toBeLessThan(inputBytes)
  await page.getByRole('combobox').selectOption('blanket')
  await page.getByRole('button', { name: 'Check photo' }).tap()
  await expect(page.getByRole('alert')).toContainText('photo check failed')
  expect(uploads[0]?.key).toMatch(/^[a-f0-9-]{36}$/)
  expect(uploads[0]).toMatchObject({
    fields: ['image', 'declared_type'], declared: 'blanket', bytes: output.bytes,
    format: 'image/jpeg', matchesPreview: true,
  })
  await page.getByRole('button', { name: 'Try again' }).tap()
  await expect(page.getByText('Photo check complete.')).toBeVisible()
  expect(uploads).toHaveLength(2)
  expect(uploads[1]).toEqual(uploads[0])
  await page.getByRole('button', { name: 'Check another photo' }).tap()
  await expect(page.getByLabel('Choose photo')).toBeVisible()
  await expect(page.locator(preview)).toHaveCount(0)
})

test('replacing a photo or changing its declaration starts a new action', async ({ page }) => {
  const uploads = await observeUploads(page, 2)
  const submit = page.getByRole('button', { name: 'Check photo' })
  await page.getByLabel('Choose photo').setInputFiles(blanket)
  await submit.tap()
  await expect(page.getByRole('alert')).toBeVisible()
  await page.getByLabel('Replace photo').setInputFiles(blank)
  await submit.tap()
  await expect(page.getByRole('alert')).toBeVisible()
  await page.getByRole('combobox').selectOption('cap_socks')
  await submit.tap()
  await expect(page.getByText('Photo check complete.')).toBeVisible()
  expect(uploads.map(upload => upload.declared)).toEqual([null, null, 'cap_socks'])
  expect(uploads[0]?.fields).toEqual(['image'])
  expect(uploads[1]?.bytes).not.toBe(uploads[0]?.bytes)
  expect(uploads.every(upload => upload.matchesPreview && upload.key)).toBe(true)
  expect(new Set(uploads.map(upload => upload.key)).size).toBe(3)
})
