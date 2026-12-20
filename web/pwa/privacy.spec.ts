import { expect, test } from '@playwright/test'
import identity from '../../contracts/fixtures/me_volunteer.json' with { type: 'json' }
import tasks from '../../contracts/fixtures/tasks.json' with { type: 'json' }

test('production worker caches only the shell and serves it offline without private data', async ({ page, context, baseURL }) => {
  await context.route('**/*', async route => {
    const url = new URL(route.request().url())
    if (url.origin !== baseURL) return route.abort()
    if (url.pathname === '/me') return route.fulfill({ json: identity })
    if (url.pathname === '/tasks') return route.fulfill({ json: tasks })
    return route.continue()
  })
  await page.goto('/volunteer')
  await page.evaluate(async () => { await navigator.serviceWorker.ready })
  await page.reload()
  expect(await page.evaluate(() => navigator.serviceWorker.controller?.scriptURL)).toBe(baseURL + '/sw.js')
  const manifest = await page.evaluate(async () => (await fetch('/manifest.webmanifest')).json())
  expect(manifest).toMatchObject({ start_url: '/', scope: '/', display: 'standalone' })
  expect(manifest.icons.map((i: { sizes: string }) => i.sizes)).toEqual(['192x192', '512x512'])

  if (!await page.getByLabel('Cognito ID token').isVisible()) await page.locator('.staff-login summary').click()
  await page.getByLabel('Cognito ID token').fill('only-in-memory')
  const response = page.waitForResponse(r => new URL(r.url()).pathname === '/tasks')
  await page.getByRole('button', { name: 'Continue' }).click()
  expect((await response).ok()).toBe(true)
  const cached = await page.evaluate(async () => {
    const requests = await Promise.all((await caches.keys()).map(async key => (await caches.open(key)).keys()))
    return requests.flat().map(r => [r.url, r.headers.get('Authorization')])
  })
  expect(cached.length).toBeGreaterThan(0)
  for (const [url, token] of cached) {
    expect(token).toBeNull()
    const resource = new URL(url!)
    expect(resource.origin).toBe(baseURL)
    expect(resource.pathname).toMatch(/^\/(index\.html|manifest\.webmanifest|registerSW\.js|mark\.svg|icon-(192|512)\.png|assets\/(?:[\w-]+\.(css|js)|warmth-[\w-]+\.webp|(?:lora|dm-sans|noto-sans-devanagari)-[\w-]+\.woff2))$/)
    expect([...resource.searchParams.keys()].every(k => k === '__WB_REVISION__')).toBe(true)
  }
  expect(await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))).not.toContain('only-in-memory')
  await context.unrouteAll()
  await context.setOffline(true)
  await page.goto('/volunteer/tsk_02')
  if (!await page.getByLabel('Cognito ID token').isVisible()) await page.locator('.staff-login summary').click()
  await expect(page.getByLabel('Cognito ID token')).toBeVisible()
  await expect(page.locator('article')).toHaveCount(0)
  expect(await page.evaluate(async () => {
    try { await fetch('/me'); return true } catch { return false }
  })).toBe(false)
})

test('a volunteer session cannot unlock coordinator data or the assistant', async ({ page, baseURL }) => {
  let snapshots = 0
  await page.route('**/*', route => {
    const url = new URL(route.request().url())
    if (url.origin !== baseURL) return route.abort()
    if (url.pathname === '/me') return route.fulfill({ json: identity })
    if (url.pathname === '/map/state') snapshots++
    return route.continue()
  })
  await page.setViewportSize({ width: 360, height: 800 })
  await page.goto('/coordinator')
  await expect(page.getByLabel('Email address')).toBeVisible()
  if (!await page.getByLabel('Cognito ID token').isVisible()) await page.locator('.staff-login summary').click()
  await page.getByLabel('Cognito ID token').fill('only-in-memory')
  await page.getByRole('button', { name: 'Continue' }).click()
  await expect(page.getByRole('alert')).toContainText('Coordinator access required')
  await expect(page.locator('.assistant')).toHaveCount(0)
  expect(snapshots).toBe(0)
  await page.getByRole('button', { name: 'Clear session' }).click()
  await page.getByRole('button', { name: 'हिन्दी' }).click()
  await expect(page.getByLabel('ईमेल पता')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
})
