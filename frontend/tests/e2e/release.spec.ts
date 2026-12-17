import { expect, test } from '@playwright/test'

test('M5 kiểm giao diện theo viewport và HTTP headers của bản phát hành', async ({ page }) => {
  const { RR_E2E_USER_EMAIL, RR_E2E_USER_PASSWORD } = process.env
  if (!RR_E2E_USER_EMAIL || !RR_E2E_USER_PASSWORD) throw new Error('Missing release test account')
  const login = await page.goto('/login')
  expect(login?.headers()['content-security-policy']).toContain("frame-ancestors 'none'")
  expect(login?.headers()['x-content-type-options']).toBe('nosniff')
  const email = page.getByLabel('Email', { exact: true })
  await expect(email).toBeVisible()
  await email.focus()
  await page.keyboard.press('Tab')
  await expect(page.getByLabel('Mật khẩu', { exact: true })).toBeFocused()
  await expect(page.locator(':focus-visible')).toHaveCount(1)
  await email.fill(RR_E2E_USER_EMAIL)
  await page.getByLabel('Mật khẩu', { exact: true }).fill(RR_E2E_USER_PASSWORD)
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Tổng quan', exact: true })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('link', { name: 'Dự đoán tiền chất' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Mở lịch sử' })).toHaveCount(0)
  for (const viewport of [{ width: 1366, height: 768 }, { width: 1024, height: 768 }, { width: 768, height: 1024 }, { width: 390, height: 844 }]) {
    await page.setViewportSize(viewport)
    await page.goto('/samples')
    await expect(page.getByRole('heading', { name: 'Khám phá mẫu', exact: true })).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(viewport.width)
  }
  await page.goto('/benchmark')
  await expect(page).toHaveURL(/\/samples$/)
  for (const retired of ['/research/checkpoint', '/history', '/ranking']) {
    await page.goto(retired)
    await expect(page.getByRole('heading', { name: 'Không tìm thấy trang' })).toBeVisible()
  }
  const manifest = await (await page.request.get('/api/openapi.json')).json()
  expect(manifest.info.version).toBe('1.0.0')
  expect((await page.request.get('/api/v1/auth/me')).headers()['cache-control']).toBe('no-store')
})
