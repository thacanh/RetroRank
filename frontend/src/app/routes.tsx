import { createBrowserRouter, Link, Navigate, useLocation, useParams, useRouteError } from 'react-router-dom'
import { AuthLayout, LoginPage, RegisterPage } from '@/features/auth/pages'
import { Dashboard } from '@/features/dashboard/page'
import { Button } from '@/components/ui/button'
import { PageHeading } from '@/components/shared'
import { RequireAdmin, RequireSession, Shell } from './shell'

export function SystemMessage({ title, description }: { title: string; description: string }) {
  return <section className="center-state"><div className="panel system-message">
    <PageHeading title={title} description={description} />
    <Button asChild><Link to="/">Về tổng quan</Link></Button>
  </div></section>
}

function ErrorFallback() {
  const error = useRouteError()
  return <SystemMessage title="Không thể mở trang" description={error ? 'Đã phát sinh lỗi khi mở trang.' : 'Vui lòng quay lại trang tổng quan.'} />
}

function PredictionRedirect() {
  const { search } = useLocation()
  return <Navigate replace to={'/live-prediction' + search} />
}

function SampleRedirect() {
  const { reactionId } = useParams()
  const { search } = useLocation()
  return <Navigate replace to={'/samples/' + reactionId + search} />
}

export const router = createBrowserRouter([
  { element: <AuthLayout />, errorElement: <ErrorFallback />, children: [
    { path: '/login', element: <LoginPage /> }, { path: '/register', element: <RegisterPage /> },
  ] },
  { element: <RequireSession />, errorElement: <ErrorFallback />, children: [
    { element: <Shell />, children: [
      { index: true, element: <Dashboard /> },
      { path: 'live-prediction', lazy: async () => ({ Component: (await import('@/features/structures/page')).PrecursorPredictionPage }) },
      { path: 'samples', lazy: async () => ({ Component: (await import('@/features/structures/explore')).ExplorePage }) },
      { path: 'samples/:reactionId', lazy: async () => ({ Component: (await import('@/features/structures/explore')).ArchiveSamplePage }) },
      { path: 'prediction', element: <PredictionRedirect /> },
      { path: 'benchmark', element: <Navigate replace to="/samples" /> },
      { path: 'benchmark/reactions/:reactionId', element: <SampleRedirect /> },
      { path: 'account', lazy: async () => ({ Component: (await import('@/features/account/pages')).AccountPage }) },
      { path: 'account/password', lazy: async () => ({ Component: (await import('@/features/account/pages')).ChangePasswordPage }) },
      { path: 'unauthorized', element: <SystemMessage title="Bạn không có quyền truy cập" description="Trang này yêu cầu quyền quản trị." /> },
      { element: <RequireAdmin />, children: [
        { path: 'admin', lazy: async () => ({ Component: (await import('@/features/admin/pages')).AdminOverview }) },
        { path: 'admin/users', lazy: async () => ({ Component: (await import('@/features/admin/pages')).UsersPage }) },
        { path: 'admin/users/:userId', lazy: async () => ({ Component: (await import('@/features/admin/pages')).UserDetailPage }) },
        { path: 'admin/audit', lazy: async () => ({ Component: (await import('@/features/admin/pages')).AuditPage }) },
        { path: 'admin/system', lazy: async () => ({ Component: (await import('@/features/admin/pages')).SystemPage }) },
        { path: 'admin/artifacts', lazy: async () => ({ Component: (await import('@/features/admin/artifacts')).ArtifactsPage }) },
        { path: 'admin/models', lazy: async () => ({ Component: (await import('@/features/admin/inference')).ModelRegistryPage }) },
        { path: 'admin/workers', lazy: async () => ({ Component: (await import('@/features/admin/inference')).WorkerMonitoringPage }) },
        { path: 'admin/jobs', lazy: async () => ({ Component: (await import('@/features/admin/inference')).JobMonitoringPage }) },
      ] },
    ] },
  ] },
  { path: '*', element: <SystemMessage title="Không tìm thấy trang" description="Kiểm tra lại địa chỉ hoặc quay về tổng quan." /> },
])
