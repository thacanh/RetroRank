import { useQuery } from '@tanstack/react-query'
import { ArrowDownToLine, Database, FlaskConical, Layers3, ShieldCheck } from 'lucide-react'
import { Empty, Feedback, Field, Loading } from '@/components/shared'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { readableError } from '@/api/client'
import { CoverageChart, EffectChart, PerformanceChart } from './charts'
import { armLabels, effectSubset, exportPath, getSummary, intervalLabel, metricNames, number, poolNames, showMetric, type Filters, type Metric, type Overview, type PerformanceMetric, type Pool } from './data'

export function OverviewContent({ overview }: { overview: Overview }) {
  const counts = overview.release.counts
  const stats = [
    ['Phản ứng Common covered', number(counts.reactions), Database],
    ['Candidate pools', number(counts.pools), Layers3],
    ['Protocols / seeds', number(counts.protocols) + ' / ' + number(counts.seeds), FlaskConical],
    ['Toàn vẹn artifact đã nhập', overview.artifact_integrity === 'VERIFIED' ? 'Đã xác minh' : 'Cần kiểm tra', ShieldCheck],
  ] as const
  return <>
    <div className="rr-stat-grid">
      {stats.map(([label, value, Icon]) => <section key={label} className="panel rr-stat"><span className="square-icon"><Icon /></span><p>{label}</p><strong>{value}</strong></section>)}
    </div>
    <section className="panel panel-padded rr-section">
      <div className="panel-heading"><div><h2>{overview.release.name}</h2><p>Release {overview.release.version} · Benchmark Replay</p></div><Badge tone="good">Đã công bố</Badge></div>
      <dl className="details-list">
        <div><dt>Official test</dt><dd>{number(counts.full_test_reactions)} phản ứng</dd></div>
        <div><dt>Dữ liệu Compact đã nhập</dt><dd>{number(counts.candidate_lists)} danh sách · {number(counts.reference_ranking_records)} bản ghi reference rank</dd></div>
        <div><dt>DOI</dt><dd><a href={'https://doi.org/' + overview.release.doi}>{overview.release.doi}</a></dd></div>
        <div><dt>Git commit</dt><dd><code>{overview.release.git_commit}</code></dd></div>
      </dl>
    </section>
    <CoverageSection overview={overview} />
  </>
}

export function CoverageSection({ overview, pools = overview.pools }: { overview: Overview; pools?: Pool[] }) {
  return <section className="panel panel-padded rr-section">
    <h2>Coverage theo candidate pool</h2>
    <p className="description">Primary · Official test · cap-{overview.pools[0]?.candidate_cap} cho mỗi pool.</p>
    <CoverageChart pools={pools} />
    <div className="table-scroll" tabIndex={0} role="region" aria-label="Số liệu Coverage">
      <table><thead><tr><th>Pool</th><th>Reference covered</th><th>Coverage</th><th>Prior</th></tr></thead>
        <tbody>{pools.map(pool => <tr key={pool.code}><td>{pool.label}</td><td>{number(pool.covered_reactions)}/{number(pool.full_test_reactions)}</td><td>{showMetric(pool.coverage, 'PROPORTION')}</td><td>{pool.prior_semantics}</td></tr>)}</tbody>
      </table>
    </div>
  </section>
}

export function MetricTable({ rows }: { rows: Metric[] }) {
  if (!rows.length) return <Empty>Không có dữ liệu với bộ lọc hiện tại.</Empty>
  return <div className="table-scroll" tabIndex={0} role="region" aria-label="Số liệu benchmark">
    <table className="rr-metric-table"><thead><tr><th>Pool / arm</th><th>Chỉ số</th><th>Giá trị</th><th>Mẫu số</th><th>CI 95%</th><th>Nguồn</th></tr></thead>
      <tbody>{rows.map(row => <tr key={row.metric_key}>
        <td>{poolNames[row.pool_code] ?? row.pool_code}<small>{row.comparison_pool_code ? (row.kind === 'cross_inference' ? 'Train: ' : 'Đối chiếu: ') + poolNames[row.comparison_pool_code] : armLabels[row.arm]}</small></td>
        <td>{metricNames[row.metric] ?? row.metric}</td>
        <td>{showMetric(row.value, row.unit)}</td>
        <td>{number(row.n_reactions)}<small>{row.seed ? 'Seed ' + row.seed : row.n_seeds ? row.n_seeds + ' seeds' : 'Prior / coverage'}</small></td>
        <td>{row.ci ? <><span>{showMetric(row.ci.low, row.unit)} đến {showMetric(row.ci.high, row.unit)}</span><small>{intervalLabel(row.ci.method)}</small></> : '—'}</td>
        <td><details><summary>{row.source_kind === 'FROZEN_ARTIFACT' ? 'Frozen artifact' : 'Tính từ dữ liệu frozen'}</summary><small>{row.provenance.member}</small><small>{row.provenance.locator}</small><small>SHA-256 {row.provenance.artifact_sha256}</small></details></td>
      </tr>)}</tbody>
    </table>
  </div>
}

function ExportButtons({ filters, disabled }: { filters: Filters; disabled: boolean }) {
  if (disabled) return null
  return <div className="button-row">
    <Button variant="outline" asChild><a href={exportPath(filters, 'csv')} download><ArrowDownToLine />CSV</a></Button>
    <Button variant="outline" asChild><a href={exportPath(filters, 'json')} download><ArrowDownToLine />JSON</a></Button>
  </div>
}

export function MetricsPanel({
  filters, metric, method, show,
}: { filters: Filters; metric: PerformanceMetric; method: string; show: 'comparison' | 'increment' | 'transfer' | 'details' }) {
  const kind = show === 'comparison' ? 'performance' : show === 'increment' ? 'increment' : show === 'transfer' ? (filters.protocol_id === 'n2' ? 'cross_inference' : 'transfer') : undefined
  const effective: Filters = { ...filters, kind, metric: show === 'details' ? undefined : metric }
  const query = useQuery({
    queryKey: ['benchmark', 'summary', effective],
    queryFn: ({ signal }) => getSummary(effective, signal),
  })
  if (query.isPending) return <Loading />
  if (query.isError) return <Feedback retry={() => void query.refetch()}>{readableError(query.error)}</Feedback>
  const { metrics, cohort, protocol } = query.data
  const title = {
    comparison: filters.cohort === 'full_test' ? 'End-to-end theo pool' : 'Conditional ranking theo pool',
    increment: 'Representation-assisted Increment',
    transfer: filters.protocol_id === 'n2' ? 'Fixed-checkpoint cross-inference · N2' : 'Transfer Analysis',
    details: 'Detailed Results',
  }[show]
  const rows = (show === 'transfer' || show === 'increment') ? effectSubset(metrics, method) : metrics
  return <section className="panel panel-padded rr-section">
    <div className="rr-panel-title"><div><h2>{title}</h2><p className="description">{protocol.label} · {cohort.label}</p></div>{show === 'details' && <ExportButtons filters={effective} disabled={!rows.length} />}</div>
    <p className="rr-scope">{cohort.definition}</p>
    {show === 'comparison' && <PerformanceChart rows={rows} metric={metric} />}
    {(show === 'increment' || show === 'transfer') && <>
      <p className="rr-scope">CI 95% · {intervalLabel(method)}. CI chứa 0 chưa cung cấp bằng chứng về tương đương.</p>
      {filters.protocol_id === 'n2' && <p className="rr-scope">N2 là phân tích frozen trên hai pool có prior khác thang đo. So sánh ngoài đường chéo mang tính mô tả.</p>}
      {show === 'transfer' && filters.protocol_id !== 'n2' && <p className="rr-scope">Transfer loss là hiệu ứng augmented − baseline của pool mục tiêu trừ hiệu ứng Historical trên cùng common cohort.</p>}
      {show === 'transfer' && ['n3', 's4', 'n4'].includes(filters.protocol_id ?? '') && <p className="rr-scope">Protocol adaptation dùng thiết lập huấn luyện bổ trợ được công bố cho pool mục tiêu.</p>}
      <EffectChart rows={rows} />
    </>}
    {!rows.length && <p className="rr-scope">Release {query.data.release.version} chưa có số liệu hoặc phương pháp CI đã nhập cho tổ hợp đã chọn.</p>}
    <MetricTable rows={rows} />
  </section>
}

export function SelectFilter({ id, label, value, onChange, options }: {
  id: string; label: string; value: string; onChange: (value: string) => void; options: { value: string; label: string }[],
}) {
  return <Field id={id} label={label}>
    <select id={id} value={value} onChange={event => onChange(event.target.value)}>
      {options.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
    </select>
  </Field>
}
