import { randomUUID } from 'node:crypto'
import { mkdir, readFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test, type Page } from '@playwright/test'

async function capture(page: Page, name: string, fullPage = false) {
  const folder = process.env.RR_M3_SCREENSHOTS_DIR
  if (!folder) return
  await mkdir(folder, { recursive: true })
  await page.screenshot({ path: join(folder, name + '.png'), fullPage })
}

async function login(page: Page, email: string, password: string) {
  await page.goto('/login')
  await page.getByLabel('Email', { exact: true }).fill(email)
  await page.getByLabel('Mật khẩu', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Tổng quan', exact: true })).toBeVisible()
}

async function account(page: Page, name: string) {
  const email = 'checkpoint-' + randomUUID().slice(0, 12) + '@example.com'
  const password = 'Verified ' + randomUUID()
  const origin = process.env.PLAYWRIGHT_BASE_URL || 'http://localhost:5173'
  const response = await page.request.post('/api/v1/auth/register', {
    headers: { Origin: origin }, data: { email, password, display_name: name },
  })
  expect(response.status()).toBe(201)
  await login(page, email, password)
}

test('Checkpoint thật chạy qua worker, reload history, export và cách ly tài khoản', async ({ page, browser }) => {
  await account(page, 'Nghiên cứu viên checkpoint')
  await page.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('link', { name: 'Checkpoint Inference' }).click()
  await expect(page.getByRole('heading', { name: 'Checkpoint Inference' })).toBeVisible()
  const model = page.getByLabel('Model', { exact: true })
  await expect(model).toBeEnabled()
  await expect(model.getByRole('option', { name: /2D baseline.*seed 42.*Chưa đạt đối chiếu/ })).toBeDisabled()
  await capture(page, '01-checkpoint-inference')
  await model.selectOption({ label: 'Uni-Mol augmented · historical · seed 42 · Sẵn sàng' })
  await page.getByLabel('Mã phản ứng', { exact: true }).fill('45033')
  await page.getByRole('button', { name: 'Tìm phản ứng' }).click()
  await page.getByLabel('Đầu vào đã xác minh').selectOption({ label: '#45033 · 9 ứng viên' })
  await capture(page, '02-model-selection')
  await page.getByRole('button', { name: 'Tạo tác vụ' }).click()
  await expect(page).toHaveURL(/\/jobs\/[a-z0-9-]+$/)
  const jobUrl = new URL(page.url()).pathname
  await expect(page.getByRole('heading', { name: 'Tác vụ phản ứng #45033' })).toBeVisible()
  const queued = page.locator('.rr-panel-title').getByText('Đang chờ', { exact: true })
  if (await queued.isVisible()) await capture(page, '03-queued-job')
  const running = page.locator('.rr-panel-title').getByText('Đang chạy', { exact: true })
  if (await running.isVisible()) await capture(page, '04-running-job')
  await expect(page.getByRole('heading', { name: 'Ranking Analysis', exact: true })).toBeVisible({ timeout: 20_000 })
  await expect(page.getByRole('region', { name: 'Ranking augmented' }).getByRole('row')).toHaveCount(10)
  await expect(page.getByRole('columnheader', { name: 'Raw model score' })).toBeVisible()
  await capture(page, '05-completed-job')
  await page.getByText('Model provenance', { exact: true }).click()
  await expect(page.getByText('a370bee3b71310d2259be96a210dfcf1819768d3f97764ba721affa91fb56308')).toBeVisible()
  await capture(page, '06-ranking-analysis', true)
  const waiting = page.waitForEvent('download')
  await page.getByRole('link', { name: 'CSV', exact: true }).click()
  const download = await waiting
  const exported = await readFile((await download.path())!, 'utf8')
  expect(exported).toContain('CHECKPOINT_INFERENCE')
  expect(exported).toContain('raw_model_score')
  await page.getByRole('link', { name: 'Lịch sử dự đoán', exact: true }).last().click()
  await expect(page.getByRole('region', { name: 'Tác vụ cá nhân' }).getByRole('link')).toHaveCount(1)
  await page.reload()
  await page.getByRole('region', { name: 'Tác vụ cá nhân' }).getByRole('link').click()
  await expect(page.getByRole('heading', { name: 'Ranking Analysis' })).toBeVisible()
  await page.goto('/history')
  await expect(page.getByRole('region', { name: 'Tác vụ cá nhân' })).toBeVisible()
  await capture(page, '07-prediction-history')

  const other = await browser.newContext()
  try {
    const stranger = await other.newPage()
    await account(stranger, 'Tài khoản kiểm soát truy cập')
    for (const resource of ['', '/results', '/events', '/export']) {
      expect((await stranger.request.get('/api/v1' + jobUrl + resource)).status()).toBe(404)
    }
    await stranger.goto('/admin/workers')
    await expect(stranger.getByRole('heading', { name: 'Bạn không có quyền truy cập' })).toBeVisible()
  } finally {
    await other.close()
  }
})

test('ADMIN quan sát model, heartbeat và hàng đợi đã giảm thông tin riêng tư', async ({ page }) => {
  const { RR_E2E_ADMIN_EMAIL, RR_E2E_ADMIN_PASSWORD } = process.env
  if (!RR_E2E_ADMIN_EMAIL || !RR_E2E_ADMIN_PASSWORD) throw new Error('Missing isolated test administrator')
  await login(page, RR_E2E_ADMIN_EMAIL, RR_E2E_ADMIN_PASSWORD)
  await page.goto('/admin/models')
  await expect(page.getByRole('heading', { name: 'Model Registry' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Danh mục model' }).getByText('Chưa đạt đối chiếu')).toBeVisible()
  await capture(page, '08-model-registry')
  await page.goto('/admin/workers')
  await expect(page.getByRole('heading', { name: 'Worker Monitoring' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Danh sách worker' }).getByText('Đang chờ việc').first()).toBeVisible()
  await capture(page, '09-worker-monitoring')
  await page.goto('/admin/jobs')
  await expect(page.getByRole('heading', { name: 'Job Monitoring' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Tác vụ vận hành' }).getByText('Hoàn thành').first()).toBeVisible()
  await capture(page, '10-job-monitoring')
})

test('xác nhận hủy khi worker tạm dừng', async ({ page }) => {
  await account(page, 'Kiểm thử hủy tác vụ')
  await page.goto('/prediction')
  await page.getByLabel('Model', { exact: true }).selectOption({ label: 'Uni-Mol augmented · historical · seed 42 · Sẵn sàng' })
  await page.getByLabel('Mã phản ứng', { exact: true }).fill('45092')
  await page.getByRole('button', { name: 'Tìm phản ứng' }).click()
  await expect(page.getByText('Không có đầu vào tương thích với bộ lọc.')).toBeVisible()
  await page.getByLabel('Mã phản ứng', { exact: true }).fill('45033')
  await page.getByRole('button', { name: 'Tìm phản ứng' }).click()
  await page.getByLabel('Đầu vào đã xác minh').selectOption({ label: '#45033 · 9 ứng viên' })
  await page.getByRole('button', { name: 'Tạo tác vụ' }).click()
  await expect(page.getByRole('button', { name: 'Hủy tác vụ' })).toBeVisible()
  await page.getByRole('button', { name: 'Hủy tác vụ' }).click()
  await page.getByRole('button', { name: 'Xác nhận', exact: true }).click()
  await expect(page.locator('.rr-panel-title').getByText('Đã hủy', { exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Ranking Analysis' })).toHaveCount(0)
  await capture(page, '11-cancelled-job')
})
