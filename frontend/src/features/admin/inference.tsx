import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api, readableError } from '@/api/client'
import type { components } from '@/api/schema'
import { Empty, Feedback, Field, formatDate, Loading, PageHeading } from '@/components/shared'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { armNames, poolLabel, trainingSeedLabel } from '@/features/structures/labels'

type State = components['schemas']['JobView']['status']
const states: State[] = ['QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'CANCELLED']
const stateNames: Record<string, string> = {
  QUEUED: 'Đang chờ', RUNNING: 'Đang chạy', SUCCEEDED: 'Hoàn thành', FAILED: 'Thất bại',
  CANCELLED: 'Đã hủy', AVAILABLE: 'Sẵn sàng', VERIFIED: 'Đã xác minh',
  INCOMPATIBLE: 'Chưa đạt đối chiếu', UNVERIFIED: 'Chưa xác minh',
  IDLE: 'Đang chờ việc', BUSY: 'Đang xử lý', OFFLINE: 'Mất tín hiệu',
  STOPPED: 'Đã dừng', UNAVAILABLE: 'Chưa khả dụng',
}

function JobStatus({ status }: { status: string }) {
  return <Badge tone={status === 'SUCCEEDED' || status === 'AVAILABLE' ? 'good' : ['FAILED', 'INCOMPATIBLE', 'OFFLINE'].includes(status) ? 'attention' : 'blue'}>{stateNames[status] ?? status}</Badge>
}

export function ModelRegistryPage() {
  const [scope, setScope] = useState('reviewed')
  const models = useQuery({
    queryKey: ['admin', 'models'],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/admin/models', { signal })).data!,
    refetchInterval: 15_000,
  })
  const items = models.data?.filter(item => scope === 'all' || item.status !== 'UNVERIFIED') ?? []
  return <>
    <PageHeading caption="Quản trị" title="Danh mục mô hình" description="Phiên bản mô hình, phạm vi xác minh và khả năng thực thi." />
    <section className="panel panel-padded rr-section">
      <Field id="registry-scope" label="Phạm vi hiển thị"><select id="registry-scope" value={scope} onChange={event => setScope(event.target.value)}>
        <option value="reviewed">Đã đánh giá</option><option value="all">Tất cả mô hình đã nhập</option>
      </select></Field>
      {models.isPending && <Loading />}
      {models.isError && <Feedback retry={() => void models.refetch()}>{readableError(models.error)}</Feedback>}
      {models.data && (items.length ? <div className="table-scroll" tabIndex={0} role="region" aria-label="Danh mục mô hình">
        <table><thead><tr><th>Mô hình</th><th>Phạm vi</th><th>Đối chiếu</th><th>Đầu vào ứng dụng</th><th>Trạng thái</th><th>Mã băm và đặc trưng</th></tr></thead>
          <tbody>{items.map(item => <tr key={item.id}>
            <td>{armNames[item.arm]}<small>#{item.id} · Bản dữ liệu {item.version} · {trainingSeedLabel}: {item.seed}</small><small>{item.family ?? 'Chưa xác minh họ mô hình'}</small></td>
            <td>{poolLabel(item.pool)} · {item.protocol}<small>{item.source_protocol}</small><small>{item.input_dim ? item.input_dim + ' đặc trưng' : 'Chưa xác minh lược đồ đặc trưng'}</small></td>
            <td>{item.agreement ? <details><summary>{item.agreement.reactions.toLocaleString('vi-VN')} phản ứng đối chứng</summary>
              <small>Phản ứng được tập lịch sử bao phủ · {formatDate(item.agreement.verified_at)}</small>
              <small>Khớp toàn bộ thứ tự {item.agreement.full_order_matches}/{item.agreement.reactions}</small>
              <small>Khớp hạng tham chiếu {item.agreement.reference_rank_matches}/{item.agreement.reactions}</small>
              <small>Điểm trong ngưỡng sai số {item.agreement.scores_inside_tolerance}/{item.agreement.scores}</small>
              <small>{item.agreement.score_tolerance}</small>
            </details> : '—'}</td>
            <td>{item.verified_inputs?.toLocaleString('vi-VN') ?? '—'}{item.verified_inputs != null && <small>Bộ rút gọn khớp dữ liệu đã lưu</small>}</td>
            <td><JobStatus status={item.status} />{item.reason && <small>{item.reason === 'MODEL_PARITY_FAILED' ? 'Lệch thứ tự hoặc điểm đã lưu' : item.reason === 'WORKER_UNAVAILABLE' ? 'Thiếu tín hiệu từ tiến trình tương thích' : 'Chưa xác minh'}</small>}</td>
            <td>{item.checkpoint_sha256 ? <details><summary>SHA-256 và thứ tự đặc trưng</summary><small>Tệp trạng thái mô hình <code>{item.checkpoint_sha256}</code></small>
              <small>Bộ chuẩn hóa <code>{item.normalizer_sha256}</code></small><small>Đặc trưng đã lưu <code>{item.cache_sha256}</code></small><small>{item.feature_columns.join(', ')}</small>
            </details> : '—'}</td>
          </tr>)}</tbody>
        </table>
      </div> : <Empty>Chưa có mô hình trong phạm vi hiển thị.</Empty>)}
    </section>
  </>
}

export function WorkerMonitoringPage() {
  const workers = useQuery({
    queryKey: ['admin', 'workers'], refetchInterval: 8_000,
    queryFn: async ({ signal }) => (await api.GET('/api/v1/admin/workers', { signal })).data!,
  })
  return <>
    <PageHeading caption="Quản trị" title="Giám sát tiến trình nền" description="Trạng thái được xác định từ tín hiệu định kỳ của tiến trình xử lý." />
    <section className="panel panel-padded rr-section">
      {workers.isPending && <Loading />}
      {workers.isError && <Feedback retry={() => void workers.refetch()}>{readableError(workers.error)}</Feedback>}
      {workers.data && (workers.data.length ? <div className="table-scroll" tabIndex={0} role="region" aria-label="Danh sách tiến trình nền">
        <p className="rr-scope">{workers.data.filter(item => item.status === 'IDLE' || item.status === 'BUSY').length} tiến trình nền vẫn gửi tín hiệu định kỳ.</p>
        <table><thead><tr><th>Tiến trình</th><th>Môi trường thực thi</th><th>Trạng thái</th><th>Tín hiệu gần nhất</th></tr></thead>
          <tbody>{workers.data.map(item => <tr key={item.id}><td><code>{item.id}</code></td><td>{item.runtime}</td>
            <td><JobStatus status={item.status} />{item.error_code && <small>{item.error_code}</small>}</td><td>{formatDate(item.heartbeat_at)}</td>
          </tr>)}</tbody>
        </table>
      </div> : <Empty>Chưa nhận tín hiệu từ tiến trình nền.</Empty>)}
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
    <PageHeading caption="Quản trị" title="Giám sát tác vụ" description="Theo dõi hàng đợi, lần xử lý và lỗi vận hành." />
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
