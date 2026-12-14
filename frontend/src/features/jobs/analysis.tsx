import { useQuery } from '@tanstack/react-query'
import { Activity, ArrowUpRight, Atom, ChartNoAxesCombined, Rows3 } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, readableError } from '@/api/client'
import type { components } from '@/api/schema'
import { Molecule } from '@/components/molecule'
import { Empty, Feedback, Field, formatDate, Loading } from '@/components/shared'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { armNames, type Run } from './data'
import { RankChart, type ChartMode } from './rank-charts'

type Result = components['schemas']['ResultView']
type Candidate = Run['rankings'][number]
type Movement = 'all' | 'up' | 'down' | 'same' | 'reference'
type Order = 'rank' | 'prior_rank' | 'rank_change' | 'score'

export function rankRows(rows: Candidate[], movement: Movement, order: Order, referenceId?: number | null) {
  return rows.filter(row => movement === 'all' || (movement === 'reference' ? row.prior_rank === referenceId
    : movement === 'up' ? row.rank_change > 0 : movement === 'down' ? row.rank_change < 0 : row.rank_change === 0))
    .sort((a, b) => (order === 'rank_change' || order === 'score' ? b[order] - a[order] : a[order] - b[order]) || a.prior_rank - b.prior_rank)
}

const fingerprints = ['checkpoint_sha256', 'normalizer_sha256', 'portable_cache_sha256', 'bundle_sha256', 'git_commit', 'source_protocol']

function FeaturePanel({ jobId, modelId, priorRank }: { jobId: string; modelId: string; priorRank: number }) {
  const query = useQuery({
    queryKey: ['checkpoint', 'job', jobId, 'features', modelId, priorRank], staleTime: Infinity,
    queryFn: async ({ signal }) => (await api.GET('/api/v1/jobs/{job_id}/features/{model_id}/{prior_rank}', {
      params: { path: { job_id: jobId, model_id: Number(modelId), prior_rank: priorRank } }, signal,
    })).data!,
  })
  return <section className="feature-inspection">
    <h3>Feature Inspection</h3>
    {query.isPending && <Loading />}
    {query.isError && <Feedback retry={() => void query.refetch()}>{readableError(query.error)}</Feedback>}
    {query.data && <>
      <p className="rr-scope">{query.data.feature_schema} · {armNames[query.data.arm]}. Giá trị chuẩn hóa dùng mean/std từ tập huấn luyện, giới hạn trong [−5, 5].</p>
      <div className="table-scroll" role="region" aria-label="Đặc trưng ứng viên" tabIndex={0}>
        <table><thead><tr><th>Đặc trưng</th><th>Giá trị gốc</th><th>Chuẩn hóa</th></tr></thead>
          <tbody>{query.data.features.map(feature => <tr key={feature.name}><td><code>{feature.name}</code><small>{feature.definition}</small></td>
            <td>{feature.raw.toPrecision(7)}</td><td>{feature.normalized.toPrecision(7)}</td></tr>)}</tbody>
        </table>
      </div>
      <details><summary>Nguồn feature cache và normalizer</summary>
        <dl className="details-list"><div><dt>Feature cache SHA-256</dt><dd><code>{query.data.cache_sha256}</code></dd></div>
          <div><dt>Normalizer SHA-256</dt><dd><code>{query.data.normalizer_sha256}</code></dd></div></dl>
      </details>
      <p className="rr-scope">Các giá trị này là đầu vào của checkpoint. Việc xác định tầm quan trọng của từng đặc trưng cần phân tích riêng.</p>
    </>}
  </section>
}

function CandidateDetails({ jobId, run, candidate, product, reference }: {
  jobId: string; run: Run; candidate: Candidate; product?: string; reference: boolean;
}) {
  return <section className="candidate-inspection" aria-label={'Chi tiết ứng viên #' + candidate.prior_rank}>
    <div className="rr-panel-title"><div><h3>Ứng viên #{candidate.prior_rank}</h3><p className="rr-scope">Prior rank {candidate.prior_rank} · Rank mới {candidate.rank}</p></div>
      {reference && <Badge tone="blue">Reference đã ghi</Badge>}</div>
    <div className="molecule-grid">
      {product && <Molecule smiles={product} label="product đã lưu" />}
      <Molecule smiles={candidate.reactants_smiles} label={'precursor ứng viên #' + candidate.prior_rank} />
    </div>
    <FeaturePanel jobId={jobId} modelId={run.model_id} priorRank={candidate.prior_rank} />
  </section>
}

function RunAnalysis({ run, result }: { run: Run; result: Result }) {
  const [filter, setFilter] = useState<Movement>('all')
  const [order, setOrder] = useState<Order>('rank')
  const [view, setView] = useState<'table' | ChartMode>('table')
  const [selected, select] = useState<number>()
  const reference = result.benchmark?.prior_reference_rank
  const rows = useMemo(() => rankRows(run.rankings, filter, order, reference), [run.rankings, filter, order, reference])
  const candidate = run.rankings.find(row => row.prior_rank === selected)
  const agreement = run.reference_rank == null || run.frozen_reference_rank == null
    ? 'Thiếu đối chứng' : run.reference_rank === run.frozen_reference_rank ? 'Khớp thứ hạng reference' : 'Lệch thứ hạng reference'
  return <section className="panel panel-padded rr-section ranking-panel">
    <div className="rr-panel-title"><div><h2>{armNames[run.arm]}</h2><p className="description">
      Model #{run.model_id} · Bản dữ liệu {result.job.release} · seed {result.job.configuration.seed} · {run.rankings.length} ứng viên<br />
      {run.runtime_ms.toFixed(3)} ms chấm điểm · {formatDate(run.created_at)}</p></div><Badge tone="blue">Kết quả mới</Badge></div>
    <div className="rank-reference">
      <div><small>Reference rank đã lưu</small><strong>{run.frozen_reference_rank ?? '—'}</strong></div>
      <div><small>Reference rank tính mới</small><strong>{run.reference_rank ?? '—'}</strong></div>
      <div><small>Kiểm tra đối chứng</small><strong>{agreement}</strong></div>
    </div>
    <div className="rank-toolbar">
      <Field id={'ranking-filter-' + run.model_id} label="Lọc biến động"><select id={'ranking-filter-' + run.model_id} value={filter} onChange={event => setFilter(event.target.value as Movement)}>
        <option value="all">Tất cả ứng viên</option><option value="up">Tăng hạng</option><option value="down">Giảm hạng</option>
        <option value="same">Giữ hạng</option><option value="reference" disabled={!reference}>Reference đã ghi</option>
      </select></Field>
      <Field id={'ranking-order-' + run.model_id} label="Sắp xếp"><select id={'ranking-order-' + run.model_id} value={order} onChange={event => setOrder(event.target.value as Order)}>
        <option value="rank">Rank mới</option><option value="prior_rank">Prior rank</option><option value="rank_change">Mức tăng hạng</option><option value="score">Raw model score</option>
      </select></Field>
      <div className="button-row" aria-label="Chế độ xem">
        <Button variant={view === 'table' ? 'default' : 'outline'} aria-pressed={view === 'table'} onClick={() => setView('table')}><Rows3 />Bảng</Button>
        <Button variant={view !== 'table' ? 'default' : 'outline'} aria-pressed={view !== 'table'} onClick={() => setView('flow')}><ChartNoAxesCombined />Biểu đồ</Button>
      </div>
    </div>
    {view !== 'table' && <Field id={'ranking-chart-' + run.model_id} label="Loại biểu đồ"><select id={'ranking-chart-' + run.model_id} value={view} onChange={event => setView(event.target.value as ChartMode)}>
      <option value="flow">Prior rank → rank mới</option><option value="change">Mức thay đổi hạng</option><option value="score">Phân bố raw model score</option>
    </select></Field>}
    {!rows.length ? <Empty>Không có ứng viên phù hợp với bộ lọc.</Empty> : view !== 'table'
      ? <RankChart rows={rows} mode={view} referenceId={reference} />
      : <div className="table-scroll" tabIndex={0} role="region" aria-label={'Ranking ' + run.arm}>
        <table><thead><tr><th>Rank mới</th><th>Ứng viên đã ghi</th><th>Prior rank</th><th>Generator prior</th><th>Raw model score</th><th>Thay đổi rank</th></tr></thead>
          <tbody>{rows.map(row => <tr key={row.prior_rank} className={row.prior_rank === reference ? 'ranking-reference-row' : undefined}><td>{row.rank}</td>
            <td><button type="button" className="analysis-inline-button" aria-expanded={selected === row.prior_rank}
              onClick={() => select(selected === row.prior_rank ? undefined : row.prior_rank)}><Atom size={16} />Ứng viên #{row.prior_rank}</button>
              <small>{row.prior_rank === reference ? 'Reference đã ghi' : 'Cấu trúc và đặc trưng'}</small></td>
            <td>{row.prior_rank}</td><td>{row.prior.toPrecision(6)}</td><td>{row.score.toPrecision(7)}</td>
            <td><span className="rank-movement">{row.rank_change > 0 ? '↑ +' : row.rank_change < 0 ? '↓ ' : '→ '}{row.rank_change}</span></td>
          </tr>)}</tbody>
        </table>
      </div>}
    <p className="rr-scope">Rank 1 là cao nhất. Thay đổi rank = prior rank trừ rank mới. Raw model score dùng để xếp hạng.</p>
    {candidate && view === 'table' && <CandidateDetails jobId={result.job.id} run={run} candidate={candidate}
      product={result.benchmark?.canonical_product} reference={candidate.prior_rank === reference} />}
    <details><summary>Model provenance</summary>
      <dl className="details-list">{fingerprints.map(key => <div key={key}><dt>{key}</dt><dd><code>{String(run.provenance[key] ?? '—')}</code></dd></div>)}</dl>
    </details>
  </section>
}

export function RankingAnalysis({ result }: { result: Result }) {
  const replay = result.benchmark
  return <>
    <section className="panel panel-padded rr-section">
      <div className="panel-heading"><span className="square-icon"><Activity /></span><div><h2>Đối chứng Benchmark Replay</h2>
        <p>Phản ứng #{result.job.reaction_id} · {result.job.pool} · {result.job.configuration.protocol_id} · Bản dữ liệu {result.job.release}</p></div></div>
      {replay && <dl className="details-list"><div><dt>Prior reference rank</dt><dd>{replay.prior_reference_rank ?? '—'}</dd></div>
        <div><dt>Baseline reference rank đã lưu</dt><dd>{replay.baseline_reference_rank ?? '—'}</dd></div>
        <div><dt>Augmented reference rank đã lưu</dt><dd>{replay.augmented_reference_rank ?? '—'}</dd></div></dl>}
      {result.runs.length < 2 && <p className="rr-scope">So sánh hai checkpoint chưa khả dụng. Baseline Historical seed 42 chưa đạt đối chiếu toàn bộ thứ tự và score.</p>}
      {replay && <Button asChild variant="outline"><Link to={`/benchmark/reactions/${result.job.reaction_id}?release=${replay.release_id}`}>
        Mở bản ghi Benchmark Replay <ArrowUpRight /></Link></Button>}
    </section>
    {result.runs.map(run => <RunAnalysis key={run.model_id} result={result} run={run} />)}
  </>
}
