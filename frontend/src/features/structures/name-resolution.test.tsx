import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ApiError, api } from '@/api/client'
import { canonicalizeMolecule } from '@/components/molecule'
import { PrecursorPredictionPage } from './page'

vi.mock('@/api/client', async importOriginal => ({
  ...await importOriginal<typeof import('@/api/client')>(),
  api: { GET: vi.fn(), POST: vi.fn() },
}))

vi.mock('@/components/molecule', () => ({
  canonicalizeDrawing: vi.fn(),
  canonicalizeMolecule: vi.fn(async (smiles: string) => smiles),
  Molecule: ({ label }: { label: string }) => <figure aria-label={label} />,
}))

const post = vi.mocked(api.POST)
const canonicalize = vi.mocked(canonicalizeMolecule)

function findName(name: string) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } })
  render(<QueryClientProvider client={client}><MemoryRouter>
    <PrecursorPredictionPage />
  </MemoryRouter></QueryClientProvider>)
  fireEvent.change(screen.getByLabelText('Tên thông dụng hoặc IUPAC'), { target: { value: name } })
  fireEvent.click(screen.getByRole('button', { name: 'Tìm cấu trúc' }))
}

beforeEach(() => { post.mockReset(); canonicalize.mockClear() })
afterEach(cleanup)

it('waits for an explicit selection when the resolver returns multiple matches', async () => {
  post.mockResolvedValue({ response: new Response(), data: [
    { name: '1-Butanol', smiles: 'CCCCO', cid: 263, source: 'PUBCHEM' },
    { name: '2-Butanol', smiles: 'CCC(C)O', cid: 6568, source: 'PUBCHEM' },
  ] })
  findName('test butanol isomers')

  const results = await screen.findByRole('group', { name: 'Cấu trúc tìm thấy' })
  expect(within(results).getAllByRole('button')).toHaveLength(2)
  expect(screen.queryByRole('button', { name: 'Dự đoán tiền chất' })).not.toBeInTheDocument()
  expect(canonicalize).not.toHaveBeenCalled()

  fireEvent.click(within(results).getByRole('button', { name: '2-Butanol · CID 6568' }))
  expect(await screen.findByRole('figure', { name: '2-Butanol' })).toBeInTheDocument()
  expect(canonicalize).toHaveBeenCalledExactlyOnceWith('CCC(C)O')
  expect(post).toHaveBeenCalledExactlyOnceWith('/api/v1/structures/resolve', {
    body: { name: 'test butanol isomers' },
  })
})

it('shows an empty state for an unknown name', async () => {
  post.mockResolvedValue({ response: new Response(), data: [] })
  findName('nonexistent fixture name')

  expect(await screen.findByText(/Không tìm thấy tên chất/)).toBeInTheDocument()
  expect(screen.queryByRole('group', { name: 'Cấu trúc tìm thấy' })).not.toBeInTheDocument()
})

it('shows the resolver error when PubChem does not respond', async () => {
  post.mockRejectedValue(new ApiError(503, 'NAME_LOOKUP_UNAVAILABLE', 'PubChem chưa phản hồi. Thử lại sau.'))
  findName('butan-1-ol')

  expect(await screen.findByRole('alert')).toHaveTextContent('PubChem')
  expect(screen.queryByRole('button', { name: 'Dự đoán tiền chất' })).not.toBeInTheDocument()
})

it('renders baseline and Uni-Mol rerank ranks, scores, shifts, and sorting for live predictions', async () => {
  post
    .mockResolvedValueOnce({
      response: new Response(),
      data: [{ name: 'Ethyl acetate', smiles: 'CCOC(C)=O', source: 'LOCAL_CATALOG' }],
    })
    .mockResolvedValueOnce({
      response: new Response(),
      data: {
        source: 'LIVE_MODEL',
        archive_status: 'AVAILABLE',
        model_sha256: 'a'.repeat(64),
        rerank_bundle: 'historical-primary-42',
        rerank_seed: 42,
        rerank_version: 'historical-primary-42/unimol-v1-no-h/rerank-v1',
        baseline_checkpoint_sha256: 'b'.repeat(64),
        augmented_checkpoint_sha256: 'c'.repeat(64),
        rerank_ms: 52.4,
        live_candidates: [
          {
            generator_rank: 1,
            policy_score: 0.42,
            baseline_rank: 2,
            baseline_score: -3.5,
            augmented_rank: 2,
            augmented_score: -0.4,
            precursors: [
              { name: 'Anhydrit axetic', smiles: 'CC(=O)OC(C)=O' },
              { name: 'Ethanol', smiles: 'CCO' },
            ],
          },
          {
            generator_rank: 2,
            policy_score: 0.31,
            baseline_rank: 1,
            baseline_score: -1.8,
            augmented_rank: 1,
            augmented_score: 0.25,
            precursors: [
              { name: 'Axit axetic', smiles: 'CC(=O)O' },
              { name: 'Ethanol', smiles: 'CCO' },
            ],
          },
        ],
      },
    })

  findName('ethyl acetate')
  const matches = await screen.findByRole('group', { name: 'Cấu trúc tìm thấy' })
  fireEvent.click(within(matches).getByRole('button', { name: 'Ethyl acetate' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Dự đoán tiền chất' }))

  const table = await screen.findByRole('region', { name: 'Ứng viên từ AiZynthFinder' })
  expect(within(table).queryByText('Chưa chạy')).not.toBeInTheDocument()
  expect(within(table).getByText('+1')).toBeInTheDocument()
  expect(within(table).getByText('-1')).toBeInTheDocument()

  fireEvent.change(screen.getByLabelText('Sắp xếp ứng viên theo'), { target: { value: 'augmented_rank' } })
  const rows = within(table).getAllByRole('row')
  expect(within(rows[1]).getByRole('button', { name: 'Xem ứng viên 2' })).toBeInTheDocument()
  expect(within(rows[2]).getByRole('button', { name: 'Xem ứng viên 1' })).toBeInTheDocument()
})
