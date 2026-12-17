import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Activity, Archive, ArrowLeft, ArrowUpRight, ClipboardList, Database, Search, UsersRound } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, readableError } from '@/api/client'
import type { components } from '@/api/schema'
import { Empty, Feedback, Field, formatDate, Loading, PageHeading } from '@/components/shared'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'

const reasons = { ACCOUNT_REVIEW: 'Rà soát tài khoản', SECURITY: 'Bảo mật', USER_REQUEST: 'Yêu cầu từ người dùng' } as const
type Reason = keyof typeof reasons
type UserRole = components['schemas']['Role']
type AccountState = components['schemas']['AccountStatus']
const roleNames: Record<UserRole, string> = { USER: 'Người dùng', ADMIN: 'Quản trị viên' }
const actorNames: Record<components['schemas']['ActorKind'], string> = {
  GUEST: 'Khách', USER: 'Người dùng', ADMIN: 'Quản trị viên', CLI: 'Dòng lệnh',
}

const eventNames: Record<string, string> = {
  REGISTER: 'Đăng ký', LOGIN_SUCCESS: 'Đăng nhập', LOGIN_FAILED: 'Đăng nhập thất bại',
  LOGOUT: 'Đăng xuất', LOGOUT_ALL: 'Đăng xuất tất cả phiên', PROFILE_UPDATED: 'Cập nhật hồ sơ',
  PASSWORD_CHANGED: 'Đổi mật khẩu', PASSWORD_CHANGE_FAILED: 'Đổi mật khẩu thất bại',
  ADMIN_CREATED: 'Tạo quản trị viên', USER_DISABLED: 'Khóa tài khoản', USER_ENABLED: 'Mở khóa tài khoản',
  USER_SESSIONS_REVOKED: 'Thu hồi phiên', ADMIN_ACTION_DENIED: 'Từ chối thao tác quản trị',
  ARTIFACT_VERIFIED: 'Xác minh tệp dữ liệu', BENCHMARK_IMPORT: 'Nhập dữ liệu đối chuẩn',
  MODEL_REGISTERED: 'Đăng ký mô hình', JOB_CANCEL_REQUESTED: 'Yêu cầu hủy tác vụ', JOB_HIDDEN: 'Ẩn tác vụ',
}

const targetNames: Record<string, string> = { RESEARCH_RELEASE: 'Bản phát hành', JOB: 'Tác vụ', USER: 'Tài khoản' }

function AccountBadge({ status }: { status: AccountState }) {
  return <Badge tone={status === 'ACTIVE' ? 'good' : 'attention'}>{status === 'ACTIVE' ? 'Đang hoạt động' : 'Đã khóa'}</Badge>
}

function useCursor() {
  const [trail, setTrail] = useState<string[]>([])
  return {
    cursor: trail.at(-1),
    canGoBack: trail.length > 0,
    next: (value: string) => setTrail(current => [...current, value]),
    previous: () => setTrail(current => current.slice(0, -1)),
    reset: () => setTrail([]),
  }
}

function Pager({ back, next, pagination }: { back: boolean; next: string | null; pagination: ReturnType<typeof useCursor> }) {
  return <div className="pager">
    <Button variant="outline" disabled={!back} onClick={pagination.previous}>Trang trước</Button>
    <Button variant="outline" disabled={!next} onClick={() => next && pagination.next(next)}>Trang sau</Button>
  </div>
}

function StatusPanel() {
  const system = useQuery({
    queryKey: ['admin', 'system'],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/admin/system', { signal })).data!,
    refetchInterval: 30_000,
  })
  if (system.isPending) return <Loading />
  if (system.isError) return <Feedback retry={() => void system.refetch()}>{readableError(system.error)}</Feedback>
  return <section className="panel panel-padded">
    <div className="panel-heading"><span className="square-icon"><Database /></span><div><h2>Cơ sở dữ liệu</h2><p>Kiểm tra kết nối và phiên bản lược đồ.</p></div></div>
    <dl className="details-list">
      <div><dt>Khả năng phục vụ</dt><dd><Badge tone={system.data.status === 'ready' ? 'good' : 'attention'}>{system.data.status === 'ready' ? 'Sẵn sàng' : 'Chưa sẵn sàng'}</Badge></dd></div>
      <div><dt>Phiên bản MySQL</dt><dd>{system.data.database_version ?? 'Chưa xác định'}</dd></div>
      <div><dt>Phiên bản lược đồ</dt><dd>{system.data.schema_revision ?? 'Chưa xác định'}</dd></div>
    </dl>
  </section>
}

export function AdminOverview() {
  return <>
    <PageHeading caption="Quản trị" title="Tổng quan quản trị" description="Quản lý tài khoản và theo dõi sức khỏe hệ thống." />
    <div className="overview-grid admin-shortcuts">
      {[
        { label: 'Quản lý người dùng', description: 'Tra cứu, khóa và thu hồi phiên.', url: '/admin/users', icon: UsersRound },
        { label: 'Nhật ký kiểm toán', description: 'Xem sự kiện tài khoản và quản trị.', url: '/admin/audit', icon: ClipboardList },
        { label: 'Trạng thái hệ thống', description: 'Kiểm tra kết nối và lược đồ dữ liệu.', url: '/admin/system', icon: Activity },
        { label: 'Danh mục tệp dữ liệu', description: 'Theo dõi mã kiểm tra và lịch sử nhập.', url: '/admin/artifacts', icon: Archive },
      ].map(({ label, description, url, icon: Icon }) => <Link key={url} to={url} className="panel panel-padded shortcut">
        <span className="square-icon"><Icon /></span><div><h2>{label}</h2><p>{description}</p></div><ArrowUpRight size={18} aria-hidden="true" />
      </Link>)}
    </div>
    <StatusPanel />
  </>
}

export function SystemPage() {
  return <><PageHeading caption="Quản trị" title="Trạng thái hệ thống" description="Trạng thái hiện tại được kiểm tra qua API." /><StatusPanel /></>
}

export function UsersPage() {
  const pagination = useCursor()
  const [search, setSearch] = useState('')
  const [role, setRole] = useState<UserRole | undefined>()
  const [status, setStatus] = useState<AccountState | undefined>()
  const users = useQuery({
    queryKey: ['admin', 'users', search, role, status, pagination.cursor],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/admin/users', { params: { query: {
      search: search || undefined, role, status, cursor: pagination.cursor,
    } }, signal })).data!,
  })

  function filter(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    setSearch(String(form.get('search') ?? '').trim())
    const rawRole = form.get('role')
    const rawStatus = form.get('status')
    setRole(rawRole === 'USER' || rawRole === 'ADMIN' ? rawRole : undefined)
    setStatus(rawStatus === 'ACTIVE' || rawStatus === 'DISABLED' ? rawStatus : undefined)
    pagination.reset()
  }

  return <>
    <PageHeading caption="Quản trị" title="Quản lý người dùng" description="Tìm tài khoản theo tên hiển thị, email, vai trò và trạng thái." />
    <section className="panel panel-padded">
      <form className="filter-form" onSubmit={filter}>
        <Field id="search" label="Tìm tài khoản"><Input id="search" name="search" maxLength={100} placeholder="Tên hoặc email" /></Field>
        <Field id="role" label="Vai trò"><select id="role" name="role"><option value="">Tất cả</option><option value="USER">Người dùng</option><option value="ADMIN">Quản trị viên</option></select></Field>
        <Field id="status" label="Trạng thái"><select id="status" name="status"><option value="">Tất cả</option><option value="ACTIVE">Đang hoạt động</option><option value="DISABLED">Đã khóa</option></select></Field>
        <Button type="submit" variant="outline"><Search />Tìm kiếm</Button>
      </form>
      {users.isPending && <Loading />}
      {users.isError && <Feedback retry={() => void users.refetch()}>{readableError(users.error)}</Feedback>}
      {users.data && (users.data.items.length === 0 ? <Empty>Không tìm thấy tài khoản phù hợp.</Empty> :
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Danh sách người dùng">
          <table><thead><tr><th scope="col">Tài khoản</th><th scope="col">Vai trò</th><th scope="col">Trạng thái</th><th scope="col">Ngày tạo</th></tr></thead>
            <tbody>{users.data.items.map(user => <tr key={user.id}><td><Link to={'/admin/users/' + user.id}>{user.display_name}</Link><small>{user.email}</small></td><td>{roleNames[user.role]}</td><td><AccountBadge status={user.status} /></td><td>{formatDate(user.created_at)}</td></tr>)}</tbody>
          </table>
        </div>
      )}
      {users.data && <Pager back={pagination.canGoBack} next={users.data.next_cursor} pagination={pagination} />}
    </section>
  </>
}

export function UserDetailPage() {
  const { userId = '' } = useParams()
  const cache = useQueryClient()
  const [action, setAction] = useState<'status' | 'revoke' | null>(null)
  const queryKey = ['admin', 'user', userId]
  const user = useQuery({
    queryKey,
    queryFn: async ({ signal }) => (await api.GET('/api/v1/admin/users/{user_id}', { params: { path: { user_id: userId } }, signal })).data!,
  })
  const update = useMutation({
    mutationFn: async ({ operation, reason }: { operation: 'status' | 'revoke'; reason: Reason }) => {
      const params = { path: { user_id: userId } }
      return operation === 'revoke'
        ? (await api.POST('/api/v1/admin/users/{user_id}/sessions/revoke', { params, body: { reason_code: reason } })).data!
        : (await api.PATCH('/api/v1/admin/users/{user_id}/status', { params, body: {
          reason_code: reason, status: user.data?.status === 'ACTIVE' ? 'DISABLED' : 'ACTIVE',
        } })).data!
    },
    onSuccess: view => {
      cache.setQueryData(queryKey, view)
      void cache.invalidateQueries({ queryKey: ['admin', 'users'] })
      void cache.invalidateQueries({ queryKey: ['admin', 'audit'] })
      setAction(null)
    },
  })

  function confirm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const reason = String(new FormData(event.currentTarget).get('reason'))
    if (action && Object.hasOwn(reasons, reason)) update.mutate({ operation: action, reason: reason as Reason })
  }

  const statusLabel = user.data?.status === 'ACTIVE' ? 'Khóa tài khoản' : 'Mở khóa tài khoản'
  return <>
    <Link className="back-link" to="/admin/users"><ArrowLeft size={16} />Danh sách người dùng</Link>
    <PageHeading caption="Quản trị" title="Chi tiết tài khoản" />
    {user.isPending && <Loading />}
    {user.isError && <Feedback retry={() => void user.refetch()}>{readableError(user.error)}</Feedback>}
    {user.data && <section className="panel panel-padded narrow-panel">
      <div className="panel-heading"><span className="square-icon"><UsersRound /></span><div><h2>{user.data.display_name}</h2><p>{user.data.email}</p></div></div>
      <dl className="details-list">
        <div><dt>Vai trò</dt><dd>{roleNames[user.data.role]}</dd></div>
        <div><dt>Trạng thái</dt><dd><AccountBadge status={user.data.status} /></dd></div>
        <div><dt>Ngày tạo</dt><dd>{formatDate(user.data.created_at)}</dd></div>
      </dl>
      {update.isSuccess && <Feedback success>Đã cập nhật trạng thái hoặc phiên của tài khoản.</Feedback>}
      {update.isError && <Feedback>{readableError(update.error)}</Feedback>}
      {user.data.role === 'USER' && <>
        <div className="button-row">
          <Button variant={user.data.status === 'ACTIVE' ? 'danger' : 'outline'} disabled={update.isPending} onClick={() => { update.reset(); setAction('status') }}>{statusLabel}</Button>
          <Button variant="outline" disabled={update.isPending} onClick={() => { update.reset(); setAction('revoke') }}>Thu hồi phiên</Button>
        </div>
        {action && <form className="confirm-box form-stack" onSubmit={confirm} aria-label="Xác nhận thao tác">
          <h3>{action === 'revoke' ? 'Xác nhận thu hồi phiên' : 'Xác nhận ' + statusLabel.toLocaleLowerCase('vi')}</h3>
          <Field id="reason" label="Lý do"><select id="reason" name="reason" defaultValue="" required><option value="" disabled>Chọn lý do</option>{Object.entries(reasons).map(([key, label]) => <option value={key} key={key}>{label}</option>)}</select></Field>
          <div className="button-row"><Button type="submit" disabled={update.isPending}>Xác nhận</Button><Button variant="outline" onClick={() => setAction(null)} disabled={update.isPending}>Hủy</Button></div>
        </form>}
      </>}
    </section>}
  </>
}

export function AuditPage() {
  const pagination = useCursor()
  const [eventType, setEventType] = useState('')
  const audit = useQuery({
    queryKey: ['admin', 'audit', pagination.cursor, eventType],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/admin/audit-events', {
      params: { query: { cursor: pagination.cursor, event_type: eventType || undefined } }, signal,
    })).data!,
  })
  return <>
    <PageHeading caption="Quản trị" title="Nhật ký kiểm toán" description="Theo dõi hành động bảo mật, đối tượng, thời gian và kết quả." />
    <section className="panel panel-padded">
      <Field id="audit-type" label="Loại sự kiện"><select id="audit-type" value={eventType} onChange={event => { setEventType(event.target.value); pagination.reset() }}><option value="">Tất cả sự kiện</option>{Object.entries(eventNames).map(([key, label]) => <option value={key} key={key}>{label}</option>)}</select></Field>
      {audit.isPending && <Loading />}
      {audit.isError && <Feedback retry={() => void audit.refetch()}>{readableError(audit.error)}</Feedback>}
      {audit.data && (audit.data.items.length === 0 ? <Empty>Chưa có sự kiện phù hợp.</Empty> :
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Sự kiện kiểm toán">
          <table><thead><tr><th scope="col">Hành động</th><th scope="col">Chủ thể</th><th scope="col">Đối tượng</th><th scope="col">Kết quả</th><th scope="col">Thời gian</th></tr></thead>
            <tbody>{audit.data.items.map(row => <tr key={row.id}>
              <td>{eventNames[row.event_type] ?? row.event_type}{row.metadata?.reason_code && <small>{reasons[row.metadata.reason_code as Reason] ?? row.metadata.reason_code}</small>}</td>
              <td>{actorNames[row.actor_kind]}{row.actor_user_id ? ' · #' + row.actor_user_id : ''}</td>
              <td>{row.target_id ? (targetNames[row.target_type ?? ''] ?? 'Đối tượng') + ' #' + row.target_id : '—'}</td>
              <td><Badge tone={row.outcome === 'SUCCESS' ? 'good' : 'attention'}>{row.outcome === 'SUCCESS' ? 'Thành công' : row.outcome === 'DENIED' ? 'Từ chối' : 'Thất bại'}</Badge></td>
              <td>{formatDate(row.created_at)}</td>
            </tr>)}</tbody>
          </table>
        </div>
      )}
      {audit.data && <Pager back={pagination.canGoBack} next={audit.data.next_cursor} pagination={pagination} />}
    </section>
  </>
}
