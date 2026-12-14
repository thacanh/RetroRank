import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

export function Badge({ children, tone = 'neutral' }: { children: ReactNode; tone?: 'good' | 'neutral' | 'attention' | 'blue' }) {
  return <span className={cn('inline-flex w-fit items-center gap-1 rounded-md px-2.5 py-1 text-xs font-semibold', {
    'bg-emerald-50 text-emerald-800': tone === 'good',
    'bg-slate-100 text-slate-700': tone === 'neutral',
    'bg-amber-50 text-amber-900': tone === 'attention',
    'bg-blue-50 text-blue-800': tone === 'blue',
  })}>{children}</span>
}
