import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '@/api/client'
import { getSummary } from './data'
import { MetricsPanel } from './metrics'

vi.mock('./data', async importOriginal => ({
  ...await importOriginal<typeof import('./data')>(),
  getSummary: vi.fn(),
}))

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })
  return render(<QueryClientProvider client={client}>
    <MetricsPanel filters={{ protocol_id: 'n2', cohort: 'full_test' }} metric="top1" method="crossed-product-seed-bootstrap" show="details" />
  </QueryClientProvider>)
}

describe('Benchmark summary states', () => {
  beforeEach(() => { vi.mocked(getSummary).mockReset() })

  it('shows progress while data is in flight', () => {
    vi.mocked(getSummary).mockReturnValue(new Promise(() => {}))
    renderPanel()
    expect(screen.getByRole('status')).toHaveTextContent('Đang tải dữ liệu')
  })

  it('displays a normalized error with retry', async () => {
    vi.mocked(getSummary).mockRejectedValue(new ApiError(503, 'UNAVAILABLE', 'Benchmark chưa sẵn sàng.'))
    renderPanel()
    expect(await screen.findByRole('alert')).toHaveTextContent('Benchmark chưa sẵn sàng.')
    expect(screen.getByRole('button', { name: 'Thử lại' })).toBeEnabled()
  })

  it('keeps an unsupported scope empty and disables its export', async () => {
    const emptyScope: Awaited<ReturnType<typeof getSummary>> = {
      release: { id: '1', name: 'Test', version: '0.1.0', doi: '', git_commit: '', manifest_sha256: '', status: 'PUBLISHED', counts: {}, published_at: null },
      protocol: { label: 'N2', code: 'n2', kind: 'SECONDARY', source_codes: [], seeds: [], reaction_detail: false },
      cohort: { label: 'Full test', definition: 'Official test', code: 'full_test', reactions: null },
      availability: 'NOT_AVAILABLE_FOR_FILTERS',
      metrics: [],
      seed: null,
      pool: null,
    }
    vi.mocked(getSummary).mockResolvedValue(emptyScope)
    renderPanel()
    expect(await screen.findByText('Không có dữ liệu với bộ lọc hiện tại.')).toBeVisible()
    expect(screen.queryByRole('link', { name: 'CSV' })).toBeNull()
    expect(vi.mocked(getSummary).mock.calls[0][0]).toMatchObject({ protocol_id: 'n2', cohort: 'full_test' })
  })
})
