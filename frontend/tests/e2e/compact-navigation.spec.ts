import { randomUUID } from 'node:crypto'
import { expect, test } from '@playwright/test'

test('Danh sách ứng viên mở ngay trong mẫu có dữ liệu Compact', async ({ page }) => {
  test.skip(process.env.RR_E2E_COMPACT !== '1', 'Cần archive và release Compact trong stack kiểm thử')
  const email = `compact-${randomUUID()}@example.com`
  const password = `Test ${randomUUID()}`
  const origin = process.env.PLAYWRIGHT_BASE_URL || 'http://localhost:5173'
  const signup = await page.request.post('/api/v1/auth/register', {
    headers: { Origin: origin }, data: { email, password, display_name: 'Kiểm thử Khám phá mẫu' },
  })
  expect(signup.status()).toBe(201)
  await page.goto('/samples')
  await page.getByLabel('Email', { exact: true }).fill(email)
  await page.getByLabel('Mật khẩu', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Khám phá mẫu', exact: true })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Ứng viên theo pool trong Compact' })).toHaveCount(0)
  await page.getByLabel('Mã phản ứng hoặc SMILES').fill('45033')
  await page.getByRole('button', { name: 'Tìm trong kho kết quả' }).click()
  await page.getByRole('link', { name: '#45033', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Thứ hạng đã lưu #45033' })).toBeVisible()
  await page.getByText('Danh sách ứng viên theo tập', { exact: true }).click()
  for (const pool of ['Tập lịch sử', 'AiZynthFinder bổ sung', 'Chỉ LocalRetro', 'Tập hợp nhất']) {
    await expect(page.getByRole('region', { name: 'Ứng viên ' + pool, exact: true })).toBeVisible()
  }
  await expect(page).toHaveURL(/\/samples\/45033$/)
  await page.getByLabel('Giá trị khởi tạo huấn luyện').selectOption('61')
  await expect(page.getByText(/Giao thức chính · Giá trị khởi tạo huấn luyện: 61/)).toBeVisible()
  await expect(page.getByText(/Hạng tham chiếu, giá trị khởi tạo 61/)).toHaveCount(4)
  await page.goto('/benchmark/reactions/45033')
  await expect(page).toHaveURL(/\/samples\/45033$/)
  await expect(page.getByRole('region', { name: 'Thứ hạng đã lưu #45033' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Dùng cấu trúc để dự đoán tiền chất' })).toBeVisible()
  await page.goto('/samples/45204')
  await expect(page.getByRole('region', { name: 'Thứ hạng đã lưu #45204' })).toBeVisible()
  await expect(page.getByText('Đang đọc danh sách ứng viên theo tập…')).toHaveCount(0)
  await expect(page.getByText('Danh sách ứng viên theo tập', { exact: true })).toHaveCount(0)
})
