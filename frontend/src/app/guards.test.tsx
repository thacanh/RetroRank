import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { createMemoryRouter, Outlet, RouterProvider } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, csrfCookie, readableError, type User } from '@/api/client'
import { sessionKey } from '@/features/auth/queries'
import { getAdminNavigation } from './navigation'
import { RequireAdmin, RequireSession } from './shell'

const person: User = { id: '1', display_name: 'Test', email: 'a@example.com', role: 'USER', status: 'ACTIVE' }

function boot(state: User | null | 'pending' | 'error', initial = '/private') {
  const cache = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity, retry: false } } })
  if (state === 'error') {
    cache.setQueryDefaults(sessionKey, { queryFn: async () => { throw new ApiError(503, 'NOT_READY', 'Tạm thời lỗi') } })
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('Connection unavailable')))
  } else if (state === 'pending') {
    vi.stubGlobal('fetch', vi.fn().mockImplementation(() => new Promise(() => undefined)))
  } else {
    cache.setQueryData(sessionKey, state)
  }
  const router = createMemoryRouter([
    { path: '/login', element: <div>Login target</div> },
    { path: '/unauthorized', element: <div>Denied target</div> },
    { element: <RequireSession />, children: [
      { path: '/private', element: <div>Private target</div> },
      { element: <RequireAdmin />, children: [{ path: '/admin', element: <Outlet /> }] },
    ] },
  ], { initialEntries: [initial] })
  render(<QueryClientProvider client={cache}><RouterProvider router={router} /></QueryClientProvider>)
}

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('session guard', () => {
  it('routes guests to login', async () => {
    boot(null)
    expect(await screen.findByText('Login target')).toBeInTheDocument()
  })
  it('restores a cached active session', async () => {
    boot(person)
    expect(await screen.findByText('Private target')).toBeInTheDocument()
  })
  it('denies USER access to administration', async () => {
    boot(person, '/admin')
    expect(await screen.findByText('Denied target')).toBeInTheDocument()
  })
  it('renders loading while restoring an unresolved session', () => {
    boot('pending')
    expect(screen.getByRole('status')).toHaveTextContent('Đang kiểm tra phiên')
  })
  it('offers retry after a network error', async () => {
    boot('error')
    expect(await screen.findByRole('alert')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Thử lại' })).toBeEnabled()
  })
  it('provides admin navigation only for ADMIN', () => {
    expect(getAdminNavigation('USER')).toHaveLength(0)
    expect(getAdminNavigation('ADMIN').map(item => item.url)).toContain('/admin/users')
  })
  it('reads only the CSRF cookie and formats a safe error message', () => {
    expect(csrfCookie('ignored=abc; rr_csrf=abc_def-4')).toBe('abc_def-4')
    expect(csrfCookie('rr_session=private')).toBeUndefined()
    expect(readableError(new ApiError(403, 'CSRF_INVALID', 'Phiên không hợp lệ'))).toBe('Phiên không hợp lệ')
    expect(readableError(new Error('sensitive details'))).not.toContain('sensitive details')
  })
})
