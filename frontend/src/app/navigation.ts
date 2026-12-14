import { Activity, Archive, Cpu, FlaskConical, Gauge, History, Layers3, ListChecks, Server, ShieldCheck, UserRound, UsersRound } from 'lucide-react'
import type { User } from '@/api/client'

export const workspaceNav = [
  { title: 'Tổng quan', url: '/', icon: Gauge },
  { title: 'Tài khoản', url: '/account', icon: UserRound },
]
export const researchNav = [
  { title: 'Checkpoint Inference', url: '/prediction', icon: FlaskConical },
  { title: 'Phân tích thứ hạng', url: '/ranking', icon: Layers3 },
  { title: 'Benchmark Explorer', url: '/benchmark', icon: ListChecks },
  { title: 'Lịch sử dự đoán', url: '/history', icon: History },
  { title: 'Live Prediction', url: undefined, icon: Activity },
]
const adminNav = [
  { title: 'Tổng quan quản trị', url: '/admin', icon: ShieldCheck },
  { title: 'Quản lý người dùng', url: '/admin/users', icon: UsersRound },
  { title: 'Nhật ký kiểm toán', url: '/admin/audit', icon: ListChecks },
  { title: 'Trạng thái hệ thống', url: '/admin/system', icon: Activity },
  { title: 'Artifact Registry', url: '/admin/artifacts', icon: Archive },
  { title: 'Model Registry', url: '/admin/models', icon: Cpu },
  { title: 'Worker Monitoring', url: '/admin/workers', icon: Server },
  { title: 'Job Monitoring', url: '/admin/jobs', icon: ListChecks },
]

export function getAdminNavigation(role: User['role']) {
  return role === 'ADMIN' ? adminNav : []
}
