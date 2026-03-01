import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query'
import { Layout } from '@/components/layout'
import { LoginPage } from '@/pages/login'
import { OnboardingPage } from '@/pages/onboarding'
import { DashboardPage } from '@/pages/dashboard'
import { UsersPage } from '@/pages/users'
import { RunsPage } from '@/pages/runs'
import { SettingsPage } from '@/pages/settings'
import { PlaygroundPage } from '@/pages/playground'
import { isAuthenticated, hasEmbeddedKey, api } from '@/api/client'
import { Loader2 } from 'lucide-react'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 1000 * 60 * 5, // 5 minutes - reduce unnecessary refetches
      gcTime: 1000 * 60 * 10, // 10 minutes garbage collection
      retry: 1,
      refetchOnWindowFocus: false, // Don't refetch on tab focus
    },
  },
})

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  if (!isAuthenticated()) {
    return <Navigate to="/login" replace />
  }
  return <>{children}</>
}

function LoginRoute() {
  // If we have an embedded key, skip login entirely
  if (hasEmbeddedKey()) {
    return <Navigate to="/" replace />
  }
  return <LoginPage />
}

function OnboardingCheck({ children }: { children: React.ReactNode }) {
  const { data: status, isLoading } = useQuery({
    queryKey: ['onboarding', 'status'],
    queryFn: api.onboarding.status,
    staleTime: 0, // Always check fresh
  })

  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
      </div>
    )
  }

  // If onboarding is needed, redirect to onboarding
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
    return (
      <div className="flex min-h-screen items-center justify-center">
        <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
      </div>
    )
  }

  // If admin already exists, redirect to login/dashboard
  if (status?.has_admin) {
    return <Navigate to="/" replace />
  }

  return <OnboardingPage />
}

function App() {
  return (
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
            <Route index element={<DashboardPage />} />
            <Route path="playground" element={<PlaygroundPage />} />
            <Route path="users" element={<UsersPage />} />
            <Route path="runs" element={<RunsPage />} />
            <Route path="settings" element={<SettingsPage />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  )
}

export default App
