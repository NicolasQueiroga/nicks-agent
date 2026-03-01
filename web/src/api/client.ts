import type {
  User,
  UserWithKey,
  Thread,
  Message,
  Run,
  RunWithDetails,
  RunEvent,
  HealthResponse,
  CreateUserRequest,
  CreateThreadRequest,
} from '@/types/api'

// In dev: Vite proxy handles /api -> localhost:8000
// In prod: Use VITE_API_URL env var (e.g., https://api.example.com)
const API_BASE = import.meta.env.VITE_API_URL || '/api'

// Internal API key embedded at build time (for admin dashboard)
const INTERNAL_API_KEY = import.meta.env.VITE_API_KEY || ''

class ApiError extends Error {
  status: number
  statusText: string
  detail?: string

  constructor(status: number, statusText: string, detail?: string) {
    super(detail || statusText)
    this.name = 'ApiError'
    this.status = status
    this.statusText = statusText
    this.detail = detail
  }
}

async function request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
  // Priority: 1) Build-time env var, 2) localStorage (dev fallback)
  const apiKey = INTERNAL_API_KEY || localStorage.getItem('apiKey')

  const headers: HeadersInit = {
    'Content-Type': 'application/json',
    ...(apiKey && { 'X-API-Key': apiKey }),
    ...options.headers,
  }

  const response = await fetch(`${API_BASE}${endpoint}`, {
    ...options,
    headers,
  })

  if (!response.ok) {
    const data = await response.json().catch(() => ({}))
    throw new ApiError(response.status, response.statusText, data.detail)
  }

  return response.json()
}

// Health
export const health = {
  check: () => request<HealthResponse>('/health'),
}

// Onboarding
export const onboarding = {
  status: () =>
    request<{ needs_onboarding: boolean; has_admin: boolean }>('/v1/users/onboarding/status'),
  setup: (data: CreateUserRequest) =>
    request<UserWithKey>('/v1/users/onboarding/setup', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
}

// Users
export const users = {
  list: (params?: { limit?: number; offset?: number }) => {
    const searchParams = new URLSearchParams()
    if (params?.limit) searchParams.set('limit', params.limit.toString())
    if (params?.offset) searchParams.set('offset', params.offset.toString())
    const qs = searchParams.toString()
    return request<User[]>(`/v1/users${qs ? `?${qs}` : ''}`)
  },
  listAll: () => request<User[]>('/v1/users?limit=100'),
  count: () => request<{ count: number }>('/v1/users/count'),
  get: (id: string) => request<User>(`/v1/users/${id}`),
  create: (data: CreateUserRequest) =>
    request<UserWithKey>('/v1/users', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  regenerateKey: (id: string) =>
    request<{ api_key: string }>(`/v1/users/${id}/regenerate-key`, {
      method: 'POST',
    }),
  activate: (id: string) => request<User>(`/v1/users/${id}/activate`, { method: 'PATCH' }),
  deactivate: (id: string) => request<User>(`/v1/users/${id}/deactivate`, { method: 'PATCH' }),
  promote: (id: string) => request<User>(`/v1/users/${id}/promote`, { method: 'PATCH' }),
  demote: (id: string) => request<User>(`/v1/users/${id}/demote`, { method: 'PATCH' }),
}

// Threads
export const threads = {
  list: (params?: { user_id?: string; limit?: number; offset?: number }) => {
    const searchParams = new URLSearchParams()
    if (params?.user_id) searchParams.set('user_id', params.user_id)
    if (params?.limit) searchParams.set('limit', params.limit.toString())
    if (params?.offset) searchParams.set('offset', params.offset.toString())
    const qs = searchParams.toString()
    return request<Thread[]>(`/v1/threads${qs ? `?${qs}` : ''}`)
  },
  count: (params?: { user_id?: string }) => {
    const searchParams = new URLSearchParams()
    if (params?.user_id) searchParams.set('user_id', params.user_id)
    const qs = searchParams.toString()
    return request<{ count: number }>(`/v1/threads/count${qs ? `?${qs}` : ''}`)
  },
  get: (id: string) => request<Thread>(`/v1/threads/${id}`),
  create: (data: CreateThreadRequest) =>
    request<Thread>('/v1/threads', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  delete: (id: string) => request<void>(`/v1/threads/${id}`, { method: 'DELETE' }),
}

// Messages
export const messages = {
  list: (threadId: string, limit = 50, offset = 0) =>
    request<Message[]>(`/v1/threads/${threadId}/messages?limit=${limit}&offset=${offset}`),
  create: (threadId: string, content: string) =>
    request<{ message: Message; run: Run }>(`/v1/threads/${threadId}/messages`, {
      method: 'POST',
      body: JSON.stringify({ content }),
    }),
  // Simple API
  send: (content: string) =>
    request<{ message: Message; run: Run }>('/v1/messages', {
      method: 'POST',
      body: JSON.stringify({ content }),
    }),
}

// Run stats response type
interface RunStats {
  total: number
  by_status: {
    queued: number
    running: number
    completed: number
    failed: number
    cancelled: number
  }
  avg_duration_ms: number | null
}

// Runs
export const runs = {
  list: (params?: {
    status?: string
    thread_id?: string
    user_id?: string
    created_after?: string
    created_before?: string
    limit?: number
    offset?: number
  }) => {
    const searchParams = new URLSearchParams()
    if (params?.status) searchParams.set('status', params.status)
    if (params?.thread_id) searchParams.set('thread_id', params.thread_id)
    if (params?.user_id) searchParams.set('user_id', params.user_id)
    if (params?.created_after) searchParams.set('created_after', params.created_after)
    if (params?.created_before) searchParams.set('created_before', params.created_before)
    if (params?.limit) searchParams.set('limit', params.limit.toString())
    if (params?.offset) searchParams.set('offset', params.offset.toString())
    const qs = searchParams.toString()
    return request<Run[]>(`/v1/runs${qs ? `?${qs}` : ''}`)
  },
  count: (params?: {
    status?: string
    thread_id?: string
    user_id?: string
    created_after?: string
    created_before?: string
  }) => {
    const searchParams = new URLSearchParams()
    if (params?.status) searchParams.set('status', params.status)
    if (params?.thread_id) searchParams.set('thread_id', params.thread_id)
    if (params?.user_id) searchParams.set('user_id', params.user_id)
    if (params?.created_after) searchParams.set('created_after', params.created_after)
    if (params?.created_before) searchParams.set('created_before', params.created_before)
    const qs = searchParams.toString()
    return request<{ count: number }>(`/v1/runs/count${qs ? `?${qs}` : ''}`)
  },
  stats: (params?: { user_id?: string; created_after?: string; created_before?: string }) => {
    const searchParams = new URLSearchParams()
    if (params?.user_id) searchParams.set('user_id', params.user_id)
    if (params?.created_after) searchParams.set('created_after', params.created_after)
    if (params?.created_before) searchParams.set('created_before', params.created_before)
    const qs = searchParams.toString()
    return request<RunStats>(`/v1/runs/stats${qs ? `?${qs}` : ''}`)
  },
  get: (id: string) => request<Run>(`/v1/runs/${id}`),
  details: (id: string) => request<RunWithDetails>(`/v1/runs/${id}/details`),
  cancel: (id: string) => request<Run>(`/v1/runs/${id}/cancel`, { method: 'POST' }),
  retry: (id: string) => request<Run>(`/v1/runs/${id}/retry`, { method: 'POST' }),
  events: (id: string, includeTokens = false) => {
    const params = includeTokens ? '?include_tokens=true' : ''
    return request<RunEvent[]>(`/v1/runs/${id}/events/list${params}`)
  },
}

export const api = {
  health,
  onboarding,
  users,
  threads,
  messages,
  runs,
}

// Check if we have authentication (either embedded or localStorage)
export function isAuthenticated(): boolean {
  return !!(INTERNAL_API_KEY || localStorage.getItem('apiKey'))
}

// Check if using embedded key (no login needed)
export function hasEmbeddedKey(): boolean {
  return !!INTERNAL_API_KEY
}

export { ApiError }
