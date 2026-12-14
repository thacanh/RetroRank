import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronDown, LogOut, Menu, X } from 'lucide-react'
import { useState } from 'react'
import { Link, NavLink, Navigate, Outlet, useLocation, useOutletContext } from 'react-router-dom'
import { readableError, type User } from '@/api/client'
import { Brand } from '@/app/brand'
import { getAdminNavigation, researchNav, workspaceNav } from '@/app/navigation'
import { Feedback, Loading } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { sessionExitKey, sessionQuery, useLogout } from '@/features/auth/queries'

export function RequireSession() {
  const query = useQuery(sessionQuery)
  const cache = useQueryClient()
  const location = useLocation()
  if (query.isPending) return <main className="center-state"><Loading>Đang kiểm tra phiên…</Loading></main>
  if (query.isError) return <main className="center-state"><Feedback retry={() => void query.refetch()}>{readableError(query.error)}</Feedback></main>
  if (!query.data) {
    const notice = cache.getQueryData<string>(sessionExitKey)
    return notice
      ? <Navigate replace to="/login" state={{ notice }} />
      : <Navigate replace to={'/login?next=' + encodeURIComponent(location.pathname + location.search)} />
  }
  return <Outlet context={query.data} />
}

export function useCurrentUser() {
  return useOutletContext<User>()
}

export function RequireAdmin() {
  const user = useCurrentUser()
  if (user.role !== 'ADMIN') return <Navigate replace to="/unauthorized" />
  return <Outlet context={user} />
}

export function Shell() {
  const user = useCurrentUser()
  const location = useLocation()
  const logout = useLogout()
  const [menuRoute, setMenuRoute] = useState<string | null>(null)
  const open = menuRoute === location.key
  const adminNav = getAdminNavigation(user.role)
  const currentNav = [...workspaceNav, ...researchNav.flatMap(item => item.url ? [{ ...item, url: item.url }] : []), ...adminNav].filter(item => item.url !== '/').sort((a, b) => b.url.length - a.url.length)
    .find(item => location.pathname === item.url || location.pathname.startsWith(item.url + '/'))
  const breadcrumb = currentNav?.title ?? (location.pathname.startsWith('/jobs/') ? 'Chi tiết tác vụ' : 'Tổng quan')

  return <div className="shell">
    <a className="skip-link" href="#main-content">Chuyển đến nội dung</a>
    <aside id="workspace-navigation" className={open ? 'sidebar sidebar-open' : 'sidebar'}>
      <div className="sidebar-brand"><Brand /></div>
      <nav aria-label="Điều hướng chính">
        <p className="nav-label">Không gian làm việc</p>
        {workspaceNav.map(({ title, url, icon: Icon }) => <NavLink key={url} to={url} end className="nav-link" onClick={() => setMenuRoute(null)}><Icon aria-hidden="true" size={18} />{title}</NavLink>)}
        <p className="nav-label">Nghiên cứu</p>
        {researchNav.map(({ title, url, icon: Icon }) => url
          ? <NavLink key={title} to={url} className="nav-link" onClick={() => setMenuRoute(null)}><Icon aria-hidden="true" size={18} />{title}</NavLink>
          : <span key={title} className="nav-link nav-disabled" aria-disabled="true"><Icon aria-hidden="true" size={18} />{title}<small>Chưa khả dụng</small></span>)}
        {adminNav.length > 0 && <>
          <p className="nav-label">Quản trị</p>
          {adminNav.map(({ title, url, icon: Icon }) => <NavLink key={url} to={url} end={url === '/admin'} className="nav-link" onClick={() => setMenuRoute(null)}><Icon aria-hidden="true" size={18} />{title}</NavLink>)}
        </>}
      </nav>
    </aside>
    <div className="shell-main">
      <header className="topbar">
        <Button variant="ghost" className="mobile-toggle" aria-controls="workspace-navigation" aria-expanded={open} aria-label={open ? 'Đóng điều hướng' : 'Mở điều hướng'} onClick={() => setMenuRoute(open ? null : location.key)}>{open ? <X /> : <Menu />}</Button>
        <div className="breadcrumb"><Link to="/">RetroRank</Link><span aria-hidden="true">/</span><strong>{breadcrumb}</strong></div>
        <details key={location.key} className="user-menu">
          <summary aria-label="Menu tài khoản"><span className="avatar">{Array.from(user.display_name)[0]?.toUpperCase()}</span><span className="user-menu-name">{user.display_name}</span><ChevronDown size={15} aria-hidden="true" /></summary>
          <div className="user-dropdown">
            <p>{user.email}</p>
            <Link to="/account">Hồ sơ cá nhân</Link>
            <Button variant="ghost" disabled={logout.isPending} onClick={() => logout.mutate(false)}><LogOut />Đăng xuất</Button>
            {logout.isError && <Feedback>{readableError(logout.error)}</Feedback>}
          </div>
        </details>
      </header>
      <main id="main-content" className="main-content"><Outlet context={user} /></main>
    </div>
  </div>
}
