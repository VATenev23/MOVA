import { expect, test, type Page } from '@playwright/test'

// The account comes from the environment, never from the repository:
//   $env:E2E_EMAIL = "e2e@mova.test"; $env:E2E_PASSWORD = "..."
const EMAIL = process.env.E2E_EMAIL ?? ''
const PASSWORD = process.env.E2E_PASSWORD ?? ''

test.skip(!EMAIL || !PASSWORD, 'E2E_EMAIL and E2E_PASSWORD are not set')

async function logIn(page: Page, password = PASSWORD) {
  await page.goto('/')
  await page.getByLabel('Имейл').fill(EMAIL)
  await page.getByLabel('Парола').fill(password)
  await page.getByRole('button', { name: 'Влез' }).click()
}

test('a wrong password is refused without saying which part was wrong', async ({ page }) => {
  await logIn(page, `${PASSWORD}-wrong`)
  await expect(page.getByRole('alert')).not.toBeEmpty()
  await expect(page.getByRole('button', { name: 'Пусни' })).toHaveCount(0)
})

test('log in → pick an intervention → run → compare → share read-only → revoke', async ({ page, browser }) => {
  await logIn(page)
  const run = page.locator('.run')
  await expect(run.getByRole('button', { name: 'Пусни' })).toBeEnabled()

  // Pick C4 (the second turn lane) and run A, B and C on the workers.
  const select = run.getByLabel('Намеса към затварянето')
  const c4 = await select.locator('option', { hasText: 'C4' }).first().getAttribute('value')
  await select.selectOption(c4!)
  await run.getByRole('button', { name: 'Пусни' }).click()
  await expect(run.locator('.panel-aside')).toHaveText(/\d от 3/)

  // Wait for every job. A failed job must not quietly turn into numbers.
  await expect(run.locator('.panel-aside')).toHaveText('3 от 3', { timeout: 4 * 60_000 })
  await expect(run.locator('.run-error')).toHaveCount(0)
  await expect(run.locator('.run-job')).toHaveCount(3)
  for (const job of await run.locator('.run-job-status').all()) await expect(job).toHaveText(/^готово/) // followed by " · <worker>"

  // The comparison from the database: C, judged against the closure B.
  await expect(page.locator('.source-note')).toContainText('C: C4')
  await expect(page.getByRole('button', { name: /C\s*Вариант/ })).toHaveAttribute('aria-pressed', 'true')
  const panel = (title: string) =>
    page.locator('.panel').filter({ has: page.getByRole('heading', { name: title, exact: true }) })
  await expect(panel('Средно време')).toContainText('B')
  await expect(panel('Проверка за качество')).toBeVisible()

  // Share it: a guest with no login sees the same run, read-only.
  await page.getByRole('button', { name: 'Създай линк само за четене' }).click()
  const link = await page.locator('.share-field input').inputValue()
  expect(link).toMatch(/\/shared\/[A-Za-z0-9_-]{20,}$/)

  const guestContext = await browser.newContext()
  const guest = await guestContext.newPage()
  await guest.goto(link)
  await expect(guest.locator('.source-note')).toContainText('само за четене')
  await expect(guest.locator('.source-note')).toContainText('C: C4')
  await expect(guest.locator('.run')).toHaveCount(0) // no "Нов вариант" for a guest
  await expect(guest.getByRole('button', { name: 'Изход' })).toHaveCount(0)

  // Revoke: the same link stops working at once.
  await page.getByRole('button', { name: 'Спри линковете' }).click()
  await expect(page.locator('.share [role=status]')).toContainText('вече не работят')
  await guest.reload()
  await expect(guest.locator('.error')).toContainText('линкът не съществува, изтекъл е или е спрян')
  await guestContext.close()
})

test('with buses: tick С автобуси → run → the Градски транспорт panel shows both lines with every bus arrived', async ({
  page,
}) => {
  await logIn(page)
  const run = page.locator('.run')
  await expect(run.getByRole('button', { name: 'Пусни' })).toBeEnabled()

  // The checkbox only exists when the API says the region has bus data.
  const busBox = run.getByLabel('С автобуси (линии 9 и Б12)')
  test.skip((await busBox.count()) === 0, 'the stack has no transit data yet (no "С автобуси" option)')

  // Keep the default intervention („Само затварянето“), add the buses and run.
  await busBox.check()
  await run.getByRole('button', { name: 'Пусни' }).click()

  // Wait for every job (A, B, C — or A, B only). A failed job must not quietly turn into numbers.
  await expect(run.locator('.panel-aside')).toHaveText(/^(\d) от \1$/, { timeout: 4 * 60_000 })
  await expect(run.locator('.run-error')).toHaveCount(0)
  for (const job of await run.locator('.run-job-status').all()) await expect(job).toHaveText(/^готово/) // followed by " · <worker>"

  const transit = page
    .locator('.panel')
    .filter({ has: page.getByRole('heading', { name: 'Градски транспорт', exact: true }) })

  // Both lines are listed.
  const lines = transit.locator('.transit-line')
  expect(await lines.count()).toBeGreaterThanOrEqual(2)
  const badges = (await transit.locator('.transit-badge').allTextContents()).map((text) => text.trim())
  expect(badges).toContain('9')
  expect(badges).toContain('Б12')

  // Every bus arrived: "N от N пристигнаха" on each line (arrived = expected).
  for (const line of await lines.all()) {
    const buses = line.locator('dt', { hasText: 'Автобуси' }).locator('xpath=following-sibling::dd[1]')
    await expect(buses).toHaveText(/^(\d+) от \1 пристигнаха/)
  }

  await expect(transit).toContainText('Източник: „Бургасбус“ ЕООД / Община Бургас')

  // The map has the bus layer.
  await expect(page.locator('.bus-badge').first()).toBeVisible()
})
