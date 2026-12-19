import { expect, test } from '@playwright/test'

test('mock health, language persistence and mobile layout', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('status')).toHaveText('Connected')
  await page.getByRole('button', { name: 'हिन्दी' }).click()
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('lang', 'hi')
  await expect(page.getByRole('status')).toHaveText('सेवा उपलब्ध है')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
  await page.getByRole('button', { name: 'English' }).click()
  await expect(page.getByRole('heading')).toHaveText('Share warmth tonight.')
})

test('recovers from an API error without reloading', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('mock:health', 'error'))
  await page.goto('/')
  await expect(page.getByRole('status')).toHaveText('Unable to connect')
  await page.evaluate(() => localStorage.removeItem('mock:health'))
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.getByRole('status')).toHaveText('Connected')
})

test('unknown routes offer a way home', async ({ page }) => {
  await page.goto('/missing')
  await page.getByRole('link', { name: 'Back home' }).click()
  await expect(page.getByRole('status')).toHaveText('Connected')
})
