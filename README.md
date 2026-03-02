# Nick's API

A local-first, production-grade chat backend built with FastAPI, PostgreSQL (with pgvector), and Redis.

## Features

- **User System**: Multi-user support with per-user API keys and isolated data
- **Eternal Conversation**: Each user has a "main thread" for continuous conversation
- **Simple API**: Just `POST /v1/messages` - no thread management needed
- **UUIDv7**: Time-ordered IDs for natural sorting and better index performance
- **SSE Streaming**: Real-time token streaming via Server-Sent Events
- **Local-first LLM**: Supports Ollama, LM Studio, vLLM with OpenAI fallback
- **Idempotency**: Prevent duplicate messages with `Idempotency-Key` header
- **Cancel-previous**: New messages automatically cancel in-progress generations
- **Retry Policy**: Automatic retries with exponential backoff for failed runs
- **Celery Workers**: Background task processing for scalable generation
- **Admin Dashboard**: React-based UI for managing users, threads, and runs
- **Redis-powered**:
  - Event streaming (Redis Streams) for SSE
  - Response caching with prompt hashing
  - Rate limiting (sliding window)
  - Short-term memory (last N messages per thread)
  - Run locking and cancellation
- **PostgreSQL + pgvector**: Durable storage with vector embedding support
- **Production-ready**:
  - Structured logging with request IDs
  - Async end-to-end (FastAPI, SQLAlchemy, Redis)
  - Alembic migrations
  - Docker Compose setup
  - GitHub Actions CI/CD

## Quick Start

### Prerequisites

- Python 3.14+ (for stdlib UUIDv7 support)
- Node.js 18+ (for admin dashboard)
- Docker and Docker Compose
- [uv](https://github.com/astral-sh/uv) (recommended)

### Setup

```bash
# Install dependencies
make install

# Start services and run migrations
make init

# Start the server
make run
```

Or step by step:

```bash
# 1. Install uv
curl -LsSf https://astral.sh/uv/install.sh | sh

# 2. Install dependencies
uv sync

# 3. Copy and edit .env
cp .env.example .env

# 4. Start postgres + redis
make up

# 5. Run migrations
make migrate

# 6. Start server
make run
```

### Test the API

```bash
# Health check (no auth)
curl http://localhost:8000/health

# Create a user (admin only)
curl -X POST http://localhost:8000/v1/users \
  -H "X-API-Key: your-secret-api-key-here" \
  -H "Content-Type: application/json" \
  -d '{"phone_number": "+5511999999999", "display_name": "Test User"}'

# Save the returned api_key, then send a message
curl -X POST http://localhost:8000/v1/messages \
  -H "X-API-Key: napi_your_user_key" \
  -H "Content-Type: application/json" \
  -d '{"content": "Hello!"}'

# Stream the response
curl -N http://localhost:8000/v1/runs/{run_id}/events \
  -H "X-API-Key: napi_your_user_key"
```

## Admin Dashboard

The admin dashboard is a React + Vite application for managing users, threads, and runs.

### Development

```bash
# Terminal 1: Start API
make run

# Terminal 2: Install and start dashboard
make web-install  # First time only
make web          # http://localhost:3000
```

In development, the Vite dev server proxies `/api` requests to `localhost:8000`.

### Features

- **Dashboard**: System health, stats overview
- **Users**: Hierarchical navigation (Users → Threads → Chat), manage API keys
- **Runs**: Table-based monitoring with status tabs, time filters, deep linking
- **Chat View**: Smart auto-expand for failed runs, event timeline, retry/cancel actions
- **Playground**: SSE streaming chat with markdown rendering
- **Performance**: Code splitting, error boundaries, optimized caching

### Production Deployment

The dashboard is deployed separately from the API (e.g., Vercel, Cloudflare Pages).

```bash
# Build for production
cd web
npm run build  # Output in web/dist/
```

**Environment variables** (set in deployment platform):

| Variable | Description | Example |
|----------|-------------|---------|
| `VITE_API_URL` | API base URL | `https://api.example.com` |
| `VITE_API_KEY` | Admin API key (auto-auth) | `your-admin-key` |

When `VITE_API_KEY` is set, the dashboard auto-authenticates (no login page).

## Celery Workers

For production workloads, use Celery workers for background generation instead of in-process asyncio.

### Development (asyncio - default)

```bash
# Single process, no workers needed
make run
```

### Production (Celery)

```bash
# Terminal 1: API (thin, just enqueues tasks)
USE_CELERY=true make run

# Terminal 2: Worker (does the actual generation)
make worker

# Optional: Monitoring UI
make flower  # http://localhost:5555
```

### Configuration

| Variable | Description | Default |
|----------|-------------|---------|
| `USE_CELERY` | Enable Celery workers | `false` |
| `CELERY_TASK_TIME_LIMIT` | Hard timeout (seconds) | `600` |
| `CELERY_TASK_SOFT_TIME_LIMIT` | Soft timeout (seconds) | `540` |
| `CELERY_WORKER_CONCURRENCY` | Workers per process | `4` |

### Docker Compose

```bash
# Start API + Worker
docker compose --profile api --profile worker up
```

## Deployment

### Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              Production Setup                                │
└─────────────────────────────────────────────────────────────────────────────┘

     ┌──────────────┐         ┌──────────────┐         ┌──────────────┐
     │   Dashboard  │         │     API      │         │   Workers    │
     │   (Static)   │         │  (FastAPI)   │         │  (Celery)    │
     │              │         │              │         │              │
     │ Vercel /     │  ──────▶│ Your Server  │◀──────▶ │ Your Server  │
     │ Cloudflare   │   HTTP  │ / Container  │  Redis  │ / Container  │
     └──────────────┘         └──────────────┘         └──────────────┘
                                     │
                    ┌────────────────┼────────────────┐
                    │                │                │
                    ▼                ▼                ▼
             ┌───────────┐    ┌───────────┐    ┌───────────┐
             │ PostgreSQL│    │   Redis   │    │    LLM    │
             │           │    │           │    │  Provider │
             └───────────┘    └───────────┘    └───────────┘
```

### Component Deployment

#### 1. API Server

Deploy as a container or on a VM:

```bash
# Environment variables
DATABASE_URL=postgresql+asyncpg://user:pass@db:5432/nicks_api
REDIS_URL=redis://redis:6379/0
API_KEY=your-secure-admin-key
CORS_ORIGINS=["https://admin.yourdomain.com"]
USE_CELERY=true  # If using workers

# For LLM
LOCAL_LLM_BASE_URL=http://ollama:11434/v1
# or
OPENAI_API_KEY=sk-...
```

#### 2. Celery Workers

Same image, different entrypoint:

```bash
celery -A app.worker.celery_app worker --loglevel=info -Q default,generation
```

Scale horizontally as needed.

#### 3. Admin Dashboard

Deploy to static hosting (Vercel, Cloudflare Pages, Netlify):

```bash
# Build command
cd web && npm run build

# Output directory
web/dist

# Environment variables
VITE_API_URL=https://api.yourdomain.com
VITE_API_KEY=your-admin-api-key
```

### Docker Compose (Full Stack)

```bash
# Production with all services
docker compose --profile api --profile worker up -d
```

## API Reference

### Authentication

All endpoints (except `/health`) require an API key via `X-API-Key` header.

| Key Type | Format | Access |
|----------|--------|--------|
| Admin | Set via `API_KEY` env var | Full access to all resources |
| User | `napi_<64 hex chars>` | Access only to own data |

### Endpoints

#### Health

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/health` | None | Health check |

#### Users (Admin)

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `POST` | `/v1/users` | Admin | Create user (returns API key) |
| `GET` | `/v1/users` | Admin | List all users |
| `GET` | `/v1/users/{id}` | Admin | Get user by ID |
| `DELETE` | `/v1/users/{id}` | Admin | Delete user and all data |
| `POST` | `/v1/users/{id}/regenerate-key` | Admin | Regenerate user's API key |

#### Users (Self)

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/v1/users/me` | User | Get own profile |
| `POST` | `/v1/users/me/regenerate-key` | User | Regenerate own API key |

#### Messages (Simple API) ⭐

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `POST` | `/v1/messages` | User | Send message (uses main thread) |
| `GET` | `/v1/messages` | User | Get message history |

Query params:
- `thread_id`: Use specific thread instead of main
- `stream=true`: Stream response via SSE

Headers:
- `Idempotency-Key`: Prevent duplicate messages (24h TTL)
- `Accept: text/event-stream`: Enable streaming

#### Threads

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/v1/threads/main` | User | Get main thread |
| `GET` | `/v1/threads` | User | List all threads |
| `POST` | `/v1/threads` | User | Create new thread |
| `GET` | `/v1/threads/{id}` | User | Get thread |
| `DELETE` | `/v1/threads/{id}` | User | Delete thread (not main) |

#### Messages (Thread API)

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `POST` | `/v1/threads/{id}/messages` | User | Create message in thread |
| `GET` | `/v1/threads/{id}/messages` | User | List messages in thread |

#### Runs

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/v1/runs/{id}` | User | Get run status |
| `POST` | `/v1/runs/{id}/cancel` | User | Cancel run |
| `POST` | `/v1/runs/{id}/retry` | User | Retry failed run |
| `GET` | `/v1/runs/{id}/events` | User | Stream events (SSE) |

### SSE Events

| Event | Description |
|-------|-------------|
| `run.created` | Run started |
| `run.cache_hit` | Response from cache |
| `message.created` | Assistant message started |
| `assistant.token` | Token from assistant |
| `assistant.completed` | Message complete |
| `run.completed` | Run finished |
| `run.failed` | Run failed |
| `run.cancelled` | Run cancelled |

## Makefile Commands

```bash
make help           # Show all commands

# Setup
make install        # Install dependencies
make init           # First-time setup (services + migrations)

# Development
make dev            # Start services and run server
make run            # Run server only
make test           # Run tests
make lint           # Run linter
make ci             # Run all CI checks locally

# Celery
make worker         # Run Celery worker
make worker-dev     # Worker with auto-reload
make beat           # Run Celery beat (scheduled tasks)
make flower         # Monitoring UI (port 5555)

# Web Dashboard
make web-install    # Install web dependencies
make web            # Run dashboard dev server (port 3000)
make web-build      # Build for production

# Services
make up             # Start postgres + redis
make down           # Stop services
make logs           # Show logs

# Database
make migrate        # Run migrations
make migrate-new msg="description"  # Create migration
make db-shell       # Postgres shell
make redis-cli      # Redis CLI

# Cleanup
make clean          # Remove cache files
make nuke           # Delete all docker volumes (data loss!)
```

## Configuration

### API Server

| Variable | Description | Default |
|----------|-------------|---------|
| `API_KEY` | Admin API key | `dev-api-key-change-me` |
| `DATABASE_URL` | PostgreSQL URL | `postgresql+asyncpg://...` |
| `REDIS_URL` | Redis URL | `redis://localhost:6379/0` |
| `CORS_ORIGINS` | Allowed origins (JSON array) | `["http://localhost:3000"]` |
| `LOCAL_LLM_BASE_URL` | Local LLM endpoint | - |
| `LOCAL_LLM_MODEL` | Local model name | `llama3.2` |
| `OPENAI_API_KEY` | OpenAI fallback key | - |
| `OPENAI_MODEL` | OpenAI model | `gpt-4o-mini` |
| `USE_CELERY` | Use Celery for generation | `false` |

### Admin Dashboard

| Variable | Description | Default |
|----------|-------------|---------|
| `VITE_API_URL` | API base URL | `/api` (proxy) |
| `VITE_API_KEY` | Admin key (auto-auth) | - |

## LLM Provider Selection

1. **Local first**: If `LOCAL_LLM_BASE_URL` is set, uses local endpoint (Ollama, LM Studio, vLLM)
2. **OpenAI fallback**: If local fails and `OPENAI_API_KEY` is set
3. **Stub**: If nothing configured, returns deterministic responses

### Using with Ollama

```bash
ollama serve
ollama pull llama3.2

export LOCAL_LLM_BASE_URL=http://localhost:11434/v1
export LOCAL_LLM_MODEL=llama3.2
```

## Postman Collection

Import from `priv/postman/`:
- `nicks-api.postman_collection.json` - All API requests
- `nicks-api.postman_environment.json` - Environment template

## License

MIT
