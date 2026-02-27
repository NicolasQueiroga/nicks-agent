import type {
  User,
  UserWithKey,
  Thread,
  Message,
  Run,
  HealthResponse,
  CreateUserRequest,
  CreateThreadRequest,
} from '@/types/api'

const API_BASE = '/api'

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

async function request<T>(
  endpoint: string,
  options: RequestInit = {}
): Promise<T> {
  const apiKey = localStorage.getItem('apiKey')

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

// Users
export const users = {
  list: () => request<User[]>('/v1/users'),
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
}

// Threads
export const threads = {
  list: (userId?: string) =>
    request<Thread[]>(userId ? `/v1/users/${userId}/threads` : '/v1/threads'),
  get: (id: string) => request<Thread>(`/v1/threads/${id}`),
  create: (data: CreateThreadRequest) =>
    request<Thread>('/v1/threads', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  delete: (id: string) =>
    request<void>(`/v1/threads/${id}`, { method: 'DELETE' }),
}

// Messages
export const messages = {
  list: (threadId: string, limit = 50, offset = 0) =>
    request<Message[]>(
      `/v1/threads/${threadId}/messages?limit=${limit}&offset=${offset}`
    ),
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

// Runs
export const runs = {
  get: (id: string) => request<Run>(`/v1/runs/${id}`),
  cancel: (id: string) =>
    request<Run>(`/v1/runs/${id}/cancel`, { method: 'POST' }),
  retry: (id: string) =>
    request<Run>(`/v1/runs/${id}/retry`, { method: 'POST' }),
}

export const api = {
  health,
  users,
  threads,
  messages,
  runs,
}

export { ApiError }
