import { expect, test } from '@playwright/test'

test('skip link and keyboard navigation reach the next route and donation step', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('status')).toHaveText('Connected')
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: 'Skip to main content' })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.locator('#content')).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: 'Give warmth' })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.locator('h1')).toBeFocused()
  await expect(page).toHaveTitle('Give warmth · Garmahat')
  await page.getByRole('button', { name: 'Next', exact: true }).press('Enter')
  await expect(page.getByRole('heading', { name: 'Item photo' })).toBeFocused()
  await page.getByRole('button', { name: 'Back' }).press('Enter')
  await expect(page.getByRole('heading', { name: 'Most needed now' })).toBeFocused()
})

test('validation focuses and describes the field, camera can be dismissed from the keyboard', async ({ page }) => {
  await page.goto('/food-rescue')
  await page.getByRole('button', { name: 'Offer food' }).press('Enter')
  const dishes = page.getByLabel('Dishes')
  await expect(dishes).toBeFocused()
  await expect(dishes).toHaveAccessibleDescription(/Check the required fields/)
  await expect(dishes).toHaveAttribute('aria-invalid', 'true')
  await dishes.fill('Dal')
  await expect(page.getByRole('alert')).toHaveCount(0)
  await page.goto('/scan')
  await page.getByLabel('Site').selectOption('sit_cp_02')
  const camera = page.getByRole('button', { name: 'Scan QR' })
  await camera.press('Enter')
  await expect(page.getByRole('button', { name: 'Stop' })).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(camera).toBeFocused()
  await page.getByLabel('Item code').fill('https://invalid.test')
  await page.getByRole('button', { name: 'Confirm handoff' }).press('Enter')
  await expect(page.getByLabel('Item code')).toBeFocused()
  await expect(page.getByLabel('Item code')).toHaveAccessibleDescription(/GM-7K3P/)
  await page.getByRole('button', { name: 'हिन्दी' }).press('Enter')
  await expect(page.getByLabel('सामान का कोड')).toHaveAccessibleDescription(/जैसा कोड/)
})

test('map selection works from the keyboard in both the Hindi map and list', async ({ page }) => {
  await page.goto('/coordinator')
  await page.getByRole('combobox', { name: 'Show', exact: true }).selectOption('shelter')
  await page.getByRole('button', { name: 'हिन्दी' }).click()
  await expect(page.getByRole('button', { name: 'नक्शा बड़ा करें' })).toBeVisible({ timeout: 15000 })
  const marker = page.locator('.pin').first()
  await marker.press('Space')
  await expect(marker).toHaveAttribute('aria-pressed', 'true')
  await page.getByRole('button', { name: 'सूची', exact: true }).press('Enter')
  const list = page.locator('.places button')
  await expect(list.first()).toHaveAttribute('aria-pressed', 'true')
  await list.nth(1).press('Enter')
  await expect(list.nth(1)).toHaveAttribute('aria-pressed', 'true')
  await expect(list.first()).toHaveAttribute('aria-pressed', 'false')
})

for (const width of [360, 768, 1280]) {
  test('Hindi routes fit at ' + width + 'px with named controls', async ({ page }) => {
    await page.setViewportSize({ width, height: 800 })
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await page.addInitScript(() => localStorage.setItem('language', 'hi'))
    for (const [route, ready] of [
      ['/', '.home-actions'], ['/give-warmth', 'h2'], ['/street-report', 'textarea'],
      ['/food-rescue', 'form'], ['/needs', 'select'], ['/scan', 'select'],
      ['/volunteer', 'article'], ['/coordinator', '.places button'],
      ['/coordinator/tasks', '.records a'], ['/coordinator/cases', '.records a'],
      ['/coordinator/events', 'select'], ['/replay', 'form'],
    ] as const) {
      await page.goto(route)
      await expect(page.locator(ready).first()).toBeVisible()
      await expect(page.locator('html')).toHaveAttribute('lang', 'hi')
      await expect(page.locator('main h1')).toHaveCount(1)
      expect(await page.evaluate(() => document.documentElement.scrollWidth), route).toBeLessThanOrEqual(width)
      expect(await page.locator('input,select,textarea').evaluateAll(fields => fields.filter(field =>
        !(field as HTMLInputElement).labels?.length && !field.hasAttribute('aria-label')).length), route).toBe(0)
    }
  })
}

test('mobile navigation opens by keyboard, restores focus and navigates in Hindi', async ({ page }) => {
  await page.goto('/')
  const menu = page.getByRole('button', { name: 'Menu' })
  await menu.press('Enter')
  const drawer = page.getByRole('dialog')
  await expect(drawer.getByRole('button', { name: 'Close' })).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(menu).toBeFocused()
  await page.getByRole('button', { name: 'हिन्दी' }).click()
  await page.getByRole('button', { name: 'मेन्यू' }).click()
  await drawer.getByRole('link', { name: 'भोजन बचाएँ' }).press('Enter')
  await expect(drawer).toBeHidden()
  await expect(page.locator('main h1')).toHaveText('भोजन बचाएँ')
  await expect(page.locator('main h1')).toBeFocused()
})

test('coordinator location rows fit their contents at supported widths', async ({ page }) => {
  await page.goto('/coordinator')
  const records = page.locator('.places button')
  await expect(records.first()).toBeVisible()
  for (const width of [360, 768, 1280, 1600]) {
    await page.setViewportSize({ width, height: 900 })
    await page.evaluate(() => document.fonts.ready)
    expect(await records.evaluateAll(rows => rows.every(row =>
      row.scrollHeight <= row.clientHeight + 1 && row.scrollWidth <= row.clientWidth + 1
    )), String(width)).toBe(true)
  }
})
