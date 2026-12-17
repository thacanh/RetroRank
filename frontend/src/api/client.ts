import createClient from 'openapi-fetch'
import type { components, paths } from './schema'

export type User = components['schemas']['UserView']
export type AdminUser = components['schemas']['AdminUserView']
export type AuditEvent = components['schemas']['AuditView']

export class ApiError extends Error {
  constructor(readonly status: number, readonly code: string, message: string) {
    super(message)
    this.name = 'ApiError'
  }
}

export function csrfCookie(cookie = document.cookie) {
  return cookie.split(';').map(value => value.trim()).find(value => value.startsWith('rr_csrf='))?.slice('rr_csrf='.length)
}

export function readableError(error: unknown) {
  if (!(error instanceof ApiError)) return 'Không kết nối được với máy chủ. Vui lòng thử lại.'
  switch (error.code) {
    case 'PAPER_ARCHIVE_UNAVAILABLE': return 'Kho kết quả nghiên cứu chưa sẵn sàng.'
    case 'PAPER_SAMPLE_NOT_FOUND': return 'Không tìm thấy phản ứng trong kho kết quả.'
    default: return error.message
  }
}

export const api = createClient<paths>({
  baseUrl: window.location.origin,
  credentials: 'same-origin',
  fetch: request => globalThis.fetch(request),
})

api.use({
  onRequest({ request }) {
    if (!['GET', 'HEAD', 'OPTIONS'].includes(request.method)) {
      const csrf = csrfCookie()
      if (csrf) request.headers.set('X-CSRF-Token', csrf)
    }
    return request
  },
  async onResponse({ response }) {
    if (response.ok) return
    let failure: components['schemas']['ErrorEnvelope'] | undefined
    try {
      failure = await response.clone().json()
    } catch {
      failure = undefined
    }
    throw new ApiError(
      response.status,
      failure?.error?.code ?? 'REQUEST_FAILED',
      failure?.error?.message ?? 'Máy chủ không thể xử lý yêu cầu.',
    )
  },
})
