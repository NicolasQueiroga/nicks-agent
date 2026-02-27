# Nick's API

A local-first, production-grade chat backend built with FastAPI, PostgreSQL (with pgvector), and Redis.

## Features

- **User System**: Multi-user support with per-user API keys and isolated data
- **Eternal Conversation**: Each user has a "main thread" for continuous conversation
- **Simple API**: Just `POST /v1/messages` - no thread management needed
- **SSE Streaming**: Real-time token streaming via Server-Sent Events
- **Local-first LLM**: Supports Ollama, LM Studio, vLLM with OpenAI fallback
- **Idempotency**: Prevent duplicate messages with `Idempotency-Key` header
- **Cancel-previous**: New messages automatically cancel in-progress generations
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

## Quick Start

### Prerequisites

- Python 3.12+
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

| Variable | Description | Default |
|----------|-------------|---------|
| `API_KEY` | Admin API key | `dev-api-key-change-me` |
| `DATABASE_URL` | PostgreSQL URL | `postgresql+asyncpg://...` |
| `REDIS_URL` | Redis URL | `redis://localhost:6379/0` |
| `LOCAL_LLM_BASE_URL` | Local LLM endpoint | - |
| `LOCAL_LLM_MODEL` | Local model name | `llama3.2` |
| `OPENAI_API_KEY` | OpenAI fallback key | - |
| `OPENAI_MODEL` | OpenAI model | `gpt-4o-mini` |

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

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                        FastAPI                               │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌─────────────┐  │
│  │ /v1/users│  │/v1/threads│ │/v1/messages│ │  /v1/runs   │  │
│  └──────────┘  └──────────┘  └──────────┘  └─────────────┘  │
└──────────────────────────┬──────────────────────────────────┘
                           │
        ┌──────────────────┼──────────────────┐
        │                  │                  │
        ▼                  ▼                  ▼
┌───────────────┐  ┌───────────────┐  ┌───────────────┐
│   PostgreSQL  │  │     Redis     │  │  LLM Provider │
│   + pgvector  │  │               │  │               │
│               │  │ - Streams     │  │ - Local       │
│ - users       │  │ - Cache       │  │ - OpenAI      │
│ - threads     │  │ - Rate limit  │  │ - Stub        │
│ - messages    │  │ - Memory      │  │               │
│ - runs        │  │ - Locks       │  └───────────────┘
└───────────────┘  └───────────────┘
```

## Postman Collection

Import from `priv/postman/`:
- `nicks-api.postman_collection.json` - All API requests
- `nicks-api.postman_environment.json` - Environment template

## License

MIT
