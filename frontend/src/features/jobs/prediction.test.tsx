import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { getCapabilities, type Model } from './data'
import { PredictionPage } from './prediction'

vi.mock('./data', async importActual => ({
  ...await importActual<typeof import('./data')>(),
  getCapabilities: vi.fn(),
}))

const model: Model = {
  id: '1', release_id: '1', version: '0.1.0', pool: 'historical', protocol: 'primary',
  source_protocol: 'cap10-tuned-20seed-v1', arm: 'augmented', seed: 42, status: 'AVAILABLE',
  available: true, reason: null, input_dim: 7, feature_columns: [],
  checkpoint_sha256: null, normalizer_sha256: null, cache_sha256: null, verified_inputs: 1,
}

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={client}><MemoryRouter><PredictionPage /></MemoryRouter></QueryClientProvider>)
}

describe('Checkpoint prediction controls', () => {
  it('disables model selection when no compatible worker has a heartbeat', async () => {
    vi.mocked(getCapabilities).mockResolvedValue({
      checkpoint_available: false, reason: 'WORKER_UNAVAILABLE', worker_status: 'UNAVAILABLE',
      live_prediction_available: false, models: [],
    })
    mount()
    expect(await screen.findByLabelText('Model')).toBeDisabled()
    expect(screen.getByText('Worker chưa có heartbeat tương thích.')).toBeVisible()
  })

  it('keeps the failed-parity baseline disabled', async () => {
    vi.mocked(getCapabilities).mockResolvedValue({
      checkpoint_available: true, reason: null, worker_status: 'READY', live_prediction_available: false,
      models: [model, { ...model, id: '2', arm: 'baseline', available: false, status: 'INCOMPATIBLE', reason: 'MODEL_PARITY_FAILED' }],
    })
    mount()
    expect(await screen.findByRole('option', { name: /Uni-Mol augmented/ })).toBeEnabled()
    expect(screen.getByRole('option', { name: /Prior \+ 2D baseline/ })).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'Tạo tác vụ' })).toBeNull()
  })
})
