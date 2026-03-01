// API Response Types

export interface User {
  id: string
  phone_number: string | null
  email: string | null
  display_name: string | null
  timezone: string
  is_active: boolean
  is_admin: boolean
  created_at: string
  updated_at: string
  last_seen_at: string | null
}

export interface UserWithKey extends User {
  api_key: string
}

export interface Thread {
  id: string
  user_id: string | null
  title: string | null
  is_main: boolean
  created_at: string
  updated_at: string
}

export interface Message {
  id: string
  thread_id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  status: 'completed' | 'partial'
  created_at: string
  metadata: Record<string, unknown> | null
}

export interface Run {
  id: string
  thread_id: string
  user_id: string | null  // Added for efficient navigation
  status: 'queued' | 'running' | 'completed' | 'failed' | 'cancelled'
  created_at: string
  started_at: string | null
  finished_at: string | null
  error: string | null
  retry_count: number
  max_retries: number
  original_run_id: string | null
  // API returns metadata_ due to Pydantic alias
  metadata?: Record<string, unknown> | null
  metadata_?: Record<string, unknown> | null
}

export interface RunWithDetails extends Run {
  user: User | null
  input_message: Message | null
  output_message: Message | null
  events: RunEvent[]
}

export interface RunEvent {
  id: number
  seq: number
  type: string // run.created, assistant.token, tool.started, etc.
  data: Record<string, unknown> | null
  created_at: string
}

export interface HealthResponse {
  status: string
  environment: string
  database: string
  redis: string
  llm: {
    provider: string
    configured: string
    status: string
  }
}

// Request Types

export interface CreateUserRequest {
  phone_number?: string
  email?: string
  display_name?: string
  timezone?: string
}

export interface CreateThreadRequest {
  title?: string
}

export interface CreateMessageRequest {
  content: string
  thread_id?: string
}

// Pagination

export interface PaginatedResponse<T> {
  items: T[]
  total: number
  page: number
  limit: number
}
