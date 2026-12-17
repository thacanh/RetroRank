import { useMutation, useQuery } from '@tanstack/react-query'
import { ArrowUpRight } from 'lucide-react'
import { useState } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { api, readableError } from '@/api/client'
import type { components } from '@/api/schema'
import { canonicalizeDrawing, canonicalizeMolecule, Molecule } from '@/components/molecule'
import { Empty, Feedback, Field, Loading, PageHeading } from '@/components/shared'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { ArchivedComparison } from './comparison'
import { Drawing } from './drawing'
import { armNames, predictionTitle } from './labels'
import { CompactPoolDisclosure } from './pools'

const modes = [
  { value: 'name', label: 'Tên chất / IUPAC' },
  { value: 'drawing', label: 'Vẽ cấu trúc' },
  { value: 'smiles', label: 'SMILES' },
] as const
type Mode = typeof modes[number]['value']
type Compound = components['schemas']['Compound']
type Sample = components['schemas']['FrozenSample']
type Result = components['schemas']['StructureResult']

function samplePath(sample: Sample) {
  return `/samples/${sample.reaction_id}?release=${sample.release_id}`
}

function SavedSample({ sample, hasArchivedComparison }: { sample: Sample; hasArchivedComparison: boolean }) {
  const data = useQuery({
    queryKey: ['benchmark', 'reaction', sample.release_id, sample.reaction_id, 42],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/benchmark/reactions/{reaction_id}', {
      params: { path: { reaction_id: sample.reaction_id }, query: { release_id: Number(sample.release_id) } },
      signal,
    })).data!,
  })
  return <>
    {data.isPending && <Loading>Đang đọc mẫu đã lưu…</Loading>}
    {data.isError && <Feedback retry={() => void data.refetch()}>{readableError(data.error)}</Feedback>}
    {data.data && <>
      <Molecule smiles={data.data.recorded_reference} label="Tiền chất tham chiếu đã lưu" />
      <CompactPoolDisclosure lists={data.data.lists} />
      {!hasArchivedComparison && <Button asChild variant="outline"><Link to={samplePath(sample)}>Mở chi tiết mẫu <ArrowUpRight /></Link></Button>}
    </>}
  </>
}

type LiveOrder = 'generator_rank' | 'baseline_rank' | 'augmented_rank'

function formatShift(shift: number) {
  return shift > 0 ? `+${shift}` : String(shift)
}

function PredictionResult({ result }: { result: Result }) {
  const matches = result.samples ?? []
  const [selected, setSelected] = useState('')
  const [liveOrder, setLiveOrder] = useState<LiveOrder>('generator_rank')
  const [selectedRank, setSelectedRank] = useState(1)
  const sample = matches.length === 1 ? matches[0] : matches.find(row => samplePath(row) === selected)
  const liveCandidates = (result.live_candidates ?? []).map((item, idx) => ({
    ...item,
    generator_rank: item.generator_rank ?? idx + 1,
  }))
  const hasRerank = liveCandidates.some(item => item.baseline_rank != null && item.augmented_rank != null)
  const orderedLive = [...liveCandidates].sort((left, right) => {
    const a = left[liveOrder] ?? left.generator_rank
    const b = right[liveOrder] ?? right.generator_rank
    return a - b || left.generator_rank - right.generator_rank
  })
  const activeLive = orderedLive.find(item => item.generator_rank === selectedRank) ?? orderedLive[0]
  const selectedPrecursors = activeLive?.precursors ?? []
  const title = {
    BENCHMARK_REPLAY: 'Mẫu đã có',
    LIVE_MODEL: 'Kết quả dự đoán',
    MODEL_NO_CANDIDATE: 'Không tìm thấy phương án tiền chất',
  }[result.source]
  return <section className="panel panel-padded rr-section" aria-labelledby="structure-result-title">
    <h2 id="structure-result-title">{title}</h2>
    {result.archive_status !== 'AVAILABLE' && <p className="rr-scope">Kho kết quả nghiên cứu chưa sẵn sàng trên máy chủ.</p>}
    {result.source === 'BENCHMARK_REPLAY' && <>
      <p className="rr-scope">Thứ hạng và điểm đọc từ bản phát hành nghiên cứu.</p>
      {result.archived_rankings?.map(saved => <ArchivedComparison key={saved.reaction_id} result={saved} showLink />)}
      {matches.length > 1 && <Field id="structure-sample" label="Chọn mẫu khớp cấu trúc">
        <select id="structure-sample" value={selected} onChange={event => setSelected(event.target.value)}>
          <option value="">Chọn phản ứng</option>
          {matches.map(row => <option key={samplePath(row)} value={samplePath(row)}>#{row.reaction_id} · Bản {row.release}</option>)}
        </select>
      </Field>}
      {sample && <>
        <Badge tone="blue">Phản ứng #{sample.reaction_id} · Bản {sample.release}</Badge>
        <SavedSample sample={sample} hasArchivedComparison={!!result.archived_rankings?.some(
          row => row.reaction_id === sample.reaction_id && row.release === sample.release,
        )} />
      </>}
    </>}
    {result.source === 'LIVE_MODEL' && <>
      <div className="button-row">
        <Badge tone="blue">Dự đoán trực tiếp · AiZynthFinder USPTO</Badge>
        {hasRerank && <Badge tone="neutral">Xếp hạng lại trực tiếp · {result.rerank_bundle ?? 'historical-primary-42'}</Badge>}
      </div>
      <p className="rr-scope">
        Hiển thị {liveCandidates.length} phương án tiền chất một bước do AiZynthFinder sinh trực tiếp
        {hasRerank ? ' và được xếp hạng lại bằng mô hình cơ sở (2D) cùng mô hình Uni-Mol.' : ' theo điểm mẫu phản ứng.'}
      </p>
      {hasRerank && <Field id="live-rerank-order" label="Sắp xếp ứng viên theo">
        <select id="live-rerank-order" value={liveOrder} onChange={event => setLiveOrder(event.target.value as LiveOrder)}>
          <option value="generator_rank">Hạng gốc của bộ sinh (AiZynthFinder)</option>
          <option value="baseline_rank">{armNames.baseline}</option>
          <option value="augmented_rank">{armNames.augmented}</option>
        </select>
      </Field>}
      <div className="table-scroll" tabIndex={0} role="region" aria-label="Ứng viên từ AiZynthFinder">
        <table>
          <thead>
            <tr>
              <th>Ứng viên</th>
              <th>Hạng gốc</th>
              <th>Điểm AiZynthFinder</th>
              <th>{armNames.baseline}</th>
              <th>{armNames.augmented}</th>
              {hasRerank && <th>Dịch chuyển (Uni-Mol)</th>}
            </tr>
          </thead>
          <tbody>{orderedLive.map(item => {
            const smiles = item.precursors.map(precursor => precursor.smiles).join('.')
            const shift = item.augmented_rank != null ? item.generator_rank - item.augmented_rank : null
            return <tr key={smiles}>
              <td>
                <Button type="button" variant="outline" aria-pressed={activeLive?.generator_rank === item.generator_rank}
                  onClick={() => setSelectedRank(item.generator_rank)}>
                  Xem ứng viên {item.generator_rank}
                </Button>
                {' · '}{item.precursors.length} thành phần<br /><code className="rr-smiles">{smiles}</code>
              </td>
              <td>#{item.generator_rank}</td>
              <td>{item.policy_score.toPrecision(7)}</td>
              <td>
                {item.baseline_rank != null && item.baseline_score != null
                  ? <>#{item.baseline_rank}<br /><small>{item.baseline_score.toPrecision(7)}</small></>
                  : 'Chưa chạy'}
              </td>
              <td>
                {item.augmented_rank != null && item.augmented_score != null
                  ? <>#{item.augmented_rank}<br /><small>{item.augmented_score.toPrecision(7)}</small></>
                  : 'Chưa chạy'}
              </td>
              {hasRerank && <td>{shift != null ? formatShift(shift) : '—'}</td>}
            </tr>
          })}</tbody>
        </table>
      </div>
      <p className="rr-scope">
        {hasRerank
          ? 'Hạng 1 là cao nhất; dịch chuyển bằng hạng gốc trừ hạng Uni-Mol. Điểm chỉ dùng để xếp thứ tự trong từng mô hình, chưa hiệu chỉnh thành xác suất. Đây là suy luận trực tiếp trên danh sách mới của AiZynthFinder (tách biệt với kết quả công bố đã kiểm định và có thể chịu lệch phân phối điểm ưu tiên).'
          : 'AiZynthFinder chấm điểm từng mẫu phản ứng. Hai mô hình xếp hạng của nghiên cứu chưa được áp dụng cho danh sách vừa tạo.'}
      </p>
      <div className="molecule-grid rr-section">{selectedPrecursors.map((item, index) =>
        <Molecule key={item.smiles + ':' + index} smiles={item.smiles} label={item.name} />)}</div>
      <details>
        <summary>Nguồn gốc mô hình và mã SHA-256</summary>
        <p>AiZynthFinder USPTO: <code className="rr-smiles">{result.model_sha256}</code></p>
        {result.baseline_checkpoint_sha256 && <p>{armNames.baseline}: <code className="rr-smiles">{result.baseline_checkpoint_sha256}</code></p>}
        {result.augmented_checkpoint_sha256 && <p>{armNames.augmented}: <code className="rr-smiles">{result.augmented_checkpoint_sha256}</code></p>}
        {result.rerank_version && <p>Phiên bản xếp hạng lại: <code className="rr-smiles">{result.rerank_version}</code>{result.rerank_ms != null ? ` · ${result.rerank_ms.toFixed(1)} ms` : ''}</p>}
      </details>
    </>}
    {result.source === 'MODEL_NO_CANDIDATE' && <>
      <Badge tone="neutral">Dự đoán trực tiếp · AiZynthFinder USPTO</Badge>
      <Empty>AiZynthFinder không tìm thấy phương án tiền chất phù hợp từ bộ mẫu phản ứng USPTO cho cấu trúc này.</Empty>
    </>}
  </section>
}

export function PrecursorPredictionPage() {
  const [params] = useSearchParams()
  const state = useLocation().state as { smiles?: unknown } | null
  const carriedSmiles = typeof state?.smiles === 'string' ? state.smiles : ''
  const sampleId = params.get('sample') ?? params.get('reaction')
  const release = Number(params.get('release')) || undefined
  const [useLinkedSample, setUseLinkedSample] = useState(sampleId !== null)
  const [mode, setMode] = useState<Mode>(carriedSmiles ? 'smiles' : 'name')
  const [text, setText] = useState(carriedSmiles)
  const [draft, setDraft] = useState<{ name: string; smiles: string }>()
  const [invalid, setInvalid] = useState(false)
  const linked = useQuery({
    queryKey: ['structures', 'linked', sampleId, release],
    enabled: useLinkedSample && sampleId !== null && /^\d{1,10}$/.test(sampleId),
    queryFn: async ({ signal }) => (await api.GET('/api/v1/benchmark/reactions/{reaction_id}', {
      params: { path: { reaction_id: Number(sampleId) }, query: { release_id: release } }, signal,
    })).data!,
  })
  const input = draft ?? (useLinkedSample && linked.data ? { name: 'Sản phẩm mẫu #' + linked.data.reaction_id, smiles: linked.data.canonical_product } : undefined)
  const analyze = useMutation({
    mutationFn: async (canonical: string) => (await api.POST('/api/v1/structures/predict', {
      body: { canonical_product: canonical },
    })).data!,
  })
  const names = useMutation({
    mutationFn: async (name: string) => (await api.POST('/api/v1/structures/resolve', { body: { name } })).data!,
  })
  const structure = useMutation({
    mutationFn: async (candidate: { value: string; name: string; drawing?: boolean }) => {
      const canonicalize = candidate.drawing ? canonicalizeDrawing : canonicalizeMolecule
      const smiles = await canonicalize(candidate.value)
      return smiles ? { name: candidate.name, smiles } : null
    },
    onSuccess: candidate => {
      setInvalid(!candidate)
      if (candidate) setDraft(candidate)
    },
  })
  const busy = names.isPending || structure.isPending || analyze.isPending

  function clearInput() {
    setUseLinkedSample(false)
    setDraft(undefined)
    setInvalid(false)
    analyze.reset()
    structure.reset()
  }

  function choose(compound: Compound) {
    clearInput()
    structure.mutate({ value: compound.smiles, name: compound.name })
  }

  return <>
    <PageHeading caption="Tổng hợp ngược" title={predictionTitle}
      description="Nhập tên, vẽ hoặc dán cấu trúc sản phẩm để tra kết quả đã lưu hoặc yêu cầu AiZynthFinder dự đoán tiền chất." />
    {useLinkedSample && linked.isLoading && <Loading>Đang lấy cấu trúc mẫu…</Loading>}
    {useLinkedSample && linked.isError && <Feedback>{readableError(linked.error)}</Feedback>}
    <section className="panel panel-padded rr-section" aria-label="Nhập sản phẩm">
      <div className="button-row">
        {modes.map(({ value, label }) => <Button key={value} type="button" aria-pressed={mode === value}
          disabled={busy} variant={mode === value ? 'default' : 'outline'} onClick={() => {
            if (mode === value) return
            setMode(value)
            setText('')
            clearInput()
            names.reset()
          }}>{label}</Button>)}
      </div>
      {mode !== 'drawing' ? <form className="filter-form" onSubmit={event => {
        event.preventDefault()
        const value = text.trim()
        if (!value) return
        clearInput()
        if (mode === 'name') names.mutate(value)
        else structure.mutate({ value, name: 'Sản phẩm đã nhập' })
      }}>
        <Field id="structure-input" label={mode === 'name' ? 'Tên thông dụng hoặc IUPAC' : 'SMILES của sản phẩm'}>
          <Input id="structure-input" value={text} disabled={busy} maxLength={mode === 'name' ? 160 : 1024}
            placeholder={mode === 'name' ? 'Ví dụ: ethyl ethanoate' : undefined}
            onChange={event => { setText(event.target.value); clearInput(); names.reset() }}
            autoComplete="off" spellCheck={false} required />
        </Field>
        <Button type="submit" disabled={busy || text.trim().length < (mode === 'name' ? 2 : 1)}>
          {mode === 'name' ? 'Tìm cấu trúc' : 'Kiểm tra cấu trúc'}
        </Button>
      </form> : <Drawing disabled={busy} onStructure={value => {
        clearInput()
        structure.mutate({ value, name: 'Sản phẩm đã vẽ', drawing: true })
      }} />}
      {mode === 'name' && <p className="rr-scope">RetroRank dùng PubChem khi chưa có tên trong danh mục. Chọn đúng cấu trúc trước khi dự đoán.</p>}
      {names.isPending && <Loading>Đang tìm cấu trúc…</Loading>}
      {names.isError && <Feedback>{readableError(names.error)}</Feedback>}
      {names.data?.length === 0 && <Empty>Không tìm thấy tên chất. Thử tên IUPAC, vẽ hoặc nhập SMILES.</Empty>}
      {!!names.data?.length && <div className="button-row" role="group" aria-label="Cấu trúc tìm thấy">
        {names.data.map(item => <Button type="button" variant="outline" disabled={busy} key={item.cid ?? item.smiles}
          onClick={() => choose(item)}>{item.name}{item.cid ? ` · CID ${item.cid}` : ''}</Button>)}
      </div>}
      {structure.isPending && <Loading>Đang kiểm tra cấu trúc…</Loading>}
      {structure.isError && <Feedback>Không chuẩn hóa được cấu trúc. Vui lòng thử lại.</Feedback>}
      {invalid && <Feedback>Cấu trúc không hợp lệ. Kiểm tra nguyên tử và liên kết rồi thử lại.</Feedback>}
    </section>
    {input && <section className="panel panel-padded rr-section">
      <Molecule smiles={input.smiles} label={input.name} />
      <Button type="button" disabled={busy} onClick={() => analyze.mutate(input.smiles)}>Dự đoán tiền chất</Button>
    </section>}
    {analyze.isPending && <Loading>Đang tra mẫu hoặc dự đoán tiền chất…</Loading>}
    {analyze.isError && <Feedback>{readableError(analyze.error)}</Feedback>}
    {analyze.data && <PredictionResult key={analyze.submittedAt} result={analyze.data} />}
  </>
}
