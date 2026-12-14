import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, readableError } from '@/api/client'
import { Empty, Feedback, Loading, PageHeading, formatDate } from '@/components/shared'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { number } from '@/features/benchmark/data'

const statuses: Record<string, string> = {
  VERIFIED: 'Đã xác minh', DISCOVERED: 'Đã định danh', ACQUIRING: 'Đang xác minh', MISSING: 'Thiếu file', FAILED: 'Thất bại',
  IMPORTED: 'Đã nhập', NOT_IMPORTED: 'Chưa nhập', NOT_APPLICABLE: 'Ngoài phạm vi nhập',
  PUBLISHED: 'Đã công bố', SKIPPED: 'Không thay đổi', RUNNING: 'Đang chạy', INVALID: 'Không hợp lệ',
}

function StatusBadge({ value }: { value: string }) {
  return <Badge tone={['VERIFIED', 'IMPORTED', 'PUBLISHED'].includes(value) ? 'good' : value === 'FAILED' || value === 'INVALID' ? 'attention' : 'neutral'}>{statuses[value] ?? value}</Badge>
}

function usePages() {
  const [cursors, setCursors] = useState<number[]>([])
  return {
    cursor: cursors.at(-1),
    previous: () => setCursors(values => values.slice(0, -1)),
    next: (cursor: string) => setCursors(values => [...values, Number(cursor)]),
  }
}

function Pager({ pages, next }: { pages: ReturnType<typeof usePages>; next: string | null }) {
  if (!next && !pages.cursor) return null
  return <div className="pager"><Button variant="outline" disabled={!pages.cursor} onClick={pages.previous}>Trang trước</Button>
    <Button variant="outline" disabled={!next} onClick={() => next && pages.next(next)}>Trang sau</Button></div>
}

export function ArtifactsPage() {
  const files = usePages()
  const history = usePages()
  const artifacts = useQuery({
    queryKey: ['admin', 'artifacts', files.cursor],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/admin/artifacts', { params: { query: { cursor: files.cursor } }, signal })).data!,
  })
  const runs = useQuery({
    queryKey: ['admin', 'artifacts', 'runs', history.cursor],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/admin/artifacts/import-runs', { params: { query: { cursor: history.cursor } }, signal })).data!,
  })
  return <>
    <PageHeading caption="Quản trị" title="Artifact Registry" description="Theo dõi manifest, xác minh SHA-256 và lịch sử nhập dữ liệu nghiên cứu." />
    <section className="panel panel-padded rr-section">
      <div className="rr-panel-title"><div><h2>Artifact theo release</h2><p className="rr-scope">Trạng thái toàn vẹn file và trạng thái nhập được theo dõi riêng.</p></div>
        <Button asChild variant="outline"><Link to="/admin/models">Mở Model Registry</Link></Button></div>
      {artifacts.isPending && <Loading />}
      {artifacts.isError && <Feedback retry={() => void artifacts.refetch()}>{readableError(artifacts.error)}</Feedback>}
      {artifacts.data && (artifacts.data.items.length ? <>
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Danh mục artifact">
          <table><thead><tr><th>Artifact</th><th>Phiên bản / kích thước</th><th>Toàn vẹn</th><th>Nhập dữ liệu</th><th>Provenance</th></tr></thead>
            <tbody>{artifacts.data.items.map(item => <tr key={item.code + item.version}>
              <td>{item.filename}<small>{item.category}</small></td><td>{item.version}<small>{number(item.size_bytes)} byte</small></td>
              <td><StatusBadge value={item.verification_status} />{item.verified_at && <small>{formatDate(item.verified_at)}</small>}{item.error_code && <small>{item.error_code}</small>}</td>
              <td><StatusBadge value={item.import_status} /></td>
              <td><details><summary>SHA-256 và nguồn</summary><small>Dự kiến: <code>{item.expected_checksum}</code></small><small>Quan sát: <code>{item.observed_checksum ?? '—'}</code></small><small>{item.license} · {item.git_commit}</small><a href={item.source_url}>Tệp nguồn · {item.doi}</a></details></td>
            </tr>)}</tbody>
          </table>
        </div>
        <Pager pages={files} next={artifacts.data.next_cursor} />
      </> : <Empty>Registry chưa có manifest. Vận hành viên có thể chạy lệnh xác minh theo README.</Empty>)}
    </section>
    <section className="panel panel-padded rr-section">
      <h2>Lịch sử xác minh và nhập</h2>
      {runs.isPending && <Loading />}
      {runs.isError && <Feedback retry={() => void runs.refetch()}>{readableError(runs.error)}</Feedback>}
      {runs.data && (runs.data.items.length ? <>
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Lịch sử nhập">
          <table><thead><tr><th>Run / thao tác</th><th>Trạng thái</th><th>Bắt đầu</th><th>Thời lượng</th><th>Dòng công bố</th></tr></thead>
            <tbody>{runs.data.items.map(item => <tr key={item.id}>
              <td>#{item.id} · {item.operation}<small>Bản dữ liệu {item.version}</small></td><td><StatusBadge value={item.status} />{item.error_code && <small>{item.error_code}</small>}</td>
              <td>{formatDate(item.started_at)}</td><td>{item.duration_ms === null ? '—' : number(item.duration_ms) + ' ms'}</td>
              <td>{item.counts?.published == null ? '—' : number(item.counts.published)}</td>
            </tr>)}</tbody>
          </table>
        </div>
        <Pager pages={history} next={runs.data.next_cursor} />
      </> : <Empty>Chưa có lần chạy.</Empty>)}
    </section>
  </>
}
