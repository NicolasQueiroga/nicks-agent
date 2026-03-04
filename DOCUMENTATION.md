# Nick's Agent — Technical Documentation

> Production-grade AI agent backend: FastAPI + PostgreSQL (pgvector) + Redis + Celery.
> Designed for 10M+ simultaneous users and 1000+ concurrent sandbox executions (roadmap).

---

## Table of Contents

1. [Architecture Overview](#architecture-overview)
2. [Project Structure](#project-structure)
3. [Technology Stack](#technology-stack)
4. [Database Schema](#database-schema)
5. [Redis Architecture](#redis-architecture)
6. [LLM Provider System](#llm-provider-system)
7. [Run Lifecycle & Events](#run-lifecycle--events)
8. [API Endpoints](#api-endpoints)
9. [SSE Streaming](#sse-streaming)
10. [Authentication & Security](#authentication--security)
11. [Celery Workers](#celery-workers)
12. [Configuration Reference](#configuration-reference)
13. [Testing](#testing)

---

## Architecture Overview

```
┌──────────────────────────────────────────────────────────────────┐
│                          CLIENT                                   │
│              (webapp, CLI, mobile, admin dashboard)               │
└──────────────────────────────┬───────────────────────────────────┘
                               │ HTTP / SSE
                               ▼
┌──────────────────────────────────────────────────────────────────┐
│                       FASTAPI APPLICATION                         │
│  ┌──────────────┐  ┌────────────┐  ┌──────────┐  ┌───────────┐  │
│  │  Middleware  │  │   Routes   │  │ Schemas  │  │ Lifespan  │  │
│  │ RequestID    │  │ /health    │  │ Pydantic │  │ DB init   │  │
│  │ RateLimit    │  │ /users     │  │ per      │  │ Redis init│  │
│  │ Logging      │  │ /threads   │  │ domain   │  │ LLM init  │  │
│  │              │  │ /messages  │  │          │  │ cleanup   │  │
│  │              │  │ /runs      │  │          │  │           │  │
│  │              │  │ /admin     │  │          │  │           │  │
│  └──────────────┘  └────────────┘  └──────────┘  └───────────┘  │
└──────────────────────┬───────────────────────────────────────────┘
                       │
       ┌───────────────┼───────────────┐
       ▼               ▼               ▼
┌─────────────┐  ┌───────────┐  ┌────────────┐
│ PostgreSQL  │  │   Redis   │  │LLM Provider│
│ + pgvector  │  │           │  │            │
│             │  │ Streams   │  │ Local LLM  │
│ users       │  │ Cache     │  │ (primary)  │
│ threads     │  │ RateLimit │  │ OpenAI     │
│ messages    │  │ Memory    │  │ (fallback) │
│ runs        │  │ Locks     │  │ Stub       │
│ run_events  │  │ Dead-lttr │  │ (safety)   │
│ memory_items│  └───────────┘  └────────────┘
└─────────────┘
       │
       │ (Celery)
       ▼
┌─────────────┐
│   Workers   │
│ generation  │
│ embedding   │
│ (future)    │
│ tools       │
│ (future)    │
└─────────────┘
```

### Message Generation Flow

```
1. POST /v1/messages
   → Create user message in Postgres
   → Create run (status=queued)
   → Enqueue Celery task (or asyncio task in dev)
   → Return immediately with message + run_id

2. Celery worker picks up generate_run(run_id):
   → Update run → running
   → Emit run.created, run.started to Redis Stream
   → Load context from Redis (Postgres fallback)
   → Check LLM cache
   → Stream tokens from LLM → emit assistant.token events
   → Persist assistant message to Postgres
   → Update short-term memory in Redis
   → Persist key events to Postgres (run_events)
   → Emit run.completed
   → Update run → completed

3. Client GET /v1/runs/{id}/events (SSE)
   → Stream from Redis (real-time)
   → Fallback to Postgres if Redis stream expired (DB replay)
```

---

## Project Structure

```
src/app/
├── __init__.py              # Version
├── main.py                  # FastAPI entrypoint + lifespan
│
├── api/
│   ├── __init__.py          # Router aggregation
│   ├── deps.py              # FastAPI dependencies (auth, DB session)
│   ├── middleware.py        # ASGI: RequestID, RateLimit, Logging
│   └── routes/
│       ├── admin.py         # Dead-letter endpoints
│       ├── health.py
│       ├── messages.py      # POST /v1/messages (simple API)
│       ├── runs.py          # Run CRUD, SSE streaming, cancel/retry
│       ├── threads.py
│       └── users.py         # User CRUD, admin ops, onboarding
│
├── core/
│   ├── config.py            # pydantic-settings (env vars)
│   ├── json.py              # orjson wrapper
│   ├── logging.py           # structlog (JSON prod / pretty dev)
│   └── security.py          # API key validation
│
├── db/
│   ├── session.py           # Async engine + session factory
│   └── models/              # One file per domain
│       ├── __init__.py      # Re-exports all models
│       ├── base.py          # DeclarativeBase
│       ├── user.py
│       ├── thread.py
│       ├── message.py
│       ├── run.py           # Run + RunEvent
│       └── memory.py        # MemoryItem (Phase 6 placeholder)
│
├── schemas/                 # Pydantic request/response models
│   ├── __init__.py          # Re-exports + model_rebuild()
│   ├── common.py            # BaseSchema, Health, Error, SSEEvent
│   ├── user.py
│   ├── thread.py
│   ├── message.py
│   ├── run.py               # Run, RunEvent, Stats, Cancel, Retry
│   └── admin.py             # DeadLetter schemas
│
├── services/
│   ├── auth/
│   │   ├── __init__.py
│   │   └── users.py         # API key generation/hashing, user auth
│   ├── llm/
│   │   ├── __init__.py
│   │   ├── base.py          # LLMProvider ABC
│   │   ├── providers.py     # Local, OpenAI, Stub implementations
│   │   └── selector.py      # Fallback chain + stream_with_fallback()
│   ├── redis/
│   │   ├── __init__.py      # Re-exports get_redis, init, close
│   │   ├── client.py        # Connection management (lazy init)
│   │   ├── cache.py         # LLM response cache (SHA-256 hash)
│   │   ├── events.py        # Redis Streams: emit, read, DB fallback
│   │   ├── memory.py        # Short-term message memory (FIFO list)
│   │   └── ratelimit.py     # Sliding window rate limiter
│   └── runs/
│       ├── __init__.py
│       ├── generator.py     # run_generation(), start_generation_task()
│       ├── cleanup.py       # Stale run detection + periodic sweep
│       └── lock.py          # Redis-based per-thread locking
│
└── worker/
    ├── celery_app.py        # Celery config + beat schedule
    └── tasks.py             # generate_run, prune_old_runs

tests/
├── conftest.py              # Shared fixtures (mock Redis, mock DB)
├── api/
│   ├── test_messages.py
│   ├── test_runs.py
│   ├── test_sse.py
│   └── test_threads.py
└── services/
    ├── test_llm_providers.py
    └── test_rate_limiting.py

alembic/
└── versions/                # Chronological migrations
    ├── 20260226_...         # Initial schema
    ├── 20260227_...         # Users, retry fields, admin flag, message status
    ├── 20260228_...         # Soft delete on runs
    ├── 20260301_...         # Backfill cancelled run message_id
    ├── 20260303_...         # Drop thread summary (reverted in favour of pgvector)
    └── 20260304_...         # api_key_hash unique index
```

---

## Technology Stack

| Technology | Version | Purpose |
|------------|---------|---------|
| **Python** | 3.14 | Runtime (stdlib UUIDv7, asyncio) |
| **FastAPI** | ≥0.115 | Web framework |
| **Uvicorn** | ≥0.32 | ASGI server |
| **Pydantic** | ≥2.9 | Validation + settings |
| **SQLAlchemy** | ≥2.0 | Async ORM |
| **asyncpg** | ≥0.30 | PostgreSQL async driver |
| **Alembic** | ≥1.14 | Database migrations |
| **PostgreSQL** | 16 | Primary datastore |
| **pgvector** | Latest | Vector embeddings (Phase 6) |
| **Redis** | 7 | Streams, cache, locks, rate limiting |
| **redis-py** | ≥5.2 | Async Redis client |
| **Celery** | ≥5.4 | Background task processing |
| **httpx** | ≥0.28 | Async HTTP for LLM calls |
| **structlog** | ≥24.4 | Structured logging |
| **orjson** | Latest | Fast JSON serialization |
| **uv** | Latest | Package management |
| **ruff** | ≥0.8 | Lint + format |

---

## Database Schema

### Primary Keys: UUIDv7

All tables use UUIDv7 (RFC 9562) — time-ordered, sequential, naturally sortable:

```python
from uuid import uuid7
id = str(uuid7())  # e.g. "019cb5f4-4b59-74e3-..."
```

**Benefits over UUIDv4:**
- `ORDER BY id` = chronological order (no `ORDER BY created_at` needed)
- Sequential inserts = better B-tree index performance
- First 48 bits = millisecond timestamp (natural time clustering)

### Entity Relationship

```
users (1) ──── (N) threads (1) ──── (N) messages
                         │
                         └── (N) runs (1) ──── (N) run_events
                         │
                         └── (N) memory_items (pgvector, Phase 6)
```

### Tables

#### `users`
| Column | Type | Description |
|--------|------|-------------|
| id | UUID (PK) | UUIDv7 |
| phone_number | VARCHAR(20) | E.164, nullable, unique partial index |
| email | VARCHAR(255) | nullable, unique partial index |
| display_name | VARCHAR(100) | nullable |
| timezone | VARCHAR(50) | default UTC |
| preferences | JSONB | user settings |
| api_key_hash | VARCHAR(255) | SHA-256 of API key, unique partial index |
| is_active | BOOLEAN | default true |
| is_admin | BOOLEAN | default false |
| created_at / updated_at / last_seen_at | TIMESTAMPTZ | |

**Indexes:** `ix_users_phone_number` (unique partial), `ix_users_email` (unique partial), `ix_users_api_key_hash` (unique partial — O(1) auth lookups), `ix_users_is_active`

#### `threads`
| Column | Type | Description |
|--------|------|-------------|
| id | UUID (PK) | UUIDv7 |
| user_id | UUID (FK→users) | CASCADE delete |
| title | VARCHAR(255) | nullable |
| is_main | BOOLEAN | one main thread per user (unique partial index) |
| created_at / updated_at | TIMESTAMPTZ | |

#### `messages`
| Column | Type | Description |
|--------|------|-------------|
| id | UUID (PK) | UUIDv7 |
| thread_id | UUID (FK→threads) | CASCADE delete |
| role | VARCHAR(20) | user / assistant / system |
| content | TEXT | |
| status | VARCHAR(20) | completed / partial (cancelled) |
| metadata | JSONB | `{run_id, provider, model}` for assistant messages |
| created_at | TIMESTAMPTZ | |

#### `runs`
| Column | Type | Description |
|--------|------|-------------|
| id | UUID (PK) | UUIDv7 |
| thread_id | UUID (FK→threads) | CASCADE delete |
| status | VARCHAR(20) | queued → running → completed/failed/cancelled |
| created_at / started_at / finished_at | TIMESTAMPTZ | |
| error | TEXT | error message if failed |
| retry_count / max_retries | INTEGER | backoff tracking |
| original_run_id | UUID (FK→runs) | self-ref for retries |
| metadata | JSONB | `{provider, model, message_id, duration_ms, trigger_message_id}` |
| deleted_at | TIMESTAMPTZ | soft delete |

#### `run_events`
Persistent audit trail. All key events written to Postgres alongside Redis Streams.

| Column | Type | Description |
|--------|------|-------------|
| id | BIGSERIAL (PK) | auto-increment |
| run_id | UUID (FK→runs) | CASCADE delete |
| seq | INTEGER | sequence within run |
| type | VARCHAR(50) | event type (see below) |
| data | JSONB | event payload |
| created_at | TIMESTAMPTZ | |

**Indexes:** `ix_run_events_run_id`, `ix_run_events_run_id_seq` (for ordered replay)

#### `memory_items` (Phase 6 placeholder)
| Column | Type | Description |
|--------|------|-------------|
| id | UUID (PK) | UUIDv7 |
| thread_id | UUID (FK→threads) | SET NULL on delete |
| type | VARCHAR(50) | message / document / archival |
| text | TEXT | content |
| embedding | VECTOR(1536) | OpenAI ada-002 compatible |
| metadata | JSONB | |

---

## Redis Architecture

### Key Patterns

| Key | Type | TTL | Purpose |
|-----|------|-----|---------|
| `run:{run_id}:events` | Stream | 1h (post-completion), 24h (safety) | SSE event delivery |
| `thread:{thread_id}:recent` | List | 24h | Short-term message memory |
| `rl:{identifier}:{window}` | String | Window duration | Rate limit counter |
| `cache:llm:{hash}` | String | 10min | LLM response cache |
| `lock:thread:{thread_id}:run` | String | 10min | Concurrent run prevention |
| `cancel:run:{run_id}` | String | 60s | Cancellation flag |
| `idempotency:{key}` | Hash | 24h | Duplicate message prevention |
| `dead_letter:runs` | List | None | Permanently failed Celery tasks |

### SSE Two-Tier Durability

```
Redis Stream (fast, ephemeral)         Postgres run_events (durable)
─────────────────────────────          ─────────────────────────────
TTL: 1h after completion               Retention: 365 days default
Max: 5000 entries (approx)             Hard delete after 30-day grace

GET /v1/runs/{id}/events:
  if Redis stream exists → stream from Redis
  else                   → replay from Postgres (DB fallback)
```

---

## LLM Provider System

### Provider Interface

```python
class LLMProvider(ABC):
    @property
    def name(self) -> str: ...    # "local", "openai", "stub"

    @property
    def model(self) -> str: ...   # "llama3.2", "gpt-4o-mini", "stub-v1"

    async def stream_chat(
        self, messages: list[dict]
    ) -> AsyncIterator[str]: ...
```

### Selection Logic

```
LOCAL_LLM_BASE_URL set and non-empty?
  YES → LocalOpenAICompatibleProvider (primary)
        + OpenAIProvider (fallback, if OPENAI_API_KEY set)
  NO  → OPENAI_API_KEY set?
          YES → OpenAIProvider (primary)
          NO  → StubProvider (deterministic canned response)
```

### Runtime Fallback

`stream_with_fallback()` returns `(iterator, provider_name, model_name)`.

On `LocalModelUnavailable` → tries fallback provider → falls back to stub. Never raises; always returns a stream.

### Supported Local Endpoints

- **Ollama**: `http://localhost:11434/v1`
- **LM Studio**: `http://localhost:1234/v1`
- **vLLM**: `http://localhost:8000/v1`
- Any OpenAI-compatible `/chat/completions` endpoint

---

## Run Lifecycle & Events

### Status Transitions

```
queued → running → completed
                 → failed
                 → cancelled
```

### Persisted Events (audit trail)

All events below are written to `run_events` AND emitted to the Redis stream:

| Event | Data |
|-------|------|
| `run.created` | `run_id`, `thread_id`, `user_id`, `trigger_message_id` |
| `run.started` | `run_id` |
| `llm.request` | `provider`, `model`, `message_count`, `prompt_hash` |
| `llm.cache_hit` | `prompt_hash`, `provider` |
| `message.created` | `role`, `provider`, `model` |
| `assistant.completed` | `message_id`, `content_length`, `provider`, `model` |
| `run.completed` | `message_id`, `provider`, `model`, `duration_ms`, `input_message_count`, `output_word_count` |
| `run.failed` | `error`, `error_type` |
| `run.cancelled` | `reason`, `partial_message_id`, `partial_content_length` |

SSE-only (not persisted — high volume):
- `assistant.token` — individual token

### Stale Run Cleanup

On startup: `cleanup_stale_runs()` marks any `queued`/`running` runs as failed (server restart recovery).

Periodic (every 60s): marks runs stuck in `queued` >120s or `running` >900s as timed-out.

### Retention Policy (Celery Beat, daily 03:00 UTC)

1. Soft-delete runs older than `event_retention_days` (365)
2. Hard-delete runs soft-deleted more than `run_soft_delete_grace_days` (30) ago → cascades to `run_events`

---

## API Endpoints

### Health

```http
GET /health
```
Returns status of database, Redis, and active LLM provider (with fallback chain info).

### Onboarding

```http
POST /v1/users/onboarding/setup
{"email": "admin@example.com", "display_name": "Admin"}
→ {"user": {...}, "api_key": "napi_..."}
```

Only works when no admin user exists yet.

### Messages (Simple API)

```http
POST /v1/messages
X-API-Key: napi_...
{"content": "Hello!"}
→ {"message": {...}, "run": {"id": "...", "status": "queued"}}
```

Optionally: `Idempotency-Key: <uuid>` header to prevent duplicates.

### Runs SSE Stream

```http
GET /v1/runs/{id}/events
Accept: text/event-stream
```

Or via query param for browsers (EventSource API):
```http
GET /v1/runs/{id}/events?api_key=napi_...
```

Sample SSE output:
```
id: 1772580254025-0
event: run.created
data: {"run_id": "...", "thread_id": "...", "user_id": "..."}

id: 1772580254795-0
event: llm.request
data: {"provider": "openai", "model": "gpt-4o-mini", "message_count": 3}

id: 1772580254798-0
event: assistant.token
data: {"token": "Hello"}

id: 1772580254803-0
event: run.completed
data: {"message_id": "...", "duration_ms": 885, "provider": "openai"}
```

---

## SSE Streaming

### Server Implementation

```python
@router.get("/{run_id}/events")
async def stream_run_events(run_id: str, ...):
    async def event_generator() -> AsyncIterator[str]:
        if not await stream_exists(run_id):
            # DB fallback: replay persisted events
            for event in await get_events_from_db(db, run_id):
                yield f"id: {event['id']}\n"
                yield f"event: {event['type']}\n"
                yield f"data: {json_dumps(event['data'])}\n\n"
        else:
            # Redis stream: real-time
            async for entry_id, event in stream_events(run_id, last_id):
                yield f"id: {entry_id}\n"
                yield f"event: {event['type']}\n"
                yield f"data: {json_dumps(event['data'])}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")
```

### Reconnection

Clients send `Last-Event-ID` header (or `last_id` query param) to resume from a specific event. Both Redis and DB replay paths support this.

---

## Authentication & Security

### API Key Types

| Type | Format | Auth method |
|------|--------|-------------|
| Admin | Set via `API_KEY` env var | Direct comparison |
| User | `napi_<64 hex chars>` | SHA-256 hash lookup in `users.api_key_hash` |

**Note:** `users.api_key_hash` has a unique partial index — O(1) lookup at any user scale.

### API Key in Query Parameters

SSE endpoints accept `?api_key=...` because browsers' `EventSource` cannot set custom headers. **Production deployments must:**
1. Configure proxy log redaction for `api_key=`
2. Use HTTPS

### Rate Limiting

Sliding window counter via Redis pipeline (atomic INCR + EXPIRE):
- Default: 60 requests / 60 seconds
- Admin keys bypass rate limiting entirely
- **Fail-open**: if Redis is unavailable, requests are allowed through with a warning log

---

## Celery Workers

### Architecture

```
API (thin)                     Workers (heavy)
────────────────────────────   ────────────────────────────
POST /v1/messages              Queue: generation
  → create run (queued)   →    → generate_run(run_id)
  → enqueue task               → emit events to Redis
  → return immediately         → persist to Postgres

Celery Beat (scheduler)
────────────────────────────
Daily 03:00 UTC:
  → prune_old_runs()
    → soft-delete runs > 365 days
    → hard-delete runs > 30 days past soft-delete (cascades events)
```

### Dead-Letter Handling

When `generate_run` exhausts all retries, `GenerationTask.on_failure`:
1. Pushes `{run_id, task_id, error, retries, ts}` to Redis `dead_letter:runs` list (max 1000 entries)
2. Run is already marked `failed` in Postgres

Admin endpoints to inspect and clear:
```
GET    /v1/admin/dead-letters
DELETE /v1/admin/dead-letters/{run_id}
DELETE /v1/admin/dead-letters
```

---

## Configuration Reference

### API Server

| Variable | Default | Description |
|----------|---------|-------------|
| `ENV` | `development` | development / staging / production |
| `LOG_LEVEL` | `INFO` | DEBUG / INFO / WARNING / ERROR |
| `API_KEY` | `dev-api-key-change-me` | Admin API key |
| `DATABASE_URL` | `postgresql+asyncpg://postgres:postgres@localhost:5432/nicks_api` | |
| `REDIS_URL` | `redis://localhost:6379/0` | |
| `CORS_ORIGINS` | `["http://localhost:3000"]` | JSON array of allowed origins |
| `LOCAL_LLM_BASE_URL` | — | Local LLM endpoint |
| `LOCAL_LLM_MODEL` | `llama3.2` | |
| `LOCAL_LLM_TIMEOUT` | `60` | seconds |
| `OPENAI_API_KEY` | — | |
| `OPENAI_MODEL` | `gpt-4o-mini` | |
| `RATE_LIMIT_REQUESTS` | `60` | requests per window |
| `RATE_LIMIT_WINDOW_SECONDS` | `60` | |
| `LLM_CACHE_TTL` | `600` | seconds |
| `SHORT_TERM_MEMORY_SIZE` | `15` | recent messages per thread |
| `REDIS_STREAM_MAXLEN` | `5000` | approximate stream cap |
| `REDIS_STREAM_TTL_SECONDS` | `3600` | TTL after run completes |
| `REDIS_STREAM_SAFETY_TTL_SECONDS` | `86400` | TTL for abandoned streams |
| `EVENT_RETENTION_DAYS` | `365` | Postgres run_events retention |
| `RUN_SOFT_DELETE_GRACE_DAYS` | `30` | Days before hard delete |
| `USE_CELERY` | `false` | Use Celery workers |
| `CELERY_TASK_TIME_LIMIT` | `600` | hard kill seconds |
| `CELERY_TASK_SOFT_TIME_LIMIT` | `540` | soft timeout seconds |
| `STALE_QUEUED_TIMEOUT_SECONDS` | `120` | mark queued run as stale |
| `STALE_RUNNING_TIMEOUT_SECONDS` | `900` | mark running run as stale |

### Admin Dashboard

| Variable | Description |
|----------|-------------|
| `VITE_API_URL` | API base URL (default: `/api` for Vite proxy) |
| `VITE_API_KEY` | Admin key — embedded at build time for auto-auth |

---

## Testing

### Running Tests

```bash
make test          # all tests
make test-v        # verbose
make test-cov      # with coverage report
make ci            # auto-fix + verify + test
```

### Test Structure

```
tests/
├── conftest.py              # mock_redis, mock_db fixtures
├── api/
│   ├── test_messages.py     # message creation, simple API, idempotency
│   ├── test_runs.py         # run stats, filtering
│   ├── test_sse.py          # event emission and streaming
│   └── test_threads.py      # thread CRUD
└── services/
    ├── test_llm_providers.py  # provider selection, fallback chain
    └── test_rate_limiting.py  # sliding window logic
```

### Current Results

```
tests/api/test_messages.py         5 passed
tests/api/test_runs.py             4 passed
tests/api/test_sse.py              6 passed
tests/api/test_threads.py          4 passed
tests/services/test_llm_providers.py  6 passed
tests/services/test_rate_limiting.py  4 passed
══════════════════════════════════════════════
29 passed
```

---

*Documentation current as of v0.6.0*
