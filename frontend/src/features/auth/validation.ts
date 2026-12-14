import { z } from 'zod'

const displayName = z.string().trim().min(1, 'Nhập tên hiển thị.').max(100, 'Tên tối đa 100 ký tự.')
const email = z.email('Nhập địa chỉ email hợp lệ.').max(254)
const password = z.string().min(1, 'Nhập mật khẩu.').max(128, 'Mật khẩu tối đa 128 ký tự.')
const newPassword = password.refine(value => Array.from(value).length >= 12, 'Mật khẩu phải có ít nhất 12 ký tự.')

export const loginInput = z.object({ email, password })
export const registrationInput = z.object({ email, display_name: displayName, password: newPassword })
export const profileInput = z.object({ display_name: displayName })
export const passwordInput = z.object({ current_password: password, new_password: newPassword })
  .refine(data => data.current_password !== data.new_password, { path: ['new_password'], message: 'Mật khẩu mới phải khác mật khẩu hiện tại.' })

export function formValues(form: HTMLFormElement) {
  return Object.fromEntries(new FormData(form))
}

export function firstErrors(issues: z.core.$ZodIssue[]) {
  return Object.fromEntries(issues.map(issue => [String(issue.path[0]), issue.message]))
}

export function internalRedirect(value: string | null) {
  if (!value || !value.startsWith('/') || value.startsWith('//') || value.includes('\\')) return '/'
  const target = new URL(value, window.location.origin)
  if (target.origin !== window.location.origin || ['/login', '/register'].includes(target.pathname)) return '/'
  return target.pathname + target.search + target.hash
}
