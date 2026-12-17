import { randomUUID } from 'node:crypto'
import { mkdir } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test, type Page } from '@playwright/test'

const oldPassword = 'Legacy ' + randomUUID()
const newPassword = 'Changed ' + randomUUID()

async function screenshot(page: Page, name: string) {
  const directory = process.env.RR_SCREENSHOTS_DIR
  if (!directory) return
  await mkdir(directory, { recursive: true })
  await page.screenshot({ path: join(directory, name + '.png'), fullPage: true })
}

async function login(page: Page, email: string, password: string) {
  await page.getByLabel('Email', { exact: true }).fill(email)
  await page.getByLabel('Mật khẩu', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click()
}

test('đăng ký, lưu hồ sơ và đổi mật khẩu, khóa/mở khóa bởi ADMIN và audit', async ({ page, browser }) => {
  const adminEmail = process.env.RR_E2E_ADMIN_EMAIL
  const adminPassword = process.env.RR_E2E_ADMIN_PASSWORD
  if (!adminEmail || !adminPassword) throw new Error('Missing isolated test administrator credentials')
  const email = 'browser-' + randomUUID().slice(0, 12) + '@example.com'
  const displayName = 'Người dùng kiểm thử'
  const updatedName = 'Nghiên cứu viên kiểm thử'

  await page.goto('/login')
  await expect(page.getByRole('heading', { name: 'Đăng nhập', exact: true })).toBeVisible()
  await screenshot(page, '01-login')
  await page.getByRole('link', { name: 'Đăng ký' }).click()
  await expect(page.getByRole('heading', { name: 'Đăng ký', exact: true })).toBeVisible()
  await screenshot(page, '02-registration')
  await page.getByLabel('Tên hiển thị').fill(displayName)
  await page.getByLabel('Email', { exact: true }).fill(email)
  await page.getByLabel('Mật khẩu', { exact: true }).fill(oldPassword)
  await page.getByRole('button', { name: 'Tạo tài khoản' }).click()
  await expect(page).toHaveURL(/\/login$/)
  await login(page, email, oldPassword)
  await expect(page.getByRole('heading', { name: 'Tổng quan', exact: true })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Tổng quan', exact: true })).toBeVisible()
  await expect(page.getByText('Sẵn sàng', { exact: true })).toBeVisible()
  await screenshot(page, '03-user-dashboard')

  await page.setViewportSize({ width: 414, height: 896 })
  await page.getByRole('button', { name: 'Mở điều hướng' }).click()
  await expect(page.getByRole('navigation', { name: 'Điều hướng chính' })).toBeVisible()
  await page.getByRole('button', { name: 'Đóng điều hướng' }).click()
  await screenshot(page, '09-mobile-dashboard')
  await page.setViewportSize({ width: 1440, height: 960 })

  await page.getByRole('link', { name: 'Tài khoản', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Hồ sơ cá nhân' })).toBeVisible()
  await page.getByLabel('Tên hiển thị').fill(updatedName)
  await page.getByRole('button', { name: 'Lưu thay đổi' }).click()
  await expect(page.getByText('Đã cập nhật hồ sơ.')).toBeVisible()
  await screenshot(page, '04-account-profile')
  await page.getByRole('link', { name: 'Đổi mật khẩu', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Đổi mật khẩu' })).toBeVisible()
  await screenshot(page, '05-change-password')
  await page.getByLabel('Mật khẩu hiện tại').fill(oldPassword)
  await page.getByLabel('Mật khẩu mới', { exact: true }).fill(newPassword)
  await page.getByRole('button', { name: 'Lưu mật khẩu mới' }).click()
  await expect(page).toHaveURL(/\/login$/)
  await expect(page.getByText('Đã đổi mật khẩu. Hãy đăng nhập lại.')).toBeVisible()
  await login(page, email, oldPassword)
  await expect(page.getByRole('alert')).toContainText('Email hoặc mật khẩu không hợp lệ.')
  await login(page, email, newPassword)
  await expect(page.getByRole('heading', { name: 'Tổng quan', exact: true })).toBeVisible()
  await page.getByLabel('Trình đơn tài khoản').click()
  await page.getByRole('button', { name: 'Đăng xuất', exact: true }).click()
  await expect(page).toHaveURL(/\/login$/)
  await login(page, email, newPassword)
  await expect(page.getByRole('heading', { name: 'Tổng quan', exact: true })).toBeVisible()
  await page.goto('/admin/users')
  await expect(page.getByRole('heading', { name: 'Bạn không có quyền truy cập' })).toBeVisible()

  const adminContext = await browser.newContext({ viewport: { width: 1440, height: 960 } })
  const admin = await adminContext.newPage()
  try {
    await admin.goto('/login')
    await login(admin, adminEmail, adminPassword)
    await admin.getByRole('link', { name: 'Tổng quan quản trị' }).click()
    await expect(admin.getByRole('heading', { name: 'Tổng quan quản trị', exact: true })).toBeVisible()
    await expect(admin.getByRole('heading', { name: 'Cơ sở dữ liệu', exact: true })).toBeVisible()
    await expect(admin.getByText('Sẵn sàng', { exact: true })).toBeVisible()
    await screenshot(admin, '06-admin-dashboard')
    await admin.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('link', { name: 'Quản lý người dùng' }).click()
    await admin.getByLabel('Tìm tài khoản').fill(email)
    await admin.getByRole('button', { name: 'Tìm kiếm' }).click()
    await expect(admin.getByRole('link', { name: updatedName, exact: true })).toBeVisible()
    await screenshot(admin, '07-user-management')
    await admin.getByRole('link', { name: updatedName, exact: true }).click()
    await admin.getByRole('button', { name: 'Khóa tài khoản', exact: true }).click()
    await admin.getByLabel('Lý do').selectOption('SECURITY')
    await admin.getByRole('button', { name: 'Xác nhận', exact: true }).click()
    await expect(admin.getByText('Đã khóa', { exact: true })).toBeVisible()
    await page.goto('/')
    await expect(page).toHaveURL(/\/login/)
    await login(page, email, newPassword)
    await expect(page.getByRole('alert')).toContainText('Email hoặc mật khẩu không hợp lệ.')
    await admin.getByRole('button', { name: 'Mở khóa tài khoản', exact: true }).click()
    await admin.getByLabel('Lý do').selectOption('ACCOUNT_REVIEW')
    await admin.getByRole('button', { name: 'Xác nhận', exact: true }).click()
    await expect(admin.getByText('Đang hoạt động', { exact: true })).toBeVisible()
    await login(page, email, newPassword)
    await expect(page.getByRole('heading', { name: 'Tổng quan', exact: true })).toBeVisible()
    await admin.getByRole('link', { name: 'Nhật ký kiểm toán' }).click()
    await expect(admin.getByRole('cell', { name: /^Khóa tài khoản/ }).first()).toBeVisible()
    await expect(admin.getByRole('cell', { name: /^Mở khóa tài khoản/ }).first()).toBeVisible()
    await screenshot(admin, '08-audit-log')
  } finally {
    await adminContext.close()
  }
})

test('frontend reports missing routes and exposes no browser token storage', async ({ page }) => {
  await page.goto('/unknown-page')
  await expect(page.getByRole('heading', { name: 'Không tìm thấy trang' })).toBeVisible()
  await expect.poll(() => page.evaluate(() => [localStorage.length, sessionStorage.length])).toEqual([0, 0])
})
