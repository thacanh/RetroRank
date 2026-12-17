import { AlertCircle, CircleCheck, LoaderCircle } from 'lucide-react'
import type { ReactNode } from 'react'
import { Button } from '@/components/ui/button'

export function PageHeading({ caption, title, description }: { caption?: string; title: string; description?: string }) {
  return <header className="page-heading">
    {caption && <p className="eyebrow">{caption}</p>}
    <h1>{title}</h1>
    {description && <p className="description">{description}</p>}
  </header>
}

export function Loading({ children = 'Đang tải dữ liệu…' }: { children?: ReactNode }) {
  return <div className="loading-state" role="status"><LoaderCircle aria-hidden="true" size={18} />{children}</div>
}

export function Feedback({ children, success, retry }: { children: ReactNode; success?: boolean; retry?: () => void }) {
  const Icon = success ? CircleCheck : AlertCircle
  return <div role={success ? 'status' : 'alert'} className={success ? 'feedback success' : 'feedback error'}>
    <Icon size={17} aria-hidden="true" /><span>{children}</span>
    {retry && <Button variant="outline" onClick={retry}>Thử lại</Button>}
  </div>
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="empty-state">{children}</p>
}

export function Field({ id, label, error, children }: { id: string; label: string; error?: string; children: ReactNode }) {
  return <div className="field">
    <label htmlFor={id}>{label}</label>
    {children}
    {error && <p id={id + '-error'} className="field-error">{error}</p>}
  </div>
}

export function formatDate(date: string) {
  return new Intl.DateTimeFormat('vi-VN', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh' }).format(new Date(date))
}

export function formatNumber(value: number) {
  return new Intl.NumberFormat('vi-VN').format(value)
}
