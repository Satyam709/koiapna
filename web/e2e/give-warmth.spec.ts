import { expect, test } from '@playwright/test'

test('read-only preview keeps its step when the language changes', async ({ page }) => {
  const submissions: string[] = []
  page.on('request', request => {
    if (request.method() === 'POST') submissions.push(request.url())
  })
  await page.goto('/')
  await page.getByRole('link', { name: 'Give warmth' }).click()
  await expect(page).toHaveURL(/\/give-warmth$/)
  for (const title of ['Most needed now', 'Item photo', 'Item check']) {
    await expect(page.getByRole('heading', { name: title })).toBeVisible()
    await page.getByRole('button', { name: 'Next' }).click()
  }
  await page.getByRole('button', { name: 'हिन्दी' }).click()
  await expect(page.getByText('सामान कैसे दें')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
  await page.getByRole('button', { name: 'आगे' }).click()
  await expect(page.getByText('सामान का कोड')).toBeVisible()
  await page.getByRole('button', { name: 'आगे' }).click()
  await expect(page.getByText('दान की स्थिति')).toBeVisible()
  await page.getByRole('button', { name: 'फिर से शुरू करें' }).click()
  await expect(page.getByText('अभी सबसे ज़्यादा ज़रूरत')).toBeVisible()
  expect(submissions).toEqual([])
})

test('item links verify the code and support direct visits and refresh', async ({ page }) => {
  await page.goto('/give-warmth/success/GM-7K3P')
  await expect(page.getByText('GM-7K3P')).toBeVisible()
  await page.getByRole('link', { name: 'Track donation' }).click()
  await expect(page).toHaveURL(/\/track\/GM-7K3P$/)
  await page.reload()
  await expect(page.getByText('GM-7K3P')).toBeVisible()
  await page.goto('/track/GM-9999')
  await expect(page.getByText('Item code not found.')).toBeVisible()
  await page.goto('/track/invalid')
  await expect(page.getByRole('alert')).toContainText('GM-XXXX')
})
