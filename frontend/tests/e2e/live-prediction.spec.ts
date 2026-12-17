import { randomUUID } from 'node:crypto'
import { expect, test } from '@playwright/test'

test('Dự đoán tiền chất phân biệt kết quả đã lưu với kết quả trực tiếp', async ({ page }) => {
  test.skip(process.env.RR_E2E_LIVE_MODEL !== '1', 'Cần runtime AiZynthFinder trong stack kiểm thử')
  const email = `live-${randomUUID()}@example.com`
  const password = `Test ${randomUUID()}`
  const origin = process.env.PLAYWRIGHT_BASE_URL || 'http://localhost:5173'
  const signup = await page.request.post('/api/v1/auth/register', {
    headers: { Origin: origin }, data: { email, password, display_name: 'Kiểm thử dự đoán tiền chất' },
  })
  expect(signup.status()).toBe(201)
  await page.goto('/live-prediction')
  await page.getByLabel('Email', { exact: true }).fill(email)
  await page.getByLabel('Mật khẩu', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Đăng nhập' }).click()
  await expect(page.getByRole('heading', { name: 'Dự đoán tiền chất', exact: true })).toBeVisible()

  await page.getByLabel('Tên thông dụng hoặc IUPAC').fill('ethyl ethanoate')
  await page.getByRole('button', { name: 'Tìm cấu trúc' }).click()
  await page.getByRole('group', { name: 'Cấu trúc tìm thấy' }).getByRole('button', { name: 'ethyl acetate' }).click()
  await page.getByRole('button', { name: 'Dự đoán tiền chất' }).click()
  await expect(page.getByText('Dự đoán trực tiếp · AiZynthFinder USPTO')).toBeVisible()
  await expect(page.getByRole('img', { name: 'Cấu trúc Ethanol' })).toBeVisible()
  await expect(page.getByRole('img', { name: 'Cấu trúc Anhydrit axetic' })).toBeVisible()

  const liveTable = page.getByRole('region', { name: 'Ứng viên từ AiZynthFinder' })
  await liveTable.getByRole('button', { name: 'Xem ứng viên 2' }).click()
  await expect(page.getByRole('img', { name: 'Cấu trúc Vinyl acetate' })).toBeVisible()

  await page.getByRole('button', { name: 'Vẽ cấu trúc' }).click()
  const canvas = page.locator('.structure-canvas svg')
  await canvas.click({ position: { x: 60, y: 70 } })
  await page.getByLabel('Nguyên tử', { exact: true }).selectOption('O')
  await canvas.click({ position: { x: 120, y: 70 } })
  await page.getByRole('button', { name: 'Dùng bản vẽ' }).click()
  await expect(page.getByRole('img', { name: 'Cấu trúc Sản phẩm đã vẽ' })).toBeVisible()
  await page.getByRole('button', { name: 'Dự đoán tiền chất' }).click()
  await expect(page.getByText('Dự đoán trực tiếp · AiZynthFinder USPTO')).toBeVisible()

  await page.getByRole('button', { name: 'Xóa bản vẽ' }).click()
  await page.getByLabel('Nguyên tử', { exact: true }).selectOption('C')
  for (const position of [{ x: 65, y: 65 }, { x: 130, y: 65 }, { x: 130, y: 125 }, { x: 65, y: 125 }]) {
    await canvas.click({ position })
  }
  await page.getByRole('button', { name: 'Nguyên tử C 1', exact: true }).click()
  await page.getByRole('button', { name: 'Dùng bản vẽ' }).click()
  await page.getByRole('button', { name: 'Dự đoán tiền chất' }).click()
  await expect(page.getByText('Dự đoán trực tiếp · AiZynthFinder USPTO')).toBeVisible()
  await expect(page.getByRole('img', { name: 'Cấu trúc Cyclobutanol' })).toBeVisible()

  await page.getByRole('button', { name: 'SMILES', exact: true }).click()
  await page.getByLabel('SMILES của sản phẩm').fill('CC(C)Cc1ccc(C(C)C(=O)O)cc1')
  await page.getByRole('button', { name: 'Kiểm tra cấu trúc' }).click()
  await page.getByRole('button', { name: 'Dự đoán tiền chất' }).click()
  await expect(page.getByText('Dự đoán trực tiếp · AiZynthFinder USPTO')).toBeVisible()
  await expect(liveTable.getByRole('row')).toHaveCount(11)
  await expect(page.getByRole('img', { name: 'Cấu trúc Tiền chất 1' })).toBeVisible()

  await page.getByLabel('SMILES của sản phẩm').fill('[He]')
  await page.getByRole('button', { name: 'Kiểm tra cấu trúc' }).click()
  await page.getByRole('button', { name: 'Dự đoán tiền chất' }).click()
  await expect(page.getByRole('heading', { name: 'Không tìm thấy phương án tiền chất', exact: true })).toBeVisible()

  const archivedSmiles = process.env.RR_QA_PAPER_SMILES
  if (archivedSmiles) {
    await page.getByLabel('SMILES của sản phẩm').fill(archivedSmiles)
    await page.getByRole('button', { name: 'Kiểm tra cấu trúc' }).click()
    await page.getByRole('button', { name: 'Dự đoán tiền chất' }).click()
    await expect(page.getByRole('heading', { name: 'Mẫu đã có', exact: true })).toBeVisible()
    const table = page.getByRole('region', { name: 'Thứ hạng đã lưu #45204' })
    await expect(table.getByRole('columnheader', { name: 'Hạng cơ sở', exact: true })).toBeVisible()
    await expect(table.getByRole('columnheader', { name: 'Hạng Uni-Mol', exact: true })).toBeVisible()
    await expect(table.getByRole('row')).toHaveCount(5)
    const multiComponent = table.getByRole('row').filter({ has: page.locator('code').filter({ hasText: /\./ }) }).first()
    await multiComponent.getByRole('button', { name: /Xem ứng viên/ }).click()
    await expect(page.getByRole('img', { name: /^Cấu trúc Phương án tiền chất / })).toBeVisible()
    await expect(page.getByText('Dự đoán trực tiếp · AiZynthFinder USPTO')).toHaveCount(0)
    await page.getByRole('link', { name: 'Mở mẫu và chọn giá trị khởi tạo' }).click()
    await page.getByLabel('Giá trị khởi tạo huấn luyện').selectOption('61')
    await expect(page.getByText(/Giao thức chính · Giá trị khởi tạo huấn luyện: 61/)).toBeVisible()
    await page.getByRole('link', { name: 'Khám phá mẫu', exact: true }).first().click()
    await expect(page.getByRole('link', { name: 'Thống kê Benchmark', exact: true })).toHaveCount(0)
    await page.getByLabel('Mã phản ứng hoặc SMILES').fill('45204')
    await page.getByRole('button', { name: 'Tìm trong kho kết quả' }).click()
    await expect(page.getByRole('link', { name: '#45204', exact: true })).toBeVisible()
    await page.getByLabel('Mã phản ứng hoặc SMILES').fill('[He]')
    await page.getByRole('button', { name: 'Tìm trong kho kết quả' }).click()
    await page.getByRole('link', { name: 'Mở Dự đoán tiền chất' }).click()
    await expect(page.getByLabel('SMILES của sản phẩm')).toHaveValue('[He]')
  }
  expect((await (await page.request.get('/api/v1/jobs')).json()).items).toHaveLength(0)
})
