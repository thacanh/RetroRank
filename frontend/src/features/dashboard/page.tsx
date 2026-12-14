import { useQuery } from '@tanstack/react-query'
import { Activity, ArrowUpRight, Database, Fingerprint, FlaskConical, ShieldCheck } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api, ApiError, readableError } from '@/api/client'
import { useCurrentUser } from '@/app/shell'
import { researchNav } from '@/app/navigation'
import { Empty, Feedback, formatDate, Loading, PageHeading } from '@/components/shared'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { getOverview, number } from '@/features/benchmark/data'
import { getCapabilities, stateNames } from '@/features/jobs/data'

export function Dashboard() {
  const user = useCurrentUser()
  const ready = useQuery({
    queryKey: ['health'],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/health/ready', { signal })).data,
    refetchInterval: 30_000,
  })
  const benchmark = useQuery({
    queryKey: ['benchmark', 'overview'],
    queryFn: ({ signal }) => getOverview(signal),
    retry: false,
    staleTime: 60_000,
  })
  const checkpoint = useQuery({
    queryKey: ['checkpoint', 'capabilities'],
    queryFn: ({ signal }) => getCapabilities(signal),
    refetchInterval: 15_000,
  })
  const recent = useQuery({
    queryKey: ['checkpoint', 'history', 'recent'], refetchInterval: 15_000,
    queryFn: async ({ signal }) => (await api.GET('/api/v1/jobs', { params: { query: { limit: 3 } }, signal })).data!,
  })
  const model = checkpoint.data?.models.find(row => row.available)
  return <>
    <PageHeading caption="Không gian làm việc" title="Tổng quan" description={'Xin chào, ' + user.display_name + '.'} />
    <section aria-label="Tình trạng tài khoản và ứng dụng" className="overview-grid">
      <div className="panel overview-item"><span className="square-icon"><Fingerprint /></span><h2>Phiên đăng nhập</h2><Badge tone="good">Đang hoạt động</Badge></div>
      <div className="panel overview-item"><span className="square-icon"><ShieldCheck /></span><h2>Quyền truy cập</h2><Badge tone="blue">{user.role === 'ADMIN' ? 'Quản trị viên' : 'Người dùng'}</Badge></div>
      <div className="panel overview-item"><span className="square-icon"><Activity /></span><h2>Dịch vụ ứng dụng</h2>{ready.isPending ? <Loading /> : ready.isError ? <Feedback retry={() => void ready.refetch()}>{readableError(ready.error)}</Feedback> : <Badge tone="good">Sẵn sàng</Badge>}</div>
    </section>
    <section className="panel panel-padded" aria-labelledby="research-title">
      <div className="panel-heading"><span className="square-icon"><FlaskConical /></span><div><h2 id="research-title">Công cụ nghiên cứu</h2><p>Trạng thái khả dụng của các phân hệ.</p></div></div>
      <div className="research-tools">{researchNav.map(({ title, url, icon: Icon }) => <div key={title}><span><Icon size={17} aria-hidden="true" />{url ? <Link to={url}>{title}</Link> : title}</span>
        {url === '/benchmark' && benchmark.data
          ? <Badge tone="blue">v{benchmark.data.release.version} · {number(benchmark.data.release.counts.pools)} pools</Badge>
          : <Badge tone={url === '/prediction' && checkpoint.data?.checkpoint_available ? 'good' : 'neutral'}>{
            url === '/prediction' ? checkpoint.isPending ? 'Đang kiểm tra' : checkpoint.data?.checkpoint_available ? 'Worker sẵn sàng' : 'Chưa khả dụng'
              : url === '/benchmark' ? benchmark.isPending ? 'Đang kiểm tra' : 'Chưa khả dụng'
                : url ? 'Tác vụ của bạn' : 'Chưa khả dụng'
          }</Badge>}</div>)}</div>
      {benchmark.isError && !(benchmark.error instanceof ApiError && benchmark.error.status === 404) && <Feedback retry={() => void benchmark.refetch()}>{readableError(benchmark.error)}</Feedback>}
      {model && <p className="rr-scope">Checkpoint hiện có {model.verified_inputs?.toLocaleString('vi-VN')} đầu vào tương thích · {model.pool} · seed {model.seed}.</p>}
      {checkpoint.isError && <Feedback retry={() => void checkpoint.refetch()}>{readableError(checkpoint.error)}</Feedback>}
    </section>
    <section className="panel panel-padded rr-section" aria-labelledby="recent-jobs-title">
      <div className="rr-panel-title"><h2 id="recent-jobs-title">Tác vụ gần đây</h2><Link to="/history">Mở lịch sử <ArrowUpRight size={14} /></Link></div>
      {recent.isPending && <Loading />}
      {recent.isError && <Feedback retry={() => void recent.refetch()}>{readableError(recent.error)}</Feedback>}
      {recent.data && (recent.data.items.length ? <ul className="recent-job-list">{recent.data.items.map(job => <li key={job.id}>
        <Link to={'/jobs/' + job.id}>Phản ứng #{job.reaction_id}</Link><small>{formatDate(job.created_at)}</small>
        <Badge tone={job.status === 'SUCCEEDED' ? 'good' : 'neutral'}>{stateNames[job.status]}</Badge>
      </li>)}</ul> : <Empty>Chưa có tác vụ checkpoint.</Empty>)}
    </section>
    <section className="panel panel-padded profile-link">
      <div className="panel-heading"><span className="square-icon"><Database /></span><div><h2>Tài khoản và bảo mật</h2><p>Cập nhật tên hiển thị, mật khẩu hoặc thu hồi phiên.</p></div></div>
      <Button asChild variant="outline"><Link to="/account">Quản lý tài khoản <ArrowUpRight /></Link></Button>
    </section>
  </>
}
