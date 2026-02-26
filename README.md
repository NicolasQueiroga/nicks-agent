# Nick's API

A local-first, production-grade chat backend built with FastAPI, PostgreSQL (with pgvector), and Redis.

## Features

- **Async end-to-end**: FastAPI async, SQLAlchemy async, Redis async
- **SSE streaming**: Real-time token streaming via Server-Sent Events
- **Local-first LLM**: Supports Ollama, LM Studio, vLLM with OpenAI fallback
- **Redis-powered**:
  - Event streaming (Redis Streams) for SSE coordination
  - Response caching with prompt hashing
  - Rate limiting (sliding window)
  - Short-term memory (last N messages per thread)
- **PostgreSQL with pgvector**: Durable storage with vector embedding support
- **Production-ready**:
  - Structured logging with request IDs
  - API key authentication
  - Alembic migrations
  - Docker Compose setup

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                        FastAPI                               │
│  ┌─────────┐  ┌─────────┐  ┌─────────┐  ┌─────────────────┐ │
│  │ /health │  │/threads │  │/messages│  │ /runs/{id}/events│ │
│  └─────────┘  └─────────┘  └─────────┘  └─────────────────┘ │
└──────────────────────────┬──────────────────────────────────┘
                           │
        ┌──────────────────┼──────────────────┐
        │                  │                  │
        ▼                  ▼                  ▼
┌───────────────┐  ┌───────────────┐  ┌───────────────┐
│   PostgreSQL  │  │     Redis     │  │  LLM Provider │
│   + pgvector  │  │   (Streams,   │  │ (Local/OpenAI │
│               │  │    Cache,     │  │    /Stub)     │
│ - threads     │  │  Rate Limit,  │  └───────────────┘
│ - messages    │  │   Memory)     │
│ - runs        │  └───────────────┘
│ - run_events  │
│ - memory_items│
└───────────────┘
```

## Quick Start

### Prerequisites

- Python 3.12+
- Docker and Docker Compose
- [uv](https://github.com/astral-sh/uv) (recommended) or pip

### 1. Install uv (if not already installed)

```bash
# macOS/Linux
curl -LsSf https://astral.sh/uv/install.sh | sh

# Or with pip
pip install uv
```

### 2. Clone and setup

```bash
cd nicks-api

# Create virtual environment and install dependencies
uv venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
uv sync

# Or install with pip
uv pip install -e ".[dev]"
```

### 3. Start infrastructure

```bash
# Start PostgreSQL and Redis
docker compose up -d postgres redis

# Wait for services to be ready
docker compose logs -f
```

### 4. Configure environment

```bash
# Copy example environment file
cp .env.example .env

# Edit .env with your settings
# At minimum, set a secure API_KEY
```

### 5. Run database migrations

```bash
# Apply migrations
alembic upgrade head
```

### 6. Start the API

```bash
# Development mode with auto-reload
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Or run the module directly
python -m app.main
```

### 7. Test the API

```bash
# Health check
curl http://localhost:8000/health

# Create a thread
curl -X POST http://localhost:8000/v1/threads \
  -H "X-API-Key: your-api-key" \
  -H "Content-Type: application/json" \
  -d '{"title": "My first chat"}'

# Response:
# {"id": "abc123...", "title": "My first chat", "created_at": "...", "updated_at": "..."}

# Post a message (this starts generation)
curl -X POST http://localhost:8000/v1/threads/{thread_id}/messages \
  -H "X-API-Key: your-api-key" \
  -H "Content-Type: application/json" \
  -d '{"content": "Hello, how are you?", "role": "user"}'

# Response:
# {"message": {...}, "run": {"id": "run123...", "status": "queued", ...}}

# Stream the response via SSE
curl -N http://localhost:8000/v1/runs/{run_id}/events \
  -H "X-API-Key: your-api-key" \
  -H "Accept: text/event-stream"

# SSE events:
# id: 1234567890-0
# event: run.created
# data: {"run_id": "...", "thread_id": "..."}
#
# id: 1234567890-1
# event: message.created
# data: {"role": "assistant", "provider": "local"}
#
# id: 1234567890-2
# event: assistant.token
# data: {"token": "Hello"}
# ...
# event: run.completed
# data: {"run_id": "...", "message_id": "..."}
```

## Configuration

All configuration is via environment variables:

| Variable | Description | Default |
|----------|-------------|---------|
| `ENV` | Environment (development/staging/production) | `development` |
| `LOG_LEVEL` | Logging level | `INFO` |
| `API_KEY` | API key for authentication | `dev-api-key-change-me` |
| `DATABASE_URL` | PostgreSQL connection URL | `postgresql+asyncpg://...` |
| `REDIS_URL` | Redis connection URL | `redis://localhost:6379/0` |
| `LOCAL_LLM_BASE_URL` | Local LLM endpoint (Ollama, etc.) | - |
| `LOCAL_LLM_MODEL` | Local model name | `llama3.2` |
| `LOCAL_LLM_TIMEOUT` | Request timeout in seconds | `60` |
| `OPENAI_API_KEY` | OpenAI API key (fallback) | - |
| `OPENAI_MODEL` | OpenAI model name | `gpt-4o-mini` |
| `RATE_LIMIT_REQUESTS` | Max requests per window | `60` |
| `RATE_LIMIT_WINDOW_SECONDS` | Rate limit window | `60` |
| `LLM_CACHE_TTL` | Cache TTL in seconds | `600` |

## LLM Provider Selection

The system uses a local-first approach:

1. **If `LOCAL_LLM_BASE_URL` is set**: Uses local OpenAI-compatible endpoint
   - Supports: Ollama, LM Studio, vLLM, any OpenAI-compatible server
   - Falls back to OpenAI if local fails (when configured)

2. **If only `OPENAI_API_KEY` is set**: Uses OpenAI directly

3. **If nothing is configured**: Uses stub provider (deterministic responses)

### Using with Ollama

```bash
# Start Ollama
ollama serve

# Pull a model
ollama pull llama3.2

# Configure nicks-api
export LOCAL_LLM_BASE_URL=http://localhost:11434/v1
export LOCAL_LLM_MODEL=llama3.2
```

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/health` | Health check |
| `POST` | `/v1/threads` | Create a thread |
| `GET` | `/v1/threads/{id}` | Get a thread |
| `POST` | `/v1/threads/{id}/messages` | Create message & start generation |
| `GET` | `/v1/threads/{id}/messages` | List messages in thread |
| `GET` | `/v1/runs/{id}` | Get run status |
| `GET` | `/v1/runs/{id}/events` | SSE stream for run events |

## SSE Events

When streaming via `/v1/runs/{run_id}/events`:

| Event Type | Description |
|------------|-------------|
| `run.created` | Run has started |
| `run.cache_hit` | Response served from cache |
| `message.created` | Assistant message started |
| `assistant.token` | Individual token from assistant |
| `assistant.completed` | Assistant message completed |
| `run.completed` | Run finished successfully |
| `run.failed` | Run failed with error |
| `error` | An error occurred |

Supports reconnection via `Last-Event-ID` header or `last_id` query param.

## Development

### Running tests

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=app

# Run specific test file
pytest tests/test_threads.py -v
```

### Code quality

```bash
# Format and lint
ruff check --fix .
ruff format .

# Type checking
mypy src/
```

### Generate uv.lock

```bash
uv lock
```

### Database migrations

```bash
# Create a new migration
alembic revision --autogenerate -m "Description"

# Apply migrations
alembic upgrade head

# Rollback one migration
alembic downgrade -1
```

## Docker

### Full stack with Docker Compose

```bash
# Start everything (postgres + redis + api)
docker compose --profile with-api up -d

# View logs
docker compose logs -f api
```

### Build API image only

```bash
docker build -t nicks-api .
```

## Redis Key Patterns

| Pattern | Purpose |
|---------|---------|
| `run:{run_id}:events` | Redis Stream for run events |
| `thread:{thread_id}:recent` | Last N messages (list) |
| `rl:{identifier}:{window}` | Rate limit counter |
| `cache:llm:{hash}` | Cached LLM response |

## Database Schema

- **threads**: Conversation sessions
- **messages**: Chat messages (user/assistant/system)
- **runs**: Generation execution tracking
- **run_events**: Event audit log
- **memory_items**: Vector storage (pgvector) for future RAG

## License

MIT
