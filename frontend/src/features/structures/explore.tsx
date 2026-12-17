import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, ArrowRight } from 'lucide-react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { api, ApiError, readableError } from '@/api/client'
import { canonicalizeMolecule, Molecule } from '@/components/molecule'
import { Empty, Feedback, Field, formatNumber, Loading, PageHeading } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { ArchivedComparison } from './comparison'
import { predictionTitle, trainingSeedLabel } from './labels'
import { CompactPoolDisclosure } from './pools'

const pageSize = 25
const seeds = Array.from({ length: 20 }, (_, index) => 42 + index)
const publishedStudyDoi = '10.5281/zenodo.24017777'

export function ExplorePage() {
  const [draft, setDraft] = useState('')
  const [query, setQuery] = useState('')
  const [offset, setOffset] = useState(0)
  const [checking, setChecking] = useState(false)
  const [error, setError] = useState('')
  const data = useQuery({
    queryKey: ['paper-archive', query, offset],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/structures/samples', {
      params: { query: { query, offset } }, signal,
    })).data!,
  })

  async function search() {
    const value = draft.trim()
    setError('')
    setChecking(true)
    try {
      const normalized = !value || /^[0-9]+$/.test(value) ? value : await canonicalizeMolecule(value)
      if (normalized === null) {
        setError('Nhập mã phản ứng hoặc SMILES hợp lệ.')
        return
      }
      setQuery(normalized)
      setOffset(0)
    } catch {
      setError('Không chuẩn hóa được cấu trúc. Vui lòng thử lại.')
    } finally {
      setChecking(false)
    }
  }

  return <>
    <PageHeading title="Khám phá mẫu" description="Tra kết quả theo mã phản ứng hoặc SMILES và so sánh thứ hạng theo giá trị khởi tạo." />
    <section className="panel panel-padded rr-section">
      <form className="filter-form" onSubmit={event => { event.preventDefault(); void search() }}>
        <Field id="archive-query" label="Mã phản ứng hoặc SMILES">
          <Input id="archive-query" value={draft} maxLength={1024} onChange={event => setDraft(event.target.value)} />
        </Field>
        <Button type="submit" disabled={checking}>Tìm trong kho kết quả</Button>
      </form>
      {error && <Feedback>{error}</Feedback>}
      {data.isPending && <Loading>Đang đọc kho kết quả…</Loading>}
      {data.isError && <Feedback retry={() => void data.refetch()}>{readableError(data.error)}</Feedback>}
      {data.data && <>
        <p className="rr-scope">{formatNumber(data.data.total_reactions)} phản ứng trong giao thức chính · {formatNumber(data.data.historical_reactions)} phản ứng có bảng ứng viên của tập lịch sử.</p>
        {!data.data.items.length ? <Empty>
          Không tìm thấy mẫu phù hợp. <Link to="/live-prediction" state={{ smiles: /^[0-9]+$/.test(query) ? undefined : query }}>Mở {predictionTitle}</Link>
        </Empty> : <>
          <div className="table-scroll" tabIndex={0} role="region" aria-label="Phản ứng trong kho kết quả">
            <table><thead><tr><th>Mã phản ứng</th><th>Sản phẩm của tập lịch sử</th><th>Kết quả có sẵn</th></tr></thead>
              <tbody>{data.data.items.map(row => <tr key={row.reaction_id}>
                <td><Link to={'/samples/' + row.reaction_id}>#{row.reaction_id}</Link></td>
                <td><code className="rr-smiles">{row.product_smiles ?? '—'}</code></td>
                <td>{row.product_smiles ? 'Ứng viên và hạng tham chiếu' : 'Hạng tham chiếu các tập thay thế'}</td>
              </tr>)}</tbody>
            </table>
          </div>
          <div className="pager">
            <Button variant="outline" disabled={offset === 0} onClick={() => setOffset(offset - pageSize)}>Trang trước</Button>
            <span>{formatNumber(offset + 1)}–{formatNumber(offset + data.data.items.length)} / {formatNumber(data.data.matching)}</span>
            <Button variant="outline" disabled={offset + pageSize >= data.data.matching} onClick={() => setOffset(offset + pageSize)}>Trang sau <ArrowRight /></Button>
          </div>
        </>}
      </>}
    </section>
  </>
}

export function ArchiveSamplePage() {
  const { reactionId } = useParams()
  const [params] = useSearchParams()
  const explicitRelease = Number(params.get('release')) || undefined
  const [seed, setSeed] = useState(seeds[0])
  const result = useQuery({
    queryKey: ['paper-archive', reactionId, seed],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/structures/samples/{reaction_id}', {
      params: { path: { reaction_id: Number(reactionId) }, query: { seed } }, signal,
    })).data!,
  })
  const release = result.data?.release
  const compact = useQuery({
    queryKey: ['benchmark', 'paper-compact', explicitRelease, release, reactionId, seed],
    enabled: !!explicitRelease || !!release,
    queryFn: async ({ signal }) => {
      let releaseId = explicitRelease
      if (!releaseId) {
        const { data: releases } = await api.GET('/api/v1/benchmark/releases', { signal })
        const published = releases?.find(row => row.version === release && row.doi === publishedStudyDoi)
        if (!published) return null
        releaseId = Number(published.id)
      }
      try {
        const { data } = await api.GET('/api/v1/benchmark/reactions/{reaction_id}', {
          params: { path: { reaction_id: Number(reactionId) }, query: { release_id: releaseId, seed } }, signal,
        })
        return data ?? null
      } catch (error) {
        if (error instanceof ApiError && error.status === 404 && error.code === 'REACTION_NOT_FOUND') return null
        throw error
      }
    },
  })
  const recorded = compact.data
  const sameRelease = !explicitRelease ||
    (recorded?.release.doi === publishedStudyDoi && recorded.release.version === result.data?.release)
  const archived = sameRelease ? result.data : undefined
  const product = archived?.product_smiles ?? recorded?.canonical_product
  return <>
    <Link className="back-link" to="/samples"><ArrowLeft size={16} />Khám phá mẫu</Link>
    <PageHeading title={'Phản ứng #' + reactionId} />
    <div className="button-row">
      <Field id="archive-seed" label={trainingSeedLabel}>
        <select id="archive-seed" value={seed} onChange={event => setSeed(Number(event.target.value))}>
          {seeds.map(value => <option key={value} value={value}>{value}</option>)}
        </select>
      </Field>
      {product && <Button asChild variant="outline">
        <Link to="/live-prediction" state={{ smiles: product }}>Dùng cấu trúc để dự đoán tiền chất</Link>
      </Button>}
    </div>
    {result.isPending && !recorded && <Loading />}
    {result.isError && !recorded && !compact.isFetching && <Feedback retry={() => void result.refetch()}>{readableError(result.error)}</Feedback>}
    {compact.isFetching && <Loading>Đang đọc danh sách ứng viên theo tập…</Loading>}
    {compact.isError && <Feedback retry={() => void compact.refetch()}>{readableError(compact.error)}</Feedback>}
    {explicitRelease && compact.isSuccess && !recorded && result.data && <Empty>
      Mẫu không có trong bản dữ liệu đã chọn. <Link to={'/samples/' + reactionId}>Mở kết quả nghiên cứu đã lưu</Link>
    </Empty>}
    {(archived || recorded) && <section className="panel panel-padded rr-section">
      {archived && <ArchivedComparison result={archived} />}
      {recorded && <>
        {!archived && <><h2>Dữ liệu mẫu trong bộ rút gọn</h2>
          <div className="molecule-grid">
            <Molecule smiles={recorded.canonical_product} label="Sản phẩm đã lưu" />
            <Molecule smiles={recorded.recorded_reference} label="Tiền chất tham chiếu đã lưu" />
          </div>
        </>}
        <CompactPoolDisclosure lists={recorded.lists} />
        {!archived && <details className="rr-section"><summary>Nguồn kết quả</summary>
          <p>Bản {recorded.release.version} · {recorded.release.doi}</p>
          {recorded.provenance.map(source => <p key={source.member}>{source.member} · SHA-256 <code>{source.artifact_sha256}</code></p>)}
        </details>}
      </>}
    </section>}
  </>
}
