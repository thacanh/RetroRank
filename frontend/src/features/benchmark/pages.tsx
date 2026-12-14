import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, ArrowRight, Boxes, ChartNoAxesCombined, ClipboardList, GitCompare, ListFilter, Microscope } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { api, readableError } from '@/api/client'
import { Molecule } from '@/components/molecule'
import { Empty, Feedback, Field, Loading, PageHeading } from '@/components/shared'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { getCapabilities } from '@/features/jobs/data'
import { getOverview, metricNames, number, permittedMetrics, poolNames, type Cohort, type Filters, type PerformanceMetric, type Protocol } from './data'
import { CoverageSection, MetricsPanel, OverviewContent, SelectFilter } from './metrics'

const views = [
  { key: 'overview', name: 'Tổng quan benchmark', icon: Boxes },
  { key: 'comparison', name: 'So sánh pool', icon: ChartNoAxesCombined },
  { key: 'increment', name: 'Hiệu ứng', icon: GitCompare },
  { key: 'transfer', name: 'Transfer Analysis', icon: Microscope },
  { key: 'reactions', name: 'Reaction Explorer', icon: ListFilter },
  { key: 'details', name: 'Detailed Results', icon: ClipboardList },
] as const
type View = typeof views[number]['key']
const option = (value: string, label = value) => ({ value, label })
const methodOptions = [
  option('crossed-product-seed-bootstrap', 'Crossed product × seed'), option('product-cluster-bootstrap', 'Product-cluster'),
]

export function BenchmarkPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const rawView = searchParams.get('view')
  const view = views.find(item => item.key === rawView)?.key ?? 'overview'
  const [protocol, setProtocol] = useState<Protocol>('primary')
  const [cohort, setCohort] = useState<Cohort>('own_covered')
  const [pool, setPool] = useState<Filters['pool']>()
  const [seed, setSeed] = useState<number>()
  const [metric, setMetric] = useState<PerformanceMetric>('top1')
  const [method, setMethod] = useState(methodOptions[0].value)
  const overview = useQuery({ queryKey: ['benchmark', 'overview'], queryFn: ({ signal }) => getOverview(signal), staleTime: 60_000 })
  const release = overview.data?.release
  const metadata = overview.data?.protocols.find(item => item.code === protocol)
  const filters: Filters = { release_id: release ? Number(release.id) : undefined, protocol_id: protocol, cohort, pool, seed }

  function navigate(next: View) {
    if (next === 'transfer') { setCohort('common_covered'); setSeed(undefined) }
    if (next === 'increment') { setCohort('own_covered'); setSeed(undefined) }
    setSearchParams({ view: next })
  }

  return <>
    <PageHeading caption="Nghiên cứu" title="Benchmark Explorer" description="So sánh kết quả retrosynthesis đã lưu theo candidate pool, protocol và cohort." />
    <div className="rr-mode"><Badge tone="blue">Benchmark Replay</Badge><span>Dữ liệu từ release nghiên cứu đã công bố.</span></div>
    <nav className="rr-tabs" aria-label="Các mục benchmark">
      {views.map(({ key, name, icon: Icon }) => <button key={key} type="button" aria-current={view === key ? 'page' : undefined} onClick={() => navigate(key)}><Icon size={17} aria-hidden="true" />{name}</button>)}
    </nav>
    {overview.isPending && <Loading />}
    {overview.isError && <Feedback retry={() => void overview.refetch()}>{readableError(overview.error)}</Feedback>}
    {overview.data && <>
      {view === 'overview' && <OverviewContent overview={overview.data} />}
      {view === 'reactions' && <ReactionExplorer release={Number(overview.data.release.id)} pools={overview.data.pools.map(item => option(item.code, item.label))} protocols={overview.data.protocols.map(item => ({ ...option(item.code, item.label), detail: item.reaction_detail }))} />}
      {view !== 'overview' && view !== 'reactions' && <>
        <section className="panel panel-padded rr-section" aria-label="Bộ lọc benchmark">
          <div className="rr-controls">
            <SelectFilter id="bench-protocol" label="Protocol" value={protocol} onChange={value => { setProtocol(value as Protocol); setSeed(undefined) }} options={overview.data.protocols.map(item => option(item.code, item.label))} />
            <SelectFilter id="bench-cohort" label="Cohort" value={cohort} onChange={value => setCohort(value as Cohort)} options={overview.data.cohorts.map(item => option(item.code, item.label))} />
            <SelectFilter id="bench-pool" label="Candidate pool" value={pool ?? ''} onChange={value => setPool(value ? value as Filters['pool'] : undefined)} options={[option('', 'Tất cả pool'), ...overview.data.pools.map(item => option(item.code, item.label))]} />
            <SelectFilter id="bench-seed" label="Training seed" value={seed ? String(seed) : ''} onChange={value => setSeed(value ? Number(value) : undefined)} options={[option('', 'Tổng hợp'), ...(metadata?.seeds ?? []).map(value => option(String(value)))]} />
            {view !== 'details' && <SelectFilter id="bench-metric" label="Chỉ số" value={metric} onChange={value => setMetric(value as PerformanceMetric)} options={permittedMetrics.map(value => option(value, metricNames[value]))} />}
            {(view === 'increment' || view === 'transfer') && <SelectFilter id="bench-ci" label="Phương pháp CI" value={method} onChange={setMethod} options={methodOptions} />}
          </div>
        </section>
        <MetricsPanel filters={filters} metric={metric} method={method} show={view} />
        {view === 'comparison' && <CoverageSection overview={overview.data} pools={pool ? overview.data.pools.filter(item => item.code === pool) : overview.data.pools} />}
      </>}
    </>}
  </>
}

function ReactionExplorer({ release, pools, protocols }: {
  release: number; pools: { value: string; label: string }[]; protocols: { value: string; label: string; detail: boolean }[],
}) {
  const [pool, setPool] = useState<Filters['pool']>()
  const [covered, setCovered] = useState<boolean>()
  const [order, setOrder] = useState<'asc' | 'desc'>('asc')
  const [protocol, setProtocol] = useState<Protocol>('primary')
  const [exact, setExact] = useState<number>()
  const [cursors, setCursors] = useState<number[]>([])
  const cursor = cursors.at(-1)
  const enabled = protocols.some(item => item.value === protocol && item.detail)
  const query = useQuery({
    queryKey: ['benchmark', 'reactions', release, protocol, pool, covered, order, exact, cursor],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/benchmark/reactions', { params: { query: {
      release_id: release, protocol_id: protocol, pool, covered, order, reaction_id: exact, cursor,
    } }, signal })).data!,
    enabled,
  })
  return <section className="panel panel-padded rr-section">
    <h2>Reaction Explorer</h2>
    <p className="description">Compact · Primary · Common covered. Tra cứu bằng mã phản ứng của release.</p>
    <form className="rr-controls filter-form" onSubmit={event => {
      event.preventDefault()
      const id = new FormData(event.currentTarget).get('reaction')
      setExact(id ? Number(id) : undefined)
      setCursors([])
    }}>
      <Field id="rr-reaction" label="Mã phản ứng"><Input id="rr-reaction" name="reaction" type="number" min={0} max={4294967295} step={1} /></Field>
      <SelectFilter id="reaction-protocol" label="Protocol" value={protocol} onChange={value => { setProtocol(value as Protocol); setCursors([]) }} options={protocols} />
      <SelectFilter id="reaction-pool" label="Candidate pool" value={pool ?? ''} onChange={value => { setPool(value ? value as Filters['pool'] : undefined); setCovered(undefined); setCursors([]) }} options={[option('', 'Tất cả pool'), ...pools]} />
      {pool && <SelectFilter id="reaction-covered" label="Reference coverage" value={covered === undefined ? '' : String(covered)} onChange={value => { setCovered(value === '' ? undefined : value === 'true'); setCursors([]) }} options={[option('', 'Tất cả'), option('true', 'Covered'), option('false', 'Uncovered')]} />}
      <SelectFilter id="reaction-order" label="Thứ tự mã phản ứng" value={order} onChange={value => { setOrder(value as 'asc' | 'desc'); setCursors([]) }} options={[option('asc', 'Tăng dần'), option('desc', 'Giảm dần')]} />
      <Button type="submit" variant="outline" disabled={!enabled}>Tìm phản ứng</Button>
    </form>
    {!enabled && <Empty>Chi tiết Compact chỉ có cho protocol Primary.</Empty>}
    {enabled && query.isPending && <Loading />}
    {query.isError && <Feedback retry={() => void query.refetch()}>{readableError(query.error)}</Feedback>}
    {enabled && query.data && (query.data.items.length ? <>
      <div className="table-scroll" tabIndex={0} role="region" aria-label="Danh sách phản ứng">
        <table><thead><tr><th>Mã phản ứng</th><th>Product SMILES đã ghi</th><th>Lớp</th></tr></thead>
          <tbody>{query.data.items.map(row => <tr key={row.reaction_id}><td><Link to={`/benchmark/reactions/${row.reaction_id}?release=${release}`}>#{row.reaction_id}</Link></td><td><code className="rr-smiles">{row.product_smiles}</code></td><td>{row.reaction_class ?? '—'}</td></tr>)}</tbody>
        </table>
      </div>
      <div className="pager"><Button variant="outline" disabled={!cursors.length} onClick={() => setCursors(values => values.slice(0, -1))}>Trang trước</Button>
        <Button variant="outline" disabled={!query.data.next_cursor} onClick={() => setCursors(values => [...values, Number(query.data.next_cursor)])}>Trang sau <ArrowRight /></Button>
      </div>
    </> : <Empty>Không có phản ứng phù hợp trong Compact.</Empty>)}
  </section>
}

function CheckpointBridge({ reaction, release }: { reaction: number; release: string }) {
  const caps = useQuery({
    queryKey: ['checkpoint', 'capabilities'], queryFn: ({ signal }) => getCapabilities(signal), refetchInterval: 15_000,
  })
  const model = caps.data?.models.find(row => row.release_id === release && row.available)
  const input = useQuery({
    queryKey: ['checkpoint', 'reaction-bridge', release, model?.id, reaction], enabled: !!model,
    queryFn: async ({ signal }) => (await api.GET('/api/v1/models/{model_id}/inputs', {
      params: { path: { model_id: Number(model?.id) }, query: { reaction_id: reaction, limit: 1 } }, signal,
    })).data?.items[0] ?? null,
  })
  return <section className="panel panel-padded rr-section checkpoint-bridge">
    <div><h2>Checkpoint Inference</h2>
      <p className="description">Kiểm tra khả năng chấm điểm mới cho phản ứng #{reaction} trong release hiện tại.</p>
      {caps.isPending || (!!model && input.isPending) ? <Loading>Đang kiểm tra tính tương thích…</Loading> : null}
      {caps.isError && <Feedback retry={() => void caps.refetch()}>{readableError(caps.error)}</Feedback>}
      {input.isError && <Feedback retry={() => void input.refetch()}>{readableError(input.error)}</Feedback>}
      {caps.data && !model && <p className="rr-scope">Chưa khả dụng. Release này hiện chưa có model đang sẵn sàng.</p>}
      {model && input.isSuccess && !input.data && <p className="rr-scope">Chưa khả dụng. Danh sách Historical của phản ứng này chưa khớp với feature cache đã xác minh. Vẫn có thể xem Benchmark Replay.</p>}
      {model && input.data && <p className="rr-scope">{input.data.candidate_count} ứng viên đã khớp · {model.pool} · {model.protocol} · seed {model.seed}</p>}
    </div>
    {model && input.data && <Button asChild><Link to={`/prediction?model=${model.id}&reaction=${reaction}&release=${release}`}>
      Mở Checkpoint Inference <ArrowRight /></Link></Button>}
  </section>
}

export function ReactionPage() {
  const { reactionId = '' } = useParams()
  const [search] = useSearchParams()
  const [seed, setSeed] = useState(42)
  const release = Number(search.get('release')) || undefined
  const overview = useQuery({
    queryKey: ['benchmark', 'overview', release],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/benchmark/overview', { params: { query: { release_id: release } }, signal })).data!,
  })
  const query = useQuery({
    queryKey: ['benchmark', 'reaction', release, reactionId, seed],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/benchmark/reactions/{reaction_id}', { params: { path: { reaction_id: Number(reactionId) }, query: { release_id: release, seed } }, signal })).data!,
  })
  const item = query.data
  return <>
    <Link className="back-link" to="/benchmark?view=reactions"><ArrowLeft size={16} />Reaction Explorer</Link>
    <PageHeading caption="Benchmark Replay" title={'Phản ứng #' + reactionId} description="Primary · Common covered · Compact" />
    {query.isPending && <Loading />}
    {query.isError && <Feedback retry={() => void query.refetch()}>{readableError(query.error)}</Feedback>}
    {item && <>
      <CheckpointBridge reaction={Number(reactionId)} release={item.release.id} />
      <section className="panel panel-padded rr-section">
        <h2>Thông tin đã ghi</h2>
        <div className="molecule-grid">
          <Molecule smiles={item.canonical_product} label={'product phản ứng #' + reactionId} />
          <Molecule smiles={item.recorded_reference} label="precursor reference đã ghi" />
        </div>
        <dl className="details-list">
          <div><dt>Product SMILES</dt><dd><code className="rr-smiles">{item.product_smiles}</code></dd></div>
          <div><dt>Canonical product</dt><dd><code className="rr-smiles">{item.canonical_product}</code></dd></div>
          <div><dt>Reference precursors</dt><dd><code className="rr-smiles">{item.recorded_reference}</code></dd></div>
          <div><dt>Reference identity</dt><dd><code className="rr-smiles">{item.reference_identity}</code></dd></div>
          <div><dt>Release / split</dt><dd>{item.release.version} / {item.split}</dd></div>
        </dl>
        <div className="rr-controls"><SelectFilter id="detail-seed" label="Training seed" value={String(seed)} onChange={value => setSeed(Number(value))}
          options={(overview.data?.protocols.find(protocol => protocol.code === 'primary')?.seeds ?? [seed]).map(value => option(String(value)))} /></div>
      </section>
      {item.lists.map(list => <section key={list.pool_code} className="panel panel-padded rr-section">
        <div className="rr-panel-title"><div><h2>{poolNames[list.pool_code] ?? list.pool_code}</h2><p className="description">{list.prior_semantics}</p></div><Badge tone={list.covered ? 'good' : 'attention'}>{list.covered ? 'Covered' : list.covered === false ? 'Uncovered' : 'Chưa nhập'}</Badge></div>
        {list.reference_ranks && <p className="rr-scope">Reference ranks, seed {list.reference_ranks.seed}: prior {list.reference_ranks.prior_rank} · baseline {list.reference_ranks.baseline_rank} · augmented {list.reference_ranks.augmented_rank}.</p>}
        <p className="rr-scope">Compact lưu thứ hạng mô hình của reference và thứ tự prior của ứng viên.</p>
        {list.candidates.length ? <div className="table-scroll" tabIndex={0} role="region" aria-label={'Ứng viên ' + list.pool_code}>
          <table><thead><tr><th>Prior rank</th><th>Reactants SMILES</th><th>Prior</th><th>Nguồn pool</th></tr></thead>
            <tbody>{list.candidates.map(candidate => <tr key={candidate.prior_rank}><td>{number(candidate.prior_rank)}</td><td><code className="rr-smiles">{candidate.reactants_smiles}</code></td><td>{number(candidate.prior)}</td><td>{[candidate.source_aizynthfinder && 'AiZynthFinder', candidate.source_localretro && 'LocalRetro'].filter(Boolean).join(' · ') || '—'}</td></tr>)}</tbody>
          </table>
        </div> : <Empty>Chưa có danh sách ứng viên cho pool này.</Empty>}
      </section>)}
      <section className="panel panel-padded rr-section"><h2>Provenance</h2><dl className="details-list">{item.provenance.map(source => <div key={source.member}><dt>{source.locator}</dt><dd><code className="rr-smiles">{source.member}</code><small>SHA-256 {source.artifact_sha256}</small></dd></div>)}</dl></section>
    </>}
  </>
}
