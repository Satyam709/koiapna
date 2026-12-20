import { test, expect, type Page } from '@playwright/test'
import { resolve } from 'node:path'
import tasks from '../../contracts/fixtures/tasks.json' with { type: 'json' }
import proof from '../../contracts/fixtures/upload_proof.json' with { type: 'json' }

const photo = resolve('../contracts/fixtures/media/blanket.jpg')
const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true })
async function mode(page: Page, value: string) {
  await page.evaluate(v => localStorage.setItem('mock:volunteer', v), value)
}
async function width(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
}
async function pending(page: Page) {
  return page.evaluate(() => new Promise<string>((resolve, reject) => {
    const db = indexedDB.open('garmahat-actions')
    db.onsuccess = () => {
      const query = db.result.transaction('pending').objectStore('pending').getAll()
      query.onsuccess = () => { db.result.close(); resolve(JSON.stringify(query.result.flat())) }
      query.onerror = reject
    }
  }))
}

test('task discovery filters and detail support keyboard and Hindi at 360px', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('link', { name: 'Volunteer tasks' }).press('Enter')
  await expect(page.locator('article')).toHaveCount(3)
  await page.getByLabel('Status').selectOption('mine')
  await expect(page.locator('article')).toHaveCount(2)
  await page.getByLabel('Category').selectOption('meals')
  await page.getByLabel('Sort by').selectOption('recent')
  await expect(page.locator('article')).toContainText('Safe until')
  await page.getByRole('link', { name: /View task/ }).press('Enter')
  await expect(page.getByText(tasks[1]!.explanation)).toBeVisible()
  await expect(page.getByText(tasks[1]!.pickup.name, { exact: false })).toBeVisible()
  await width(page)
  await button(page, 'हिन्दी').click()
  await expect(button(page, 'लेने की पुष्टि करें')).toBeVisible()
  await width(page)
  await page.getByRole('link', { name: 'मेरे सभी काम' }).click()
  await expect(page.locator('article')).toHaveCount(1)
})

test('task list handles loading, failure, retry, empty and unavailable detail', async ({ page }) => {
  await page.addInitScript(() => {
    const original = window.fetch
    window.fetch = async (req, init) => {
      if (req instanceof Request && new URL(req.url).pathname === '/tasks') {
        await new Promise(resolve => setTimeout(resolve, 400))
      }
      return original(req, init)
    }
    localStorage.setItem('mock:volunteer', 'error')
  })
  await page.goto('/volunteer')
  await expect(page.getByText('Loading…')).toBeVisible()
  await expect(page.getByRole('alert')).toContainText('Request failed')
  await mode(page, 'empty')
  await button(page, 'Try again').click()
  await expect(page.getByText('No results available.')).toBeVisible()
  await page.goto('/volunteer/tsk_unknown')
  await expect(page.getByRole('alert')).toContainText('unavailable')
})

test('task countdown follows the absolute deadline across refresh and does not expire the offer locally', async ({ page }) => {
  const deadline = Date.parse(tasks[0]!.deadline)
  await page.clock.setFixedTime(deadline - 90000)
  await page.goto('/volunteer/tsk_01')
  await expect(page.getByRole('timer')).toContainText('00:01:30')
  await expect(page.getByText(/Offer window/)).toContainText('Exact expiry is unavailable')
  await page.clock.setFixedTime(deadline - 15000)
  await page.reload()
  await expect(page.getByRole('timer')).toContainText('00:00:15')
  await page.clock.setFixedTime(deadline + 1)
  await expect(page.getByRole('timer')).toContainText('deadline passed')
  await mode(page, 'expired')
  await button(page, 'Accept task').click()
  await expect(page.locator('article small')).toContainText('Expired')
  await expect(button(page, 'Confirm pickup')).toHaveCount(0)
})

test('claim waits for confirmation, prevents duplicate sends and reuses key after failure', async ({ page }) => {
  await page.addInitScript(() => {
    const original = window.fetch
    const keys: string[] = []
    window.fetch = async (req, init) => {
      if (req instanceof Request && req.url.endsWith('/claim')) {
        keys.push(req.headers.get('Idempotency-Key')!)
        document.body.dataset.keys = JSON.stringify(keys)
        if (keys.length === 1) throw new TypeError('offline')
        await new Promise(resolve => setTimeout(resolve, 450))
      }
      return original(req, init)
    }
  })
  await page.goto('/volunteer/tsk_01')
  const claim = button(page, 'Accept task')
  await claim.click()
  await expect(page.getByRole('alert')).toContainText('Request failed')
  await claim.evaluate(node => { (node as HTMLButtonElement).click(); (node as HTMLButtonElement).click() })
  await expect(button(page, 'Decline')).toBeDisabled()
  await expect(button(page, 'Confirm pickup')).toHaveCount(0)
  await expect(page.locator('article small')).toContainText('Claimed')
  const keys = JSON.parse((await page.locator('body').getAttribute('data-keys'))!) as string[]
  expect(keys).toHaveLength(2)
  expect(keys[0]).toBe(keys[1])
  await button(page, 'Release task').click()
  await expect(page.getByText('Task released')).toBeVisible()
})

test('conflict_409_shows_already_claimed', async ({ page }) => {
  await page.goto('/volunteer/tsk_01')
  await mode(page, 'taken')
  await button(page, 'Accept task').click()
  await expect(page.getByRole('alert')).toContainText('Already claimed by another team')
  await expect(button(page, 'Confirm pickup')).toHaveCount(0)
})

test('two_tabs_claim_same_task_one_wins on shared MSW fixtures', async ({ page, context }) => {
  const other = await context.newPage()
  const pages = [page, other]
  for (const tab of pages) {
    await tab.goto('/volunteer/tsk_01')
    await expect(button(tab, 'Accept task')).toBeEnabled()
  }
  const responses = pages.map(tab => tab.waitForResponse(r => r.url().endsWith('/claim')))
  await Promise.all(pages.map(tab => button(tab, 'Accept task').click()))
  expect((await Promise.all(responses)).map(r => r.status()).sort()).toEqual([200, 409])
})

test('offline_actions_replayed_in_order after actual browser disconnect', async ({ page, context }) => {
  await page.clock.setFixedTime(Date.parse(tasks[1]!.safe_until!) - 60000)
  await page.goto('/volunteer/tsk_02')
  await expect(button(page, 'Confirm pickup')).toBeEnabled()
  await context.setOffline(true)
  await expect(page.getByText(/Offline\. Pickup/)).toBeVisible()
  await button(page, 'Confirm pickup').click()
  await expect(page.getByText(/Pickup is pending/)).toBeVisible()
  await expect(page.locator('article small')).toContainText('Claimed')
  await page.getByLabel('Delivered quantity').fill('0')
  await button(page, 'Confirm delivery').click()
  await expect(page.getByText(/Pending delivery/)).toBeVisible()
  const saved = await pending(page)
  expect(JSON.parse(saved)).toHaveLength(2)
  expect(saved).not.toMatch(/address|token|name|image|lat|lng/)
  await width(page)
  const events: string[] = []
  page.on('request', r => { if (r.method() === 'POST') events.push(new URL(r.url()).pathname) })
  await context.setOffline(false)
  await expect(page.locator('article small')).toContainText('Delivered')
  await expect(page.getByText('Action confirmed by server')).toBeVisible()
  expect(events).toEqual(['/tasks/tsk_02/pickup', '/tasks/tsk_02/deliver'])
  expect(await pending(page)).toBe('[]')
})

test('failed sync persists across reload and recovers with the original key', async ({ page }) => {
  await page.clock.setFixedTime(Date.parse(tasks[1]!.safe_until!) - 60000)
  await page.goto('/volunteer/tsk_02')
  await mode(page, 'fail-pickup')
  await button(page, 'Confirm pickup').click()
  await expect(page.getByRole('alert')).toContainText('Sync failed')
  const saved = await pending(page)
  expect(JSON.parse(saved)).toHaveLength(1)
  await page.reload()
  await expect(page.getByRole('alert')).toContainText('Sync failed')
  expect(await pending(page)).toBe(saved)
  await mode(page, '')
  const send = page.waitForRequest(req => req.url().endsWith('/pickup'))
  await button(page, 'Sync now').click()
  expect((await send).headers()['idempotency-key']).toBe(JSON.parse(saved)[0].key)
  await expect(page.locator('article small')).toContainText('Picked up')
  expect(await pending(page)).toBe('[]')
})

test('conflict drops queued actions and leaves the server status intact', async ({ page }) => {
  await page.clock.setFixedTime(Date.parse(tasks[1]!.safe_until!) - 60000)
  await page.goto('/volunteer/tsk_02')
  await mode(page, 'conflict')
  await button(page, 'Confirm pickup').click()
  await expect(page.getByRole('alert')).toContainText('Task changed')
  await expect(page.locator('article small')).toContainText('Claimed')
  await expect(button(page, 'Confirm delivery')).toHaveCount(0)
  expect(await pending(page)).toBe('[]')
})

test('outreach requires an outcome and uses only the uploaded proof key after recovery', async ({ page }) => {
  await page.goto('/volunteer/tsk_03')
  await button(page, 'Confirm delivery').click()
  await expect(page.getByLabel('Outreach outcome')).toBeFocused()
  await page.getByLabel('Outreach outcome').selectOption('declined_helped')
  await page.getByLabel('Choose photo').setInputFiles({ name: 'bad.jpg', mimeType: 'image/jpeg', buffer: Buffer.from('invalid') })
  await expect(page.getByRole('alert')).toContainText('could not be opened')
  await expect(button(page, 'Confirm delivery')).toBeDisabled()
  await mode(page, 'upload-error')
  await page.getByLabel('Take photo').setInputFiles(photo)
  await button(page, 'Upload proof').click()
  await expect(page.getByRole('alert')).toContainText('Request failed')
  await mode(page, '')
  await button(page, 'Try again').click()
  await expect(page.getByText('Proof uploaded')).toBeVisible()
  const delivery = page.waitForRequest(r => r.url().endsWith('/deliver'))
  await button(page, 'Confirm delivery').click()
  expect((await delivery).postDataJSON()).toMatchObject({ outcome: 'declined_helped', proof_key: proof.key, version: 2 })
  await expect(page.locator('article small')).toContainText('Delivered')
  await expect(page.getByText('Declined shelter, received help')).toBeVisible()
})

test('declining an offer requires connectivity and returns to the available list without claiming', async ({ page, context }) => {
  await page.goto('/volunteer/tsk_01')
  await expect(button(page, 'Decline')).toBeEnabled()
  await context.setOffline(true)
  await expect(button(page, 'Decline')).toBeDisabled()
  await expect(button(page, 'Accept task')).toBeDisabled()
  await context.setOffline(false)
  await button(page, 'Decline').click()
  await expect(page.getByText('Decline recorded')).toBeVisible()
  await page.getByRole('link', { name: 'All my tasks' }).click()
  await page.getByLabel('Status').selectOption('available')
  await expect(page.getByText('No results available.')).toBeVisible()
})

test('delivery quantity validation and server kit conflict leave the task uncompleted', async ({ page }) => {
  await page.clock.setFixedTime(Date.parse(tasks[1]!.safe_until!) - 60000)
  await page.goto('/volunteer/tsk_02')
  await button(page, 'Confirm pickup').click()
  await page.getByLabel('Delivered quantity').fill('-1')
  await button(page, 'Confirm delivery').click()
  await expect(page.getByRole('alert')).toContainText('Check the quantity')
  await expect(page.locator('article small')).toContainText('Picked up')
  await page.goto('/volunteer/tsk_03')
  await mode(page, 'kit')
  await page.getByLabel('Outreach outcome').selectOption('declined_helped')
  await button(page, 'Confirm delivery').click()
  await expect(page.getByRole('alert')).toContainText('Van kit empty')
  await expect(page.locator('article small')).toContainText('Picked up')
  expect(await pending(page)).toBe('[]')
})

test('discard dialog cancels with Escape, restores focus, and only removes confirmed actions', async ({ page }) => {
  await page.clock.setFixedTime(Date.parse(tasks[1]!.safe_until!) - 60000)
  await page.goto('/volunteer/tsk_02')
  await mode(page, 'fail-pickup')
  await button(page, 'Confirm pickup').click()
  const opener = page.getByRole('button', { name: /Discard pending actions.*tsk_02/ })
  await opener.press('Enter')
  const dialog = page.getByRole('dialog', { name: /tsk_02/ })
  await expect(dialog).toBeVisible()
  await expect(button(page, 'Cancel')).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(opener).toBeFocused()
  expect(JSON.parse(await pending(page))).toHaveLength(1)
  await button(page, 'हिन्दी').click()
  await page.getByRole('button', { name: /लंबित कार्रवाई.*tsk_02/ }).press('Space')
  await expect(button(page, 'रद्द करें')).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(dialog.getByRole('button', { name: /लंबित कार्रवाई/ })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(dialog).toHaveCount(0)
  await expect(page.locator('aside')).toBeFocused()
  await expect.poll(() => pending(page)).toBe('[]')
})

test('meal pickup becomes unsafe only after safe-until, even on a stale screen', async ({ page }) => {
  const limit = Date.parse(tasks[1]!.safe_until!)
  await page.clock.setFixedTime(limit)
  await page.goto('/volunteer/tsk_02')
  await button(page, 'Confirm pickup').click()
  await expect(button(page, 'Confirm delivery')).toBeVisible()
  await page.clock.setFixedTime(limit + 1)
  await expect(page.getByRole('alert')).toHaveText("Food is no longer safe, don't deliver")
  await expect(button(page, 'Confirm delivery')).toHaveCount(0)
  await width(page)
})

for (const picked of [false, true]) {
  test('server expiry ' + (picked ? 'after' : 'before') + ' confirmed pickup', async ({ page }) => {
    await page.clock.setFixedTime(Date.parse(tasks[1]!.safe_until!) - 60000)
    await page.goto('/volunteer/tsk_02')
    if (picked) {
      await button(page, 'Confirm pickup').click()
      await expect(button(page, 'Confirm delivery')).toBeVisible()
      await page.getByLabel('Delivered quantity').fill('1')
    }
    await mode(page, 'expired')
    await button(page, picked ? 'Confirm delivery' : 'Confirm pickup').click()
    await expect(page.locator('article small')).toContainText('Expired')
    await expect(page.locator('.unsafe-meal')).toHaveCount(picked ? 1 : 0)
    await expect(button(page, 'Confirm delivery')).toHaveCount(0)
  })
}
