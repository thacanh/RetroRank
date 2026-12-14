import { createBrowserRouter, Link, Navigate, useRouteError } from 'react-router-dom'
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

export const router = createBrowserRouter([
  { element: <AuthLayout />, errorElement: <ErrorFallback />, children: [
    { path: '/login', element: <LoginPage /> }, { path: '/register', element: <RegisterPage /> },
  ] },
  { element: <RequireSession />, errorElement: <ErrorFallback />, children: [
    { element: <Shell />, children: [
      { index: true, element: <Dashboard /> },
      { path: 'prediction', lazy: async () => ({ Component: (await import('@/features/jobs/prediction')).PredictionPage }) },
      { path: 'history', lazy: async () => ({ Component: (await import('@/features/jobs/pages')).HistoryPage }) },
      { path: 'jobs/:jobId', lazy: async () => ({ Component: (await import('@/features/jobs/pages')).JobPage }) },
      { path: 'ranking', element: <Navigate to="/history?status=SUCCEEDED" replace /> },
      { path: 'benchmark', lazy: async () => ({ Component: (await import('@/features/benchmark/pages')).BenchmarkPage }) },
      { path: 'benchmark/reactions/:reactionId', lazy: async () => ({ Component: (await import('@/features/benchmark/pages')).ReactionPage }) },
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
