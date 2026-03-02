import { lazy, Suspense } from 'react'
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query'
import { Loader2 } from 'lucide-react'
import { Layout } from '@/components/layout'
import { ErrorBoundary } from '@/components/error-boundary'
import { isAuthenticated, hasEmbeddedKey, api } from '@/api/client'
import { GC_TIME_10M, STALE_TIME_5M } from '@/lib/constants'

// Lazy load pages for code splitting
const LoginPage = lazy(() => import('@/pages/login').then((m) => ({ default: m.LoginPage })))
const OnboardingPage = lazy(() =>
  import('@/pages/onboarding').then((m) => ({ default: m.OnboardingPage }))
)
const DashboardPage = lazy(() =>
  import('@/pages/dashboard').then((m) => ({ default: m.DashboardPage }))
)
const UsersPage = lazy(() => import('@/pages/users').then((m) => ({ default: m.UsersPage })))
const RunsPage = lazy(() => import('@/pages/runs').then((m) => ({ default: m.RunsPage })))
const SettingsPage = lazy(() =>
  import('@/pages/settings').then((m) => ({ default: m.SettingsPage }))
)
const PlaygroundPage = lazy(() =>
  import('@/pages/playground').then((m) => ({ default: m.PlaygroundPage }))
)

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: STALE_TIME_5M,
      gcTime: GC_TIME_10M,
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
})

/** Loading spinner for Suspense fallback */
function PageLoader() {
  return (
    <div className="flex min-h-screen items-center justify-center">
      <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
    </div>
  )
}

/** Inline loading spinner for nested suspense */
function InlineLoader() {
  return (
    <div className="flex items-center justify-center p-8">
      <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
    </div>
  )
}

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  if (!isAuthenticated()) {
    return <Navigate to="/login" replace />
  }
  return <>{children}</>
}

function LoginRoute() {
  if (hasEmbeddedKey()) {
    return <Navigate to="/" replace />
  }
  return (
    <Suspense fallback={<PageLoader />}>
      <LoginPage />
    </Suspense>
  )
}

function OnboardingCheck({ children }: { children: React.ReactNode }) {
  const { data: status, isLoading } = useQuery({
    queryKey: ['onboarding', 'status'],
    queryFn: api.onboarding.status,
    staleTime: 0, // Always check fresh for onboarding
  })

  if (isLoading) {
    return <PageLoader />
  }

  if (status?.needs_onboarding) {
    return <Navigate to="/onboarding" replace />
  }

  return <>{children}</>
}

function OnboardingRoute() {
  const { data: status, isLoading } = useQuery({
    queryKey: ['onboarding', 'status'],
    queryFn: api.onboarding.status,
    staleTime: 0,
  })

  if (isLoading) {
    return <PageLoader />
  }

  if (status?.has_admin) {
    return <Navigate to="/" replace />
  }

  return (
    <Suspense fallback={<PageLoader />}>
      <OnboardingPage />
    </Suspense>
  )
}

function App() {
  return (
    <ErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <Routes>
            <Route path="/onboarding" element={<OnboardingRoute />} />
            <Route path="/login" element={<LoginRoute />} />
            <Route
              path="/"
              element={
                <OnboardingCheck>
                  <ProtectedRoute>
                    <Layout />
                  </ProtectedRoute>
                </OnboardingCheck>
              }
            >
              <Route
                index
                element={
                  <Suspense fallback={<InlineLoader />}>
                    <DashboardPage />
                  </Suspense>
                }
              />
              <Route
                path="playground"
                element={
                  <Suspense fallback={<InlineLoader />}>
                    <PlaygroundPage />
                  </Suspense>
                }
              />
              <Route
                path="users"
                element={
                  <ErrorBoundary>
                    <Suspense fallback={<InlineLoader />}>
                      <UsersPage />
                    </Suspense>
                  </ErrorBoundary>
                }
              />
              <Route
                path="runs"
                element={
                  <ErrorBoundary>
                    <Suspense fallback={<InlineLoader />}>
                      <RunsPage />
                    </Suspense>
                  </ErrorBoundary>
                }
              />
              <Route
                path="settings"
                element={
                  <Suspense fallback={<InlineLoader />}>
                    <SettingsPage />
                  </Suspense>
                }
              />
            </Route>
          </Routes>
        </BrowserRouter>
      </QueryClientProvider>
    </ErrorBoundary>
  )
}

export default App
