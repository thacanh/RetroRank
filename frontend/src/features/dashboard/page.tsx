import { useQuery } from '@tanstack/react-query'
import { Activity, ArrowUpRight, Database, Fingerprint, FlaskConical, ShieldCheck } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api, readableError } from '@/api/client'
import { useCurrentUser } from '@/app/shell'
import { researchNav } from '@/app/navigation'
import { Feedback, Loading, PageHeading } from '@/components/shared'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'

export function Dashboard() {
  const user = useCurrentUser()
  const ready = useQuery({
    queryKey: ['health'],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/health/ready', { signal })).data,
    refetchInterval: 30_000,
  })
  return <>
    <PageHeading caption="Không gian làm việc" title="Tổng quan" description={'Xin chào, ' + user.display_name + '.'} />
    <section aria-label="Tình trạng tài khoản và ứng dụng" className="overview-grid">
      <div className="panel overview-item"><span className="square-icon"><Fingerprint /></span><h2>Phiên đăng nhập</h2><Badge tone="good">Đang hoạt động</Badge></div>
      <div className="panel overview-item"><span className="square-icon"><ShieldCheck /></span><h2>Quyền truy cập</h2><Badge tone="blue">{user.role === 'ADMIN' ? 'Quản trị viên' : 'Người dùng'}</Badge></div>
      <div className="panel overview-item"><span className="square-icon"><Activity /></span><h2>Dịch vụ ứng dụng</h2>{ready.isPending ? <Loading /> : ready.isError ? <Feedback retry={() => void ready.refetch()}>{readableError(ready.error)}</Feedback> : <Badge tone="good">Sẵn sàng</Badge>}</div>
    </section>
    <section className="panel panel-padded" aria-labelledby="research-title">
      <div className="panel-heading"><span className="square-icon"><FlaskConical /></span><div><h2 id="research-title">Công cụ nghiên cứu</h2><p>Trạng thái khả dụng của các phân hệ.</p></div></div>
      <div className="research-tools">{researchNav.map(({ title, url, icon: Icon }) => <div key={title}><span><Icon size={17} aria-hidden="true" /><Link to={url}>{title}</Link></span>
        <Badge tone={url === '/live-prediction' ? 'good' : 'neutral'}>{url === '/live-prediction' ? 'Nhập tên hoặc vẽ' : 'Dữ liệu đã lưu'}</Badge>
      </div>)}</div>
    </section>
    <section className="panel panel-padded profile-link">
      <div className="panel-heading"><span className="square-icon"><Database /></span><div><h2>Tài khoản và bảo mật</h2><p>Cập nhật tên hiển thị, mật khẩu hoặc thu hồi phiên.</p></div></div>
      <Button asChild variant="outline"><Link to="/account">Quản lý tài khoản <ArrowUpRight /></Link></Button>
    </section>
  </>
}
