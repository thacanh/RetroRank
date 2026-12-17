import { Activity, Archive, Cpu, FlaskConical, Gauge, ListChecks, Server, ShieldCheck, UserRound, UsersRound } from 'lucide-react'
import type { User } from '@/api/client'
import { predictionTitle } from '@/features/structures/labels'

export const workspaceNav = [
  { title: 'Tổng quan', url: '/', icon: Gauge },
]
export const researchNav = [
  { title: predictionTitle, url: '/live-prediction', icon: FlaskConical },
  { title: 'Khám phá mẫu', url: '/samples', icon: Archive },
]
export const accountNav = { title: 'Tài khoản', url: '/account', icon: UserRound }
const adminNav = [
  { title: 'Tổng quan quản trị', url: '/admin', icon: ShieldCheck },
  { title: 'Quản lý người dùng', url: '/admin/users', icon: UsersRound },
  { title: 'Nhật ký kiểm toán', url: '/admin/audit', icon: ListChecks },
  { title: 'Trạng thái hệ thống', url: '/admin/system', icon: Activity },
  { title: 'Danh mục tệp dữ liệu', url: '/admin/artifacts', icon: Archive },
  { title: 'Danh mục mô hình', url: '/admin/models', icon: Cpu },
  { title: 'Giám sát tiến trình nền', url: '/admin/workers', icon: Server },
  { title: 'Giám sát tác vụ', url: '/admin/jobs', icon: ListChecks },
]

export function getAdminNavigation(role: User['role']) {
  return role === 'ADMIN' ? adminNav : []
}
