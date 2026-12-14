import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, CircleCheck, Database, Layers3 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api, readableError } from '@/api/client'
import { Empty, Feedback, Field, Loading, PageHeading } from '@/components/shared'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { getCapabilities, modelLabel, stateNames } from './data'

export function PredictionPage() {
  const navigate = useNavigate()
  const cache = useQueryClient()
  const [url] = useSearchParams()
  const origin = url.get('reaction')
  const releaseParam = url.get('release')
  const linkedRelease = releaseParam && /^[1-9][0-9]{0,15}$/.test(releaseParam) ? releaseParam : undefined
  const fromBenchmark = origin !== null && /^[0-9]{1,10}$/.test(origin) && Number(origin) <= 4294967295
  const [modelId, setModel] = useState(() => fromBenchmark ? (url.get('model') ?? '') : '')
  const [autoSelect, setAutoSelect] = useState(fromBenchmark)
  const [search, setSearch] = useState<number | undefined>(() => fromBenchmark ? Number(origin) : undefined)
  const [cursor, setCursor] = useState<number>()
  const [selected, setSelected] = useState('')
  const [requestKey, setRequestKey] = useState(() => crypto.randomUUID())
  const capabilities = useQuery({ queryKey: ['checkpoint', 'capabilities'], queryFn: ({ signal }) => getCapabilities(signal), refetchInterval: 15_000 })
  const model = capabilities.data?.models.find(row => row.id === modelId && row.available)
  const compatible = useQuery({
    queryKey: ['checkpoint', 'inputs', model?.id, search, cursor],
    enabled: !!model,
    queryFn: async ({ signal }) => (await api.GET('/api/v1/models/{model_id}/inputs', { params: { path: { model_id: Number(model?.id) }, query: { reaction_id: search, cursor } }, signal })).data!,
  })
  const selection = selected || (autoSelect && search !== undefined && (!linkedRelease || model?.release_id === linkedRelease) && compatible.data?.items.length === 1
    ? compatible.data.items[0].benchmark_list_id : '')
  const submission = useMutation({
    mutationFn: async () => {
      if (!model || !selection || model.protocol !== 'primary') throw new Error('Chưa chọn cấu hình tương thích.')
      return (await api.POST('/api/v1/jobs', { params: { header: { 'Idempotency-Key': requestKey } }, body: {
        mode: 'checkpoint', benchmark_list_id: selection, protocol_id: model.protocol, seed: model.seed, arms: [model.arm],
      } })).data!
    },
    onSuccess: job => {
      cache.setQueryData(['checkpoint', 'job', job.id], job)
      void cache.invalidateQueries({ queryKey: ['checkpoint', 'history'] })
      void navigate('/jobs/' + job.id)
    },
  })

  function filter(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const raw = new FormData(event.currentTarget).get('reaction')
    setSearch(raw ? Number(raw) : undefined)
    setCursor(undefined)
    setSelected('')
    setAutoSelect(false)
    setRequestKey(crypto.randomUUID())
  }

  return <>
    <PageHeading caption="Nghiên cứu" title="Checkpoint Inference" description="Chấm điểm lại danh sách ứng viên có sẵn từ benchmark bằng checkpoint đã xác minh." />
    <div className="rr-mode"><Badge tone="blue">Checkpoint Inference</Badge><span>Historical · Primary · đầu vào benchmark cố định</span></div>
    {fromBenchmark && <p className="rr-scope">Đầu vào từ <Link to={'/benchmark/reactions/' + origin + (linkedRelease ? '?release=' + linkedRelease : '')}>Benchmark Replay #{origin}</Link>.</p>}
    {capabilities.isPending && <Loading />}
    {capabilities.isError && <Feedback retry={() => void capabilities.refetch()}>{readableError(capabilities.error)}</Feedback>}
    {capabilities.data && <section className="panel panel-padded rr-section">
      <div className="panel-heading"><span className="square-icon"><Layers3 /></span><div><h2>Model và protocol</h2><p>Chọn model tương thích trước khi tra phản ứng.</p></div></div>
      <Field id="checkpoint-model" label="Model">
        <select id="checkpoint-model" value={modelId} disabled={submission.isPending || !capabilities.data.checkpoint_available}
          onChange={event => { setModel(event.target.value); setSelected(''); setAutoSelect(false); setCursor(undefined); setRequestKey(crypto.randomUUID()) }}>
          <option value="">Chọn model</option>
          {capabilities.data.models.filter(item => item.pool === 'historical' && item.protocol === 'primary' && (item.status !== 'UNVERIFIED' || item.seed === 42)).map(item => <option key={item.id} value={item.id} disabled={!item.available}>{modelLabel(item)} · {stateNames[item.status]}</option>)}
        </select>
      </Field>
      {!capabilities.data.checkpoint_available && <Empty>{capabilities.data.reason === 'WORKER_UNAVAILABLE' ? 'Worker chưa có heartbeat tương thích.' : 'Chưa có checkpoint vượt qua xác minh.'}</Empty>}
      {capabilities.data.models.some(item => item.pool === 'historical' && item.seed === 42 && item.status === 'INCOMPATIBLE') && <p className="rr-scope">Baseline seed 42 chưa khả dụng do sai lệch thứ tự ứng viên và score khi đối chiếu.</p>}
      {model && <dl className="details-list">
        <div><dt>Research release</dt><dd>{model.version}</dd></div>
        <div><dt>Protocol nguồn</dt><dd>{model.source_protocol}</dd></div>
        <div><dt>Artifact xác minh</dt><dd><Badge tone="good"><CircleCheck size={14} /> SHA-256 đã xác minh</Badge></dd></div>
        <div><dt>Đầu vào tương thích</dt><dd>{model.verified_inputs?.toLocaleString('vi-VN')} phản ứng</dd></div>
      </dl>}
    </section>}
    {model && <section className="panel panel-padded rr-section">
      <div className="panel-heading"><span className="square-icon"><Database /></span><div><h2>Phản ứng benchmark</h2><p>Chỉ hiển thị bản ghi khớp với feature cache đã xác minh.</p></div></div>
      <form className="filter-form" onSubmit={filter}>
        <Field id="checkpoint-reaction" label="Mã phản ứng"><Input id="checkpoint-reaction" name="reaction" type="number" min={0} max={4294967295} step={1} defaultValue={search} /></Field>
        <Button variant="outline" type="submit">Tìm phản ứng</Button>
      </form>
      {compatible.isPending && <Loading />}
      {compatible.isError && <Feedback retry={() => void compatible.refetch()}>{readableError(compatible.error)}</Feedback>}
      {compatible.data && (compatible.data.items.length ? <>
        <Field id="checkpoint-input" label="Đầu vào đã xác minh"><select id="checkpoint-input" value={selection}
          disabled={submission.isPending} onChange={event => { setSelected(event.target.value); setAutoSelect(false); setRequestKey(crypto.randomUUID()) }}>
          <option value="">Chọn phản ứng</option>
          {compatible.data.items.map(item => <option key={item.benchmark_list_id} value={item.benchmark_list_id}>#{item.reaction_id} · {item.candidate_count} ứng viên</option>)}
        </select></Field>
        <div className="button-row">
          <Button type="button" disabled={!selection || submission.isPending} onClick={() => submission.mutate()}>Tạo tác vụ <ArrowRight /></Button>
          {!search && cursor && <Button variant="outline" onClick={() => { setCursor(undefined); setSelected('') }}>Trang đầu</Button>}
          {compatible.data.next_cursor && <Button variant="outline" onClick={() => { setCursor(Number(compatible.data.next_cursor)); setSelected('') }}>Trang sau</Button>}
        </div>
      </> : <Empty>Không có đầu vào tương thích với bộ lọc.</Empty>)}
      {submission.isError && <Feedback>{readableError(submission.error)}</Feedback>}
    </section>}
  </>
}
