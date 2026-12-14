import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { RouterProvider } from 'react-router-dom'
import { ApiError } from '@/api/client'
import { router } from '@/app/routes'
import { sessionKey } from '@/features/auth/queries'
import './styles.css'

function onAuthError(error: unknown) {
  if (error instanceof ApiError && ['AUTH_REQUIRED', 'SESSION_EXPIRED'].includes(error.code)) {
    void queryClient.cancelQueries({ predicate: query => query.queryKey[0] !== sessionKey[0] })
    queryClient.removeQueries({ predicate: query => query.queryKey[0] !== sessionKey[0] })
    queryClient.setQueryData(sessionKey, null)
  }
}

const queryClient = new QueryClient({
  queryCache: new QueryCache({ onError: onAuthError }),
  mutationCache: new MutationCache({ onError: onAuthError }),
  defaultOptions: { queries: { retry: false, staleTime: 15_000 } },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}><RouterProvider router={router} /></QueryClientProvider>
  </StrictMode>,
)
