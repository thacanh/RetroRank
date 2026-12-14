import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowDownToLine, ArrowLeft, CircleStop, Clock3 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api, readableError } from '@/api/client'
import { Empty, Feedback, Field, formatDate, Loading, PageHeading } from '@/components/shared'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { RankingAnalysis } from './analysis'
import { activeJob, armNames, modelLabel, stateNames, type Job, type State } from './data'

export const states: State[] = ['QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'CANCELLED']

export function JobStatus({ status }: { status: string }) {
  return <Badge tone={status === 'SUCCEEDED' || status === 'AVAILABLE' ? 'good' : ['FAILED', 'INCOMPATIBLE', 'OFFLINE'].includes(status) ? 'attention' : 'blue'}>{stateNames[status] ?? status}</Badge>
}

function isUUID(value: string) {
  return /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(value)
}

export function HistoryPage() {
  const [url] = useSearchParams()
  const defaultStatus: State | undefined = url.get('status') === 'SUCCEEDED' ? 'SUCCEEDED' : undefined
  const [filters, setFilters] = useState<{ status?: State; job_id?: string; model_id?: number; reaction_id?: number; after?: string; before?: string }>({ status: defaultStatus })
  const [trail, setTrail] = useState<string[]>([])
  const [error, setError] = useState('')
  const models = useQuery({
    queryKey: ['checkpoint', 'models'],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/models', { signal })).data!,
  })
  const page = useQuery({
    queryKey: ['checkpoint', 'history', filters, trail.at(-1)],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/jobs', { params: { query: { ...filters, cursor: trail.at(-1) } }, signal })).data!,
    refetchInterval: 10_000,
  })

  function filter(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const fields = new FormData(event.currentTarget)
    const id = String(fields.get('job') ?? '').trim()
    if (id && !isUUID(id)) { setError('Mã tác vụ phải có định dạng UUID.'); return }
    const after = String(fields.get('after') ?? '')
    const before = String(fields.get('before') ?? '')
    if (after && before && after > before) { setError('Ngày bắt đầu phải trước ngày kết thúc.'); return }
    const state = String(fields.get('status') ?? '')
    const model = Number(fields.get('model'))
    const reaction = String(fields.get('reaction') ?? '')
    setError('')
    setTrail([])
    setFilters({
      job_id: id || undefined, status: states.find(value => value === state), model_id: model || undefined,
      reaction_id: reaction ? Number(reaction) : undefined,
      after: after ? new Date(after + 'T00:00:00').toISOString() : undefined,
      before: before ? new Date(before + 'T23:59:59.999').toISOString() : undefined,
    })
  }

  return <>
    <PageHeading caption="Nghiên cứu" title="Lịch sử dự đoán" description="Theo dõi tác vụ checkpoint thuộc tài khoản hiện tại." />
    <section className="panel panel-padded rr-section">
      <form className="rr-controls filter-form" onSubmit={filter}>
        <Field id="jobs-id" label="Mã tác vụ" error={error}><Input name="job" id="jobs-id" maxLength={36} /></Field>
        <Field id="jobs-state" label="Trạng thái"><select name="status" id="jobs-state" defaultValue={defaultStatus || ''}><option value="">Tất cả</option>{states.map(state => <option key={state} value={state}>{stateNames[state]}</option>)}</select></Field>
        <Field id="jobs-model" label="Model"><select name="model" id="jobs-model"><option value="">Tất cả</option>{models.data?.filter(model => model.verified_inputs).map(model => <option key={model.id} value={model.id}>{modelLabel(model)}</option>)}</select></Field>
        <Field id="jobs-reaction" label="Mã phản ứng"><Input name="reaction" id="jobs-reaction" type="number" min={0} max={4294967295} step={1} /></Field>
        <Field id="jobs-after" label="Từ ngày"><Input name="after" id="jobs-after" type="date" /></Field>
        <Field id="jobs-before" label="Đến ngày"><Input name="before" id="jobs-before" type="date" /></Field>
        <Button variant="outline" type="submit">Lọc tác vụ</Button>
      </form>
      {page.isPending && <Loading />}
      {page.isError && <Feedback retry={() => void page.refetch()}>{readableError(page.error)}</Feedback>}
      {page.data && (page.data.items.length ? <>
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Tác vụ cá nhân">
          <table><thead><tr><th>Tác vụ</th><th>Đầu vào</th><th>Model</th><th>Trạng thái</th><th>Ngày tạo</th></tr></thead>
            <tbody>{page.data.items.map(job => <tr key={job.id}>
              <td><Link to={'/jobs/' + job.id}>{job.id}</Link></td><td>#{job.reaction_id}<small>{job.pool} · Bản dữ liệu {job.release}</small></td>
              <td>{job.configuration.arms.map(arm => armNames[arm]).join(' / ')}<small>Seed {job.configuration.seed}</small></td>
              <td><JobStatus status={job.status} /></td><td>{formatDate(job.created_at)}</td>
            </tr>)}</tbody>
          </table>
        </div>
        <div className="pager">
          <Button variant="outline" disabled={!trail.length} onClick={() => setTrail(old => old.slice(0, -1))}>Trang trước</Button>
          <Button variant="outline" disabled={!page.data.next_cursor} onClick={() => { if (page.data.next_cursor) setTrail(old => [...old, page.data.next_cursor!]) }}>Trang sau</Button>
        </div>
      </> : <Empty>Không có tác vụ phù hợp. <Link to="/prediction">Tạo tác vụ checkpoint</Link>.</Empty>)}
    </section>
  </>
}

export function JobPage() {
  const { jobId = '' } = useParams()
  const navigate = useNavigate()
  const cache = useQueryClient()
  const key = ['checkpoint', 'job', jobId]
  const [confirm, setConfirm] = useState<'cancel' | 'hide'>()
  const [includeFeatures, setIncludeFeatures] = useState(false)
  const params = { path: { job_id: jobId } }
  const job = useQuery({
    queryKey: key,
    queryFn: async ({ signal }) => (await api.GET('/api/v1/jobs/{job_id}', { params, signal })).data!,
    refetchInterval: query => query.state.data && activeJob(query.state.data) ? 900 : false,
  })
  const events = useQuery({
    queryKey: [...key, 'events', job.data?.status],
    enabled: !!job.data,
    queryFn: async ({ signal }) => (await api.GET('/api/v1/jobs/{job_id}/events', { params, signal })).data!,
    refetchInterval: job.data && activeJob(job.data) ? 900 : false,
  })
  const results = useQuery({
    queryKey: [...key, 'results'],
    enabled: job.data?.status === 'SUCCEEDED',
    queryFn: async ({ signal }) => (await api.GET('/api/v1/jobs/{job_id}/results', { params, signal })).data!,
  })
  const action = useMutation({
    mutationFn: async (operation: 'hide' | 'cancel') => operation === 'hide'
      ? (await api.DELETE('/api/v1/jobs/{job_id}', { params })).data
      : (await api.POST('/api/v1/jobs/{job_id}/cancel', { params })).data,
    onSuccess: (result, operation) => {
      setConfirm(undefined)
      if (result) cache.setQueryData(key, result)
      void cache.invalidateQueries({ queryKey: ['checkpoint', 'history'] })
      void cache.invalidateQueries({ queryKey: key })
      if (operation === 'hide') void navigate('/history')
    },
  })

  const value: Job | undefined = job.data
  return <>
    <Link className="back-link" to="/history"><ArrowLeft size={16} />Lịch sử dự đoán</Link>
    <PageHeading caption="Checkpoint Inference" title={value ? 'Tác vụ phản ứng #' + value.reaction_id : 'Chi tiết tác vụ'} />
    {job.isPending && <Loading />}
    {job.isError && <Feedback retry={() => void job.refetch()}>{readableError(job.error)}</Feedback>}
    {value && <>
      <section className="panel panel-padded rr-section">
        <div className="rr-panel-title"><div><h2>Trạng thái tác vụ</h2><small>{value.id}</small></div><JobStatus status={value.status} /></div>
        <dl className="details-list">
          <div><dt>Phạm vi</dt><dd>{value.pool} · {value.configuration.protocol_id} · Bản dữ liệu {value.release}</dd></div>
          <div><dt>Model arm / seed</dt><dd>{value.configuration.arms.map(arm => armNames[arm]).join(' / ')} · {value.configuration.seed}</dd></div>
          <div><dt>Giai đoạn</dt><dd>{value.cancel_requested && activeJob(value) ? stateNames.CANCEL_REQUESTED : value.stage ? stateNames[value.stage] : stateNames[value.status]}</dd></div>
          <div><dt>Lần thực thi</dt><dd>{value.attempts}/{value.max_attempts}</dd></div>
        </dl>
        {value.error_message && <Feedback>{value.error_message}</Feedback>}
        {action.isError && <Feedback>{readableError(action.error)}</Feedback>}
        <div className="button-row">
          {activeJob(value) ? <Button variant="outline" disabled={value.cancel_requested || action.isPending} onClick={() => setConfirm('cancel')}><CircleStop />Hủy tác vụ</Button>
            : <Button variant="outline" disabled={action.isPending} onClick={() => setConfirm('hide')}>Ẩn khỏi lịch sử</Button>}
          {value.status === 'SUCCEEDED' && (['csv', 'json'] as const).map(fmt => <Button key={fmt} variant="outline" asChild><a href={'/api/v1/jobs/' + value.id + '/export?format=' + fmt + (includeFeatures ? '&include_features=true' : '')} download><ArrowDownToLine />{fmt.toUpperCase()}</a></Button>)}
          {value.status === 'SUCCEEDED' && <label className="feature-export-option"><input type="checkbox" checked={includeFeatures}
            onChange={event => setIncludeFeatures(event.target.checked)} /> Kèm đặc trưng đã lưu</label>}
          {results.data?.runs.length === 1 && <Button asChild variant="outline"><Link to={`/prediction?model=${results.data.runs[0].model_id}&reaction=${value.reaction_id}&release=${results.data.benchmark?.release_id ?? ''}`}>
            Dùng lại cấu hình</Link></Button>}
        </div>
        {confirm && <div className="confirm-box"><p>{confirm === 'hide' ? 'Ẩn tác vụ này khỏi lịch sử?' : 'Yêu cầu hủy tác vụ này?'}</p><div className="button-row">
          <Button onClick={() => action.mutate(confirm)} disabled={action.isPending}>Xác nhận</Button>
          <Button variant="outline" onClick={() => setConfirm(undefined)}>Quay lại</Button>
        </div></div>}
      </section>
      {value.status === 'SUCCEEDED' && <><h2 className="rr-scope">Ranking Analysis</h2>
        {results.isPending && <Loading />}{results.isError && <Feedback retry={() => void results.refetch()}>{readableError(results.error)}</Feedback>}
        {results.data && <RankingAnalysis result={results.data} />}
      </>}
      <section className="panel panel-padded rr-section">
        <div className="panel-heading"><span className="square-icon"><Clock3 /></span><div><h2>Nhật ký thực thi</h2><p>Các giai đoạn do worker ghi nhận.</p></div></div>
        {events.isPending && <Loading />}
        {events.isError && <Feedback retry={() => void events.refetch()}>{readableError(events.error)}</Feedback>}
        {events.data && <ol className="checkpoint-events">{events.data.items.map(event => <li key={event.id}><strong>{stateNames[event.event] ?? event.event}</strong> <small>{formatDate(event.created_at)} · Lần {event.attempt}</small></li>)}</ol>}
      </section>
    </>}
  </>
}
