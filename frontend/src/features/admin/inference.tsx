import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api, readableError } from '@/api/client'
import { Empty, Feedback, Field, formatDate, Loading, PageHeading } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { armNames, stateNames, type State } from '@/features/jobs/data'
import { JobStatus, states } from '@/features/jobs/pages'

export function ModelRegistryPage() {
  const [scope, setScope] = useState('reviewed')
  const models = useQuery({
    queryKey: ['admin', 'models'],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/admin/models', { signal })).data!,
    refetchInterval: 15_000,
  })
  const items = models.data?.filter(item => scope === 'all' || item.status !== 'UNVERIFIED') ?? []
  return <>
    <PageHeading caption="Quản trị" title="Model Registry" description="Model phiên bản đã pin, phạm vi xác minh và khả năng thực thi." />
    <section className="panel panel-padded rr-section">
      <Field id="registry-scope" label="Phạm vi hiển thị"><select id="registry-scope" value={scope} onChange={event => setScope(event.target.value)}>
        <option value="reviewed">Đã đánh giá</option><option value="all">Tất cả metadata đã nhập</option>
      </select></Field>
      {models.isPending && <Loading />}
      {models.isError && <Feedback retry={() => void models.refetch()}>{readableError(models.error)}</Feedback>}
      {models.data && (items.length ? <div className="table-scroll" tabIndex={0} role="region" aria-label="Danh mục model">
        <table><thead><tr><th>Model</th><th>Phạm vi</th><th>Đối chiếu</th><th>Đầu vào ứng dụng</th><th>Trạng thái</th><th>Fingerprint</th></tr></thead>
          <tbody>{items.map(item => <tr key={item.id}>
            <td>{armNames[item.arm]}<small>#{item.id} · Bản dữ liệu {item.version} · Seed {item.seed}</small><small>{item.family ?? 'Chưa xác minh model family'}</small></td>
            <td>{item.pool} · {item.protocol}<small>{item.source_protocol}</small><small>{item.input_dim ? item.input_dim + ' features' : 'Chưa xác minh schema'}</small></td>
            <td>{item.agreement ? <details><summary>{item.agreement.reactions.toLocaleString('vi-VN')} phản ứng đối chứng</summary>
              <small>Historical own-covered · {formatDate(item.agreement.verified_at)}</small>
              <small>Full order {item.agreement.full_order_matches}/{item.agreement.reactions}</small>
              <small>Reference rank {item.agreement.reference_rank_matches}/{item.agreement.reactions}</small>
              <small>Score {item.agreement.scores_inside_tolerance}/{item.agreement.scores} trong tolerance</small>
              <small>{item.agreement.score_tolerance}</small>
            </details> : '—'}</td>
            <td>{item.verified_inputs?.toLocaleString('vi-VN') ?? '—'}{item.verified_inputs != null && <small>Compact khớp cache</small>}</td>
            <td><JobStatus status={item.status} />{item.reason && <small>{item.reason === 'MODEL_PARITY_FAILED' ? 'Lệch thứ tự hoặc score frozen' : item.reason === 'WORKER_UNAVAILABLE' ? 'Thiếu heartbeat tương thích' : 'Chưa xác minh'}</small>}</td>
            <td>{item.checkpoint_sha256 ? <details><summary>SHA-256 và feature order</summary><small>Checkpoint <code>{item.checkpoint_sha256}</code></small>
              <small>Normalizer <code>{item.normalizer_sha256}</code></small><small>Feature cache <code>{item.cache_sha256}</code></small><small>{item.feature_columns.join(', ')}</small>
            </details> : '—'}</td>
          </tr>)}</tbody>
        </table>
      </div> : <Empty>Chưa có model trong phạm vi hiển thị.</Empty>)}
    </section>
  </>
}

export function WorkerMonitoringPage() {
  const workers = useQuery({
    queryKey: ['admin', 'workers'], refetchInterval: 8_000,
    queryFn: async ({ signal }) => (await api.GET('/api/v1/admin/workers', { signal })).data!,
  })
  return <>
    <PageHeading caption="Quản trị" title="Worker Monitoring" description="Trạng thái được xác định từ heartbeat của tiến trình worker." />
    <section className="panel panel-padded rr-section">
      {workers.isPending && <Loading />}
      {workers.isError && <Feedback retry={() => void workers.refetch()}>{readableError(workers.error)}</Feedback>}
      {workers.data && (workers.data.length ? <div className="table-scroll" tabIndex={0} role="region" aria-label="Danh sách worker">
        <p className="rr-scope">{workers.data.filter(item => item.status === 'IDLE' || item.status === 'BUSY').length} worker có heartbeat phục vụ checkpoint trong danh sách gần đây.</p>
        <table><thead><tr><th>Worker</th><th>Runtime</th><th>Trạng thái</th><th>Heartbeat gần nhất</th></tr></thead>
          <tbody>{workers.data.map(item => <tr key={item.id}><td><code>{item.id}</code></td><td>{item.runtime}</td>
            <td><JobStatus status={item.status} />{item.error_code && <small>{item.error_code}</small>}</td><td>{formatDate(item.heartbeat_at)}</td>
          </tr>)}</tbody>
        </table>
      </div> : <Empty>Chưa nhận heartbeat của worker.</Empty>)}
    </section>
  </>
}

export function JobMonitoringPage() {
  const [status, setStatus] = useState<State>()
  const [trail, setTrail] = useState<string[]>([])
  const jobs = useQuery({
    queryKey: ['admin', 'jobs', status, trail.at(-1)], refetchInterval: 8_000,
    queryFn: async ({ signal }) => (await api.GET('/api/v1/admin/jobs', { params: { query: { status, cursor: trail.at(-1) } }, signal })).data!,
  })
  return <>
    <PageHeading caption="Quản trị" title="Job Monitoring" description="Theo dõi hàng đợi, lần xử lý và lỗi vận hành." />
    {jobs.data && <div className="rr-stat-grid">{states.map(state => <button className="panel rr-stat monitor-filter" type="button" aria-pressed={state === status} key={state}
      onClick={() => { setStatus(status === state ? undefined : state); setTrail([]) }}><span>{stateNames[state]}</span><strong>{jobs.data.counts[state] ?? 0}</strong></button>)}</div>}
    <section className="panel panel-padded rr-section">
      <Field id="admin-job-state" label="Trạng thái"><select id="admin-job-state" value={status ?? ''} onChange={event => { setStatus(states.find(state => state === event.target.value)); setTrail([]) }}>
        <option value="">Tất cả</option>{states.map(state => <option key={state} value={state}>{stateNames[state]}</option>)}
      </select></Field>
      {jobs.isPending && <Loading />}
      {jobs.isError && <Feedback retry={() => void jobs.refetch()}>{readableError(jobs.error)}</Feedback>}
      {jobs.data && (jobs.data.items.length ? <>
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Tác vụ vận hành">
          <table><thead><tr><th>Mã tác vụ</th><th>Trạng thái</th><th>Lần chạy / phục hồi</th><th>Thời gian</th><th>Lỗi</th></tr></thead>
            <tbody>{jobs.data.items.map(job => <tr key={job.id}><td><code>{job.id}</code></td><td><JobStatus status={job.status} /></td>
              <td>{job.attempts} / {job.recovery_events}</td><td>{formatDate(job.created_at)}{job.duration_ms !== null && <small>{Math.round(job.duration_ms)} ms</small>}</td>
              <td>{job.error_code ?? '—'}</td></tr>)}</tbody>
          </table>
        </div>
        <div className="pager">
          <Button variant="outline" disabled={!trail.length} onClick={() => setTrail(old => old.slice(0, -1))}>Trang trước</Button>
          <Button variant="outline" disabled={!jobs.data.next_cursor} onClick={() => { if (jobs.data.next_cursor) setTrail(old => [...old, jobs.data.next_cursor!]) }}>Trang sau</Button>
        </div>
      </> : <Empty>Không có tác vụ theo bộ lọc.</Empty>)}
    </section>
  </>
}
