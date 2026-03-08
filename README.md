# Nick's Agent

A local-first, production-grade AI agent backend — the infrastructure for a personal super-agent with tool execution, hierarchical memory, agent skills, and a sandboxed execution environment. Designed for **10M+ simultaneous users** and **1000+ concurrent sandbox executions**.

> Current phase: Core API + Celery workers + Admin dashboard + Event durability (Phases 1–5 complete)

## Features

### Core API
- **User System** — multi-user with per-user API keys, isolated data, and a unique `main` thread per user
- **Simple API** — just `POST /v1/messages`, no thread management required
- **UUIDv7** — time-ordered IDs for natural sorting and better B-tree performance
- **SSE Streaming** — real-time token streaming via Server-Sent Events with Redis Streams
- **Event Durability** — key events persisted to Postgres; SSE replays from DB if Redis stream expires
- **Idempotency** — `Idempotency-Key` header prevents duplicate messages
- **Cancel-previous** — new messages automatically cancel in-progress generations
- **Retry Policy** — exponential backoff with configurable limits

### Execution
- **Celery Workers** — background task processing; toggle via `USE_CELERY=true`
- **Dead-letter Queue** — permanently failed tasks stored in Redis for admin inspection
- **Run Lifecycle** — full audit trail: `run.created → run.started → llm.request → assistant.completed → run.completed`

### Infrastructure
- **Redis** — event streams, response cache, rate limiting, short-term memory, run locking
- **PostgreSQL + pgvector** — durable storage, ready for vector embeddings (Phase 6)
- **Admin Dashboard** — React + Vite UI for managing users, runs, and debugging
- **Structured Logging** — JSON in production, colored console in dev, request ID correlation

## Quick Start

### Prerequisites
- Python 3.14+ (stdlib UUIDv7)
- Node.js 18+ (admin dashboard)
- Docker + Docker Compose
- [uv](https://github.com/astral-sh/uv)

### One-command dev setup

```bash
# From zero to running (asyncio mode)
make dev

# From zero with Celery worker + beat (one terminal)
make dev-celery
```

`make dev` handles everything: creates `.env` if missing, starts Docker, waits for healthy, runs migrations, starts the API.

### Step by step

```bash
# 1. Install uv (if not already installed)
curl -LsSf https://astral.sh/uv/install.sh | sh

# 2. Copy and configure .env
cp .env.example .env
# Edit .env: set API_KEY, OPENAI_API_KEY or LOCAL_LLM_BASE_URL

# 3. From zero to running
make dev
```

### Test the API

```bash
# Health check (no auth)
curl http://localhost:8000/health

# Onboarding: create first admin user
curl -X POST http://localhost:8000/v1/users/onboarding/setup \
  -H "Content-Type: application/json" \
  -d '{"email": "admin@example.com", "display_name": "Admin"}'
# → returns api_key, save it

# Create a regular user
curl -X POST http://localhost:8000/v1/users \
  -H "X-API-Key: <admin-key>" \
  -H "Content-Type: application/json" \
  -d '{"email": "user@example.com", "display_name": "Test User"}'
# → returns api_key for this user

# Send a message (uses the user's main thread)
curl -X POST http://localhost:8000/v1/messages \
  -H "X-API-Key: napi_<user-key>" \
  -H "Content-Type: application/json" \
  -d '{"content": "Hello!"}'

# Stream the response
curl -N "http://localhost:8000/v1/runs/<run_id>/events?api_key=napi_<user-key>"
```

## Admin Dashboard

```bash
make web       # install deps + start at http://localhost:3000
make web-build # production build → web/dist/
```

**Dashboard sections:**
- **Dashboard** — system stats overview
- **Users** — hierarchical navigation (Users → Threads → Chat), manage API keys
- **Runs** — table monitoring with status tabs, time filters, deep linking
- **Chat View** — event timeline, retry/cancel, failed runs auto-expand
- **Playground** — SSE streaming chat with markdown rendering

**Production deployment** (Vercel, Cloudflare Pages, Netlify):

| Variable | Description |
|----------|-------------|
| `VITE_API_URL` | API base URL, e.g. `https://api.example.com` |
| `VITE_API_KEY` | Admin key — enables auto-auth (no login page) |

## Celery Workers

```bash
# Dev: API + worker + beat in one terminal
make dev-celery

# Or individually:
make worker      # generation queue
make beat        # scheduled tasks (daily prune, etc.)
make flower      # monitoring UI at http://localhost:5555
```

**Dead-letter inspection** (admin only):
```bash
GET  /v1/admin/dead-letters        # list permanently failed tasks
DELETE /v1/admin/dead-letters/{id} # acknowledge a dead letter
DELETE /v1/admin/dead-letters      # bulk clear
```

## Make Commands

```bash
make help          # show all commands

# Quick start
make dev           # from zero to running (asyncio mode)
make dev-celery    # from zero + Celery worker + beat

# Code quality
make ci            # auto-fix lint/format, verify, test — run before pushing
make fix           # auto-fix lint + format only
make test          # run tests
make test-cov      # run tests with coverage

# Services
make up            # start postgres + redis
make down          # stop all services
make ps            # show running services
make logs          # tail logs

# Database
make migrate       # run migrations
make migrate-new msg="description"  # create migration
make db-shell      # postgres shell
make redis-cli     # redis CLI

# Web
make web           # install deps + start dashboard
make web-build     # build for production

# Cleanup
make clean         # remove cache files
make nuke          # ⚠️ delete all docker volumes
```

## API Reference

### Authentication

| Key Type | Format | Access |
|----------|--------|--------|
| Admin | Set via `API_KEY` env var | Full access |
| User | `napi_<64 hex chars>` | Own data only |

### Endpoints

#### Health
| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/health` | None | Health + LLM provider status |

#### Users (Admin)
| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/v1/users` | Create user |
| `GET` | `/v1/users` | List users |
| `GET` | `/v1/users/{id}` | Get user |
| `DELETE` | `/v1/users/{id}` | Delete user |
| `POST` | `/v1/users/{id}/regenerate-key` | Regenerate API key |
| `POST` | `/v1/users/{id}/promote` | Grant admin |
| `POST` | `/v1/users/{id}/demote` | Revoke admin |

#### Messages (Simple API ⭐)
| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/v1/messages` | Send message (uses main thread) |
| `GET` | `/v1/messages` | Get message history |

Headers: `Idempotency-Key` to prevent duplicates.

#### Threads
| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/v1/threads` | List threads |
| `POST` | `/v1/threads` | Create thread |
| `GET` | `/v1/threads/{id}` | Get thread |
| `DELETE` | `/v1/threads/{id}` | Delete thread |
| `POST` | `/v1/threads/{id}/messages` | Send message to thread |
| `GET` | `/v1/threads/{id}/messages` | List messages |

#### Runs
| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/v1/runs` | List runs |
| `GET` | `/v1/runs/stats` | Aggregated stats |
| `GET` | `/v1/runs/{id}` | Get run |
| `GET` | `/v1/runs/{id}/details` | Full run (messages + events) |
| `POST` | `/v1/runs/{id}/cancel` | Cancel run |
| `POST` | `/v1/runs/{id}/retry` | Retry failed run |
| `GET` | `/v1/runs/{id}/events` | Stream events (SSE) |
| `GET` | `/v1/runs/{id}/events/list` | List persisted events |

#### Admin
| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/v1/admin/dead-letters` | List dead-lettered tasks |
| `DELETE` | `/v1/admin/dead-letters/{run_id}` | Acknowledge dead letter |
| `DELETE` | `/v1/admin/dead-letters` | Clear all dead letters |

### SSE Events

| Event | Persisted | Data |
|-------|:---------:|------|
| `run.created` | ✅ | `run_id`, `thread_id`, `user_id`, `trigger_message_id` |
| `run.started` | ✅ | `run_id` |
| `llm.request` | ✅ | `provider`, `model`, `message_count`, `prompt_hash` |
| `llm.cache_hit` | ✅ | `prompt_hash`, `provider` |
| `message.created` | ✅ | `role`, `provider`, `model` |
| `assistant.token` | ❌ | `token` (high volume, SSE only) |
| `assistant.completed` | ✅ | `message_id`, `content_length`, `provider`, `model` |
| `run.completed` | ✅ | `message_id`, `provider`, `model`, `duration_ms` |
| `run.failed` | ✅ | `error`, `error_type` |
| `run.cancelled` | ✅ | `reason`, `partial_message_id` |

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `API_KEY` | `dev-api-key-change-me` | Admin API key |
| `DATABASE_URL` | `postgresql+asyncpg://...` | PostgreSQL URL |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis URL |
| `CORS_ORIGINS` | `["http://localhost:3000"]` | Allowed origins |
| `LOCAL_LLM_BASE_URL` | — | Local LLM endpoint (MLX, vLLM) |
| `LOCAL_LLM_MODEL` | `Qwen/Qwen3-4B` | Local model name |
| `OPENAI_API_KEY` | — | OpenAI fallback key |
| `OPENAI_MODEL` | `gpt-5-mini` | OpenAI model |
| `EMBEDDING_BASE_URL` | — | Embedding server (OpenAI-compatible) |
| `EMBEDDING_MODEL` | `nomic-embed-text` | Embedding model name |
| `EMBEDDING_DIMENSION` | `768` | Embedding vector dimension |
| `USE_CELERY` | `false` | Use Celery (vs asyncio) |
| `SHORT_TERM_MEMORY_SIZE` | `15` | Recent messages per thread |
| `EVENT_RETENTION_DAYS` | `365` | Keep events for N days |

## LLM Provider Selection

1. **Local first** — `LOCAL_LLM_BASE_URL` (MLX locally, vLLM in production)
2. **OpenAI fallback** — if local fails and `OPENAI_API_KEY` is set
3. **Stub** — deterministic responses when nothing is configured

Models used: **Qwen3-4B** (reasoning, local) → **gpt-5-mini** (OpenAI fallback).

## Embedding Provider

Embedding runs as a **separate service** on its own port, exposing an OpenAI-compatible `/v1/embeddings` endpoint. Configure via `EMBEDDING_BASE_URL` (e.g. `http://localhost:8200/v1`). Falls back to a stub (zero vectors) if not set.

```bash
# Local dev: start vLLM repo servers
cd ~/Documents/vLLM && make local

# Then in nicks-agent .env:
LOCAL_LLM_BASE_URL=http://localhost:8100/v1
LOCAL_LLM_MODEL=mlx-community/Qwen3-4B-4bit
EMBEDDING_BASE_URL=http://localhost:8200/v1
EMBEDDING_MODEL=nomic-embed-text
```

## Project Structure

```
src/app/
├── api/
│   ├── middleware.py        # Rate limit, logging, request ID
│   ├── deps.py              # FastAPI dependencies
│   └── routes/
│       ├── admin.py         # Dead-letter inspection
│       ├── health.py
│       ├── messages.py
│       ├── runs.py
│       ├── threads.py
│       └── users.py
├── core/                    # Config, logging, security, JSON
├── db/
│   ├── session.py
│   └── models/              # Per-domain models (user, thread, message, run, memory)
├── schemas/                 # Per-domain Pydantic schemas
├── services/
│   ├── auth/                # User auth, API key management
│   ├── llm/                 # Provider abstraction (local, OpenAI, stub)
│   ├── redis/               # Client, cache, events, memory, ratelimit
│   └── runs/                # Generator, cleanup, lock
└── worker/
    ├── celery_app.py
    └── tasks.py             # generate_run, prune_old_runs

tests/
├── api/                     # test_messages, test_runs, test_sse, test_threads
└── services/                # test_llm_providers, test_rate_limiting
```

## Postman Collection

Import from `priv/postman/`:
- `nicks-api.postman_collection.json`
- `nicks-api.postman_environment.json`

## License

MIT
