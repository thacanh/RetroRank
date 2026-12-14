import { randomUUID } from 'node:crypto'
import { mkdir, readFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test, type Page } from '@playwright/test'

async function screenshot(page: Page, name: string) {
  const directory = process.env.RR_M2_SCREENSHOTS_DIR
  if (!directory) return
  await mkdir(directory, { recursive: true })
  await page.screenshot({ path: join(directory, name + '.png'), fullPage: /^0[2-5]/.test(name) })
}

async function login(page: Page, email: string, password: string) {
  await page.goto('/login')
  await page.getByLabel('Email', { exact: true }).fill(email)
  await page.getByLabel('Mật khẩu', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Tổng quan', exact: true })).toBeVisible()
}

test('USER đọc benchmark đã nhập, lọc, xem phản ứng, xuất kết quả và bị chặn khỏi registry', async ({ page }) => {
  const email = 'benchmark-' + randomUUID().slice(0, 12) + '@example.com'
  const password = 'Benchmark ' + randomUUID()
  const origin = process.env.PLAYWRIGHT_BASE_URL || 'http://localhost:5173'
  const registration = await page.request.post('/api/v1/auth/register', { headers: { Origin: origin }, data: { email, password, display_name: 'Nghiên cứu viên benchmark' } })
  expect(registration.status()).toBe(201)
  await login(page, email, password)
  await expect(page.getByText('4 tập ứng viên', { exact: true })).toBeVisible()
  await screenshot(page, '01-dashboard')
  await page.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('link', { name: 'Benchmark Explorer' }).click()
  await expect(page.getByRole('heading', { name: 'Benchmark Explorer' })).toBeVisible()
  await expect(page.getByText('3.814', { exact: true })).toBeVisible()
  await expect(page.locator('.js-plotly-plot').first()).toBeVisible()
  await screenshot(page, '02-overview')

  await page.getByRole('button', { name: 'So sánh pool' }).click()
  await expect(page.getByRole('heading', { name: 'Conditional ranking theo pool' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Số liệu benchmark' }).getByText('3.985', { exact: false }).first()).toBeVisible()
  await page.getByLabel('Cohort', { exact: true }).selectOption('full_test')
  await expect(page.getByRole('heading', { name: 'End-to-end theo pool' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Số liệu benchmark' }).getByText('5.004', { exact: false }).first()).toBeVisible()
  await expect(page.getByRole('img', { name: 'So sánh Top-1' }).locator('.js-plotly-plot')).toBeVisible()
  await screenshot(page, '03-pool-comparison')
  await page.getByLabel('Protocol', { exact: true }).selectOption('n3')
  await expect(page.getByRole('region', { name: 'Số liệu benchmark' }).getByText('Historical', { exact: true })).toHaveCount(0)
  await page.getByLabel('Protocol', { exact: true }).selectOption('primary')
  await page.getByRole('button', { name: 'Hiệu ứng' }).click()
  await expect(page.getByRole('heading', { name: 'Representation-assisted Increment' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Số liệu benchmark' }).getByText('0,67 pp', { exact: true })).toBeVisible()
  await expect(page.locator('.js-plotly-plot')).toBeVisible()
  await screenshot(page, '04-increment')

  await page.getByRole('button', { name: 'Transfer Analysis' }).click()
  await expect(page.getByRole('region', { name: 'Số liệu benchmark' }).getByText('-1,61 pp', { exact: true })).toBeVisible()
  await expect(page.locator('.js-plotly-plot')).toBeVisible()
  await screenshot(page, '05-transfer')
  await page.getByLabel('Protocol', { exact: true }).selectOption('n2')
  await expect(page.getByRole('heading', { name: 'Fixed-checkpoint cross-inference · N2' })).toBeVisible()

  await page.getByRole('button', { name: 'Reaction Explorer' }).click()
  const first = page.getByRole('region', { name: 'Danh sách phản ứng' }).getByRole('link').first()
  const before = await first.innerText()
  await page.getByRole('button', { name: 'Trang sau' }).click()
  await expect(first).not.toHaveText(before)
  await page.getByLabel('Mã phản ứng', { exact: true }).fill('45033')
  await page.getByRole('button', { name: 'Tìm phản ứng' }).click()
  await expect(page.getByRole('link', { name: '#45033', exact: true })).toBeVisible()
  await screenshot(page, '06-reaction-explorer')
  await page.getByRole('link', { name: '#45033', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Phản ứng #45033' })).toBeVisible()
  await expect(page.getByText('Reference ranks, seed 42: prior 1 · baseline 1 · augmented 1.').first()).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Provenance' })).toBeVisible()
  await screenshot(page, '06-reaction-detail')
  await page.getByRole('link', { name: 'Reaction Explorer', exact: true }).click()
  await page.getByRole('button', { name: 'Detailed Results' }).click()
  await expect(page.getByRole('heading', { name: 'Detailed Results' })).toBeVisible()
  const file = page.waitForEvent('download')
  await page.getByRole('link', { name: 'CSV', exact: true }).click()
  const download = await file
  expect(download.suggestedFilename()).toMatch(/retrorank-0.1.0-primary-own_covered.csv/)
  const content = await readFile((await download.path())!, 'utf8')
  expect(content).toContain('cohort_definition')
  expect(content).toContain('FROZEN_ARTIFACT')
  await screenshot(page, '07-detailed-results')

  await page.goto('/admin/artifacts')
  await expect(page.getByRole('heading', { name: 'Bạn không có quyền truy cập' })).toBeVisible()
  expect((await page.request.get('/api/v1/admin/artifacts')).status()).toBe(403)
})

test('ADMIN xem manifest, SHA-256 và lịch sử import thật', async ({ page }) => {
  const { RR_E2E_ADMIN_EMAIL, RR_E2E_ADMIN_PASSWORD } = process.env
  if (!RR_E2E_ADMIN_EMAIL || !RR_E2E_ADMIN_PASSWORD) throw new Error('Missing isolated test administrator')
  await login(page, RR_E2E_ADMIN_EMAIL, RR_E2E_ADMIN_PASSWORD)
  await page.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('link', { name: 'Artifact Registry' }).click()
  await expect(page.getByRole('heading', { name: 'Artifact Registry' })).toBeVisible()
  const artifact = page.getByRole('row').filter({ has: page.getByRole('cell', { name: /^code\.zip/ }) })
  await expect(artifact.getByText('Đã xác minh')).toBeVisible()
  await artifact.getByText('SHA-256 và nguồn').click()
  await expect(artifact.getByText('a3248419d3cf0a20754ad5404a82d8fa7df938c8fe11f6511594ca9d3b4b31d3').first()).toBeVisible()
  await expect(page.getByRole('region', { name: 'Lịch sử nhập' }).getByText('Đã công bố')).toBeVisible()
  await screenshot(page, '08-artifact-registry')
})
