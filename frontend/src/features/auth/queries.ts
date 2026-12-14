import { queryOptions, useMutation, useQueryClient } from '@tanstack/react-query'
import { api, ApiError } from '@/api/client'
import type { components } from '@/api/schema'

export const sessionKey = ['session'] as const
export const sessionExitKey = ['session-exit'] as const

export const sessionQuery = queryOptions({
  queryKey: sessionKey,
  queryFn: async ({ signal }) => {
    try {
      return (await api.GET('/api/v1/auth/me', { signal })).data ?? null
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) return null
      throw error
    }
  },
  retry: false,
  staleTime: 15_000,
  refetchOnWindowFocus: 'always',
})

export function useSetSession() {
  const cache = useQueryClient()
  return (user: components['schemas']['UserView'] | null, notice?: string) => {
    void cache.cancelQueries(undefined, { revert: false, silent: true })
    cache.removeQueries({ predicate: query => query.queryKey[0] !== sessionKey[0] })
    if (notice) cache.setQueryData(sessionExitKey, notice)
    cache.setQueryData(sessionKey, user)
  }
}

export function useLogout() {
  const setSession = useSetSession()
  return useMutation({
    mutationFn: async (all: boolean) => {
      await api.POST(all ? '/api/v1/auth/logout-all' : '/api/v1/auth/logout')
    },
    onSuccess: (_result, all) => setSession(null, all ? 'Đã đăng xuất khỏi tất cả thiết bị.' : 'Đã đăng xuất.'),
  })
}
