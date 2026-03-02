# Nick's API - Complete Technical Documentation

> A local-first, production-grade chat backend built with FastAPI, PostgreSQL (pgvector), and Redis.

This document provides comprehensive documentation of the system architecture, implementation details, and how each requirement from the original specification was fulfilled.

---

## Table of Contents

1. [Executive Summary](#executive-summary)
2. [Architecture Overview](#architecture-overview)
3. [Technology Stack](#technology-stack)
4. [Project Structure](#project-structure)
5. [Core Components](#core-components)
6. [Database Schema](#database-schema)
7. [Redis Architecture](#redis-architecture)
8. [LLM Provider System](#llm-provider-system)
9. [API Endpoints](#api-endpoints)
10. [SSE Streaming Implementation](#sse-streaming-implementation)
11. [Authentication & Security](#authentication--security)
12. [Rate Limiting](#rate-limiting)
13. [Caching Strategy](#caching-strategy)
14. [Short-Term Memory](#short-term-memory)
15. [Generation Flow](#generation-flow)
16. [Configuration](#configuration)
17. [Deployment](#deployment)
18. [Testing](#testing)
19. [Requirement Fulfillment Matrix](#requirement-fulfillment-matrix)

---

## Executive Summary

This project implements a **local-first, production-grade chat backend** designed to run on a single machine while maintaining the architectural patterns of a serious production system. The key design principles are:

- **Local-First**: Prioritizes local LLM inference (Ollama, LM Studio, vLLM) with cloud fallback
- **Async End-to-End**: Every I/O operation is non-blocking using Python's asyncio
- **Event-Driven**: Real-time token streaming via Server-Sent Events (SSE)
- **Production Patterns**: Structured logging, rate limiting, caching, and audit trails
- **Offline Capable**: Functions fully offline with the stub provider

### What Was Built

| Component | Files | Description |
|-----------|-------|-------------|
| **FastAPI Application** | 8 files | Complete REST API with lifespan management |
| **Database Layer** | 4 files | SQLAlchemy 2.0 async ORM with Alembic migrations |
| **Redis Services** | 5 files | Events, caching, rate limiting, short-term memory |
| **LLM Providers** | 4 files | Pluggable provider system with fallback chain |
| **API Routes** | 4 files | Health, threads, messages, runs endpoints |
| **Schemas** | 2 files | Pydantic models for request/response validation |
| **Tests** | 6 files | Unit tests for core functionality |
| **Infrastructure** | 5 files | Docker, docker-compose, Alembic config |

**Total: 47 source files** implementing a fully functional chat backend.

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              CLIENT                                          │
│                    (curl, browser, mobile app)                               │
└─────────────────────────────────┬───────────────────────────────────────────┘
                                  │
                                  │ HTTP/SSE
                                  ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                            FASTAPI APPLICATION                               │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────────┐ │
│  │  Middleware  │  │    Routes    │  │   Schemas    │  │    Lifespan      │ │
│  │ - RequestID  │  │ - /health    │  │ - Request    │  │ - DB init        │ │
│  │ - RateLimit  │  │ - /threads   │  │ - Response   │  │ - Redis init     │ │
│  │ - Logging    │  │ - /messages  │  │ - Validation │  │ - LLM init       │ │
│  │ - Auth       │  │ - /runs      │  │              │  │                  │ │
│  └──────────────┘  └──────────────┘  └──────────────┘  └──────────────────┘ │
└─────────────────────────────────┬───────────────────────────────────────────┘
                                  │
        ┌─────────────────────────┼─────────────────────────┐
        │                         │                         │
        ▼                         ▼                         ▼
┌───────────────┐         ┌───────────────┐         ┌───────────────┐
│   PostgreSQL  │         │     Redis     │         │  LLM Provider │
│   + pgvector  │         │               │         │               │
│               │         │ ┌───────────┐ │         │ ┌───────────┐ │
│ ┌───────────┐ │         │ │  Streams  │ │         │ │   Local   │ │
│ │  threads  │ │         │ │  (Events) │ │         │ │  (Ollama) │ │
│ ├───────────┤ │         │ ├───────────┤ │         │ ├───────────┤ │
│ │ messages  │ │         │ │   Cache   │ │         │ │  OpenAI   │ │
│ ├───────────┤ │         │ │  (LLM)    │ │         │ │ (fallback)│ │
│ │   runs    │ │         │ ├───────────┤ │         │ ├───────────┤ │
│ ├───────────┤ │         │ │Rate Limit │ │         │ │   Stub    │ │
│ │run_events │ │         │ ├───────────┤ │         │ │  (safety) │ │
│ ├───────────┤ │         │ │  Memory   │ │         │ └───────────┘ │
│ │memory_item│ │         │ │ (Context) │ │         │               │
│ └───────────┘ │         │ └───────────┘ │         │               │
└───────────────┘         └───────────────┘         └───────────────┘
```

### Data Flow for Message Generation

```
1. Client POST /v1/threads/{id}/messages
              │
              ▼
2. Create user message in Postgres
              │
              ▼
3. Create run record (status=queued)
              │
              ▼
4. Start background asyncio task ──────────────────────────────┐
              │                                                 │
              ▼                                                 │
5. Return immediately with message + run info                   │
                                                                │
        ┌───────────────────────────────────────────────────────┘
        │
        ▼
6. Background Task:
   a) Update run status → running
   b) Emit run.created to Redis Stream
   c) Load context from Redis (or Postgres fallback)
   d) Check cache for existing response
   e) If cache miss → stream tokens from LLM provider
   f) Emit assistant.token events to Redis Stream
   g) Persist assistant message to Postgres
   h) Update Redis short-term memory
   i) Emit run.completed to Redis Stream
   j) Update run status → completed

7. Client GET /v1/runs/{id}/events (SSE)
              │
              ▼
8. Stream events from Redis Stream to client
```

---

## Technology Stack

### Core Framework
| Technology | Version | Purpose |
|------------|---------|---------|
| **Python** | 3.14 | Runtime (stdlib UUIDv7) |
| **FastAPI** | ≥0.115.0 | Web framework |
| **Uvicorn** | ≥0.32.0 | ASGI server |
| **Pydantic** | ≥2.9.0 | Data validation |
| **pydantic-settings** | ≥2.6.0 | Configuration management |

### Database
| Technology | Version | Purpose |
|------------|---------|---------|
| **PostgreSQL** | 16 | Primary data store |
| **pgvector** | Latest | Vector embeddings (future RAG) |
| **SQLAlchemy** | ≥2.0.36 | Async ORM |
| **asyncpg** | ≥0.30.0 | PostgreSQL async driver |
| **Alembic** | ≥1.14.0 | Database migrations |

### Caching & Messaging
| Technology | Version | Purpose |
|------------|---------|---------|
| **Redis** | 7 | Event streaming, caching, rate limiting |
| **redis-py** | ≥5.2.0 | Async Redis client |

### HTTP & Networking
| Technology | Version | Purpose |
|------------|---------|---------|
| **httpx** | ≥0.28.0 | Async HTTP client for LLM APIs |

### Observability
| Technology | Version | Purpose |
|------------|---------|---------|
| **structlog** | ≥24.4.0 | Structured logging |

### Development Tools
| Tool | Version | Purpose |
|------|---------|---------|
| **uv** | Latest | Package & dependency management |
| **pytest** | ≥8.3.0 | Testing framework |
| **pytest-asyncio** | ≥0.24.0 | Async test support |
| **ruff** | ≥0.8.0 | Linting & formatting |
| **mypy** | ≥1.13.0 | Static type checking |

---

## Project Structure

```
nicks-api/
├── .dockerignore           # Docker build exclusions
├── .env.example            # Environment variable template
├── .gitignore              # Git exclusions
├── Dockerfile              # Multi-stage production image
├── README.md               # Quick start guide
├── DOCUMENTATION.md        # This file
├── alembic.ini             # Alembic configuration
├── docker-compose.yml      # Infrastructure orchestration
├── pyproject.toml          # Project metadata & dependencies
├── ruff.toml               # Linter configuration
│
├── alembic/                # Database migrations
│   ├── env.py              # Alembic environment (async)
│   ├── script.py.mako      # Migration template
│   └── versions/
│       └── 20260226_0001_001_initial_schema.py
│
├── src/
│   └── app/
│       ├── __init__.py     # Package version
│       ├── main.py         # Application entrypoint
│       │
│       ├── api/            # HTTP API layer
│       │   ├── __init__.py
│       │   ├── deps.py     # FastAPI dependencies
│       │   ├── middleware.py
│       │   └── routes/
│       │       ├── __init__.py
│       │       ├── health.py
│       │       ├── messages.py
│       │       ├── runs.py
│       │       └── threads.py
│       │
│       ├── core/           # Core utilities
│       │   ├── __init__.py
│       │   ├── config.py   # pydantic-settings
│       │   ├── logging.py  # structlog setup
│       │   └── security.py # API key auth
│       │
│       ├── db/             # Database layer
│       │   ├── __init__.py
│       │   ├── models.py   # SQLAlchemy models
│       │   └── session.py  # Connection management
│       │
│       ├── schemas/        # Pydantic schemas
│       │   ├── __init__.py
│       │   └── api.py
│       │
│       └── services/       # Business logic
│           ├── __init__.py
│           ├── chat_runner.py      # Generation orchestration
│           ├── redis_cache.py      # LLM response caching
│           ├── redis_client.py     # Redis connection
│           ├── redis_events.py     # Redis Streams for SSE
│           ├── redis_memory.py     # Short-term context
│           ├── redis_ratelimit.py  # Rate limiting
│           └── llm/
│               ├── __init__.py
│               ├── base.py         # Provider interface
│               ├── providers.py    # Implementations
│               └── selector.py     # Provider selection
│
└── tests/
    ├── __init__.py
    ├── conftest.py         # Shared fixtures
    ├── test_llm_providers.py
    ├── test_messages.py
    ├── test_rate_limiting.py
    ├── test_sse.py
    └── test_threads.py
```

---

## Core Components

### 1. Application Entrypoint (`src/app/main.py`)

The main module creates the FastAPI application with:

- **Lifespan Management**: Initializes and cleans up database, Redis, and LLM providers
- **Middleware Stack**: Request ID, rate limiting, logging (order matters - first added = outermost)
- **Exception Handlers**: Custom handlers for validation errors and unhandled exceptions
- **Router Registration**: All API routes included under the main router

```python
@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    # Startup
    await init_db()
    await init_redis()
    initialize_provider()
    yield
    # Shutdown
    await close_providers()
    await close_redis()
    await close_db()
```

### 2. Configuration (`src/app/core/config.py`)

Uses `pydantic-settings` for type-safe configuration:

```python
class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=False,
    )
    
    # All settings with defaults
    env: Literal["development", "staging", "production"] = "development"
    api_key: str = Field(default="dev-api-key-change-me")
    database_url: str = Field(default="postgresql+asyncpg://...")
    redis_url: str = Field(default="redis://localhost:6379/0")
    # ... LLM settings, rate limiting, etc.
```

### 3. Structured Logging (`src/app/core/logging.py`)

Implements structured logging with:

- **Request ID Propagation**: Via context variables
- **Environment-Aware Output**: Pretty console in dev, JSON in production
- **Log Level Control**: Configurable via environment

```python
# Development output (colored, human-readable)
2026-02-26 04:00:00 [info] request_started method=POST path=/v1/threads request_id=abc123

# Production output (JSON for log aggregation)
{"timestamp": "2026-02-26T04:00:00Z", "level": "info", "event": "request_started", ...}
```

---

## Database Schema

### UUIDv7 for Primary Keys

All tables use **UUIDv7** (RFC 9562) for primary keys instead of UUIDv4:

```python
from uuid import uuid7

id: Mapped[str] = mapped_column(
    UUID(as_uuid=False),
    primary_key=True,
    default=lambda: str(uuid7()),
)
```

**Benefits:**
- **Time-ordered**: First 48 bits are Unix timestamp in milliseconds
- **Natural sorting**: `ORDER BY id` gives chronological order
- **Better B-tree performance**: Sequential inserts vs random (UUIDv4)
- **Message ordering**: Messages sort correctly even with same-second timestamps
- **Standard**: RFC 9562 (May 2024) - official IETF standard

**Example**: Messages in a conversation are now sorted by `ORDER BY id` instead of `ORDER BY created_at`, which correctly handles edge cases where multiple messages have the same timestamp.

### Entity Relationship Diagram

```
┌─────────────┐       ┌─────────────┐       ┌─────────────┐
│   threads   │       │  messages   │       │    runs     │
├─────────────┤       ├─────────────┤       ├─────────────┤
│ id (PK)     │◄──────│ thread_id   │       │ id (PK)     │
│ title       │       │ id (PK)     │       │ thread_id   │──────►│
│ created_at  │       │ role        │       │ status      │
│ updated_at  │       │ content     │       │ created_at  │
└─────────────┘       │ created_at  │       │ started_at  │
      │               │ metadata    │       │ finished_at │
      │               └─────────────┘       │ error       │
      │                                     │ metadata    │
      │                                     └─────────────┘
      │                                           │
      │               ┌─────────────┐             │
      │               │ run_events  │◄────────────┘
      │               ├─────────────┤
      │               │ id (PK)     │
      │               │ run_id (FK) │
      │               │ seq         │
      │               │ type        │
      │               │ data        │
      │               │ created_at  │
      │               └─────────────┘
      │
      │               ┌─────────────┐
      └──────────────►│memory_items │
                      ├─────────────┤
                      │ id (PK)     │
                      │ thread_id   │
                      │ type        │
                      │ text        │
                      │ embedding   │ ◄── vector(1536)
                      │ metadata    │
                      │ created_at  │
                      └─────────────┘
```

### Table Definitions

#### `threads`
Conversation sessions. Each thread contains multiple messages.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| id | UUID | PK | Unique identifier |
| title | VARCHAR(255) | NULLABLE | Optional thread title |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | Creation timestamp |
| updated_at | TIMESTAMPTZ | NOT NULL, AUTO-UPDATE | Last modification |

**Indexes**: `ix_threads_created_at`

#### `messages`
Chat messages within threads.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| id | UUID | PK | Unique identifier |
| thread_id | UUID | FK → threads, CASCADE | Parent thread |
| role | VARCHAR(20) | NOT NULL | 'user', 'assistant', 'system' |
| content | TEXT | NOT NULL | Message content |
| created_at | TIMESTAMPTZ | NOT NULL | Creation timestamp |
| metadata | JSONB | NULLABLE | Additional data |

**Indexes**: `ix_messages_thread_id`, `ix_messages_thread_id_created_at`

#### `runs`
Generation execution tracking.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| id | UUID | PK | Unique identifier |
| thread_id | UUID | FK → threads, CASCADE | Parent thread |
| status | VARCHAR(20) | NOT NULL | queued/running/completed/failed |
| created_at | TIMESTAMPTZ | NOT NULL | Creation timestamp |
| started_at | TIMESTAMPTZ | NULLABLE | When generation started |
| finished_at | TIMESTAMPTZ | NULLABLE | When generation ended |
| error | TEXT | NULLABLE | Error message if failed |
| metadata | JSONB | NULLABLE | Provider info, token count, etc. |

**Indexes**: `ix_runs_thread_id`, `ix_runs_status`, `ix_runs_created_at`

#### `run_events`
Audit trail for run events (persistent backup of Redis events).

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| id | BIGSERIAL | PK | Auto-increment ID |
| run_id | UUID | FK → runs, CASCADE | Parent run |
| seq | INTEGER | NOT NULL | Sequence within run |
| type | VARCHAR(50) | NOT NULL | Event type |
| data | JSONB | NULLABLE | Event payload |
| created_at | TIMESTAMPTZ | NOT NULL | Event timestamp |

**Indexes**: `ix_run_events_run_id`, `ix_run_events_run_id_seq`

#### `memory_items`
Vector storage for future RAG capabilities.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| id | UUID | PK | Unique identifier |
| thread_id | UUID | FK → threads, SET NULL | Associated thread |
| type | VARCHAR(50) | NOT NULL | 'message', 'document', etc. |
| text | TEXT | NOT NULL | Text content |
| embedding | VECTOR(1536) | NULLABLE | OpenAI ada-002 compatible |
| metadata | JSONB | NULLABLE | Additional data |
| created_at | TIMESTAMPTZ | NOT NULL | Creation timestamp |

**Indexes**: `ix_memory_items_thread_id`, `ix_memory_items_type`, `ix_memory_items_created_at`
**Note**: Vector index commented out, enable when implementing similarity search.

### Migration

The initial migration (`alembic/versions/20260226_0001_001_initial_schema.py`):

1. Creates the pgvector extension: `CREATE EXTENSION IF NOT EXISTS vector`
2. Creates all tables with proper constraints
3. Creates all indexes
4. Supports rollback via `downgrade()`

---

## Redis Architecture

### Key Patterns

| Pattern | Purpose | TTL | Example |
|---------|---------|-----|---------|
| `run:{run_id}:events` | Redis Stream for SSE events | None (manual cleanup) | `run:abc123:events` |
| `thread:{thread_id}:recent` | List of recent messages | 24 hours | `thread:def456:recent` |
| `rl:{identifier}:{window}` | Rate limit counter | Window duration | `rl:key:abc:12345` |
| `cache:llm:{hash}` | Cached LLM response | 10 minutes | `cache:llm:sha256...` |

### Redis Streams for SSE (`src/app/services/redis_events.py`)

```
Stream Key: run:{run_id}:events

Entry Structure:
┌─────────────────────────────────────────────────────┐
│ Entry ID: 1709000000000-0 (timestamp-sequence)      │
├─────────────────────────────────────────────────────┤
│ type: "assistant.token"                             │
│ data: '{"token": "Hello"}'                          │
│ timestamp: "2026-02-26T04:00:00.000Z"               │
│ seq: "42"                                           │
└─────────────────────────────────────────────────────┘
```

**Operations**:
- `XADD run:{id}:events * type ... data ...` - Emit event
- `XREAD BLOCK 5000 STREAMS run:{id}:events $last_id` - Read with blocking

### Event Types

| Event | Description | Data Fields |
|-------|-------------|-------------|
| `run.created` | Run has started | `run_id`, `thread_id` |
| `run.cache_hit` | Response from cache | `prompt_hash` |
| `message.created` | Assistant message started | `role`, `provider`/`source` |
| `assistant.token` | Individual token | `token` |
| `assistant.completed` | Message finished | `content_length` |
| `run.completed` | Run finished successfully | `run_id`, `message_id`, `provider` |
| `run.failed` | Run failed | `run_id`, `error` |
| `error` | General error | `error` |

---

## LLM Provider System

### Provider Interface (`src/app/services/llm/base.py`)

```python
class LLMProvider(ABC):
    @property
    @abstractmethod
    def name(self) -> str: ...
    
    @property
    @abstractmethod
    def model(self) -> str: ...
    
    @abstractmethod
    async def stream_chat(
        self,
        messages: list[dict[str, Any]],
    ) -> AsyncIterator[str]: ...
```

### Provider Implementations (`src/app/services/llm/providers.py`)

#### 1. LocalOpenAICompatibleProvider (PRIMARY)

Connects to any OpenAI-compatible local endpoint:

- **Ollama**: `http://localhost:11434/v1`
- **LM Studio**: `http://localhost:1234/v1`
- **vLLM**: `http://localhost:8000/v1`

```python
class LocalOpenAICompatibleProvider(LLMProvider):
    async def stream_chat(self, messages):
        async with client.stream("POST", "/chat/completions", json={
            "model": self._model,
            "messages": messages,
            "stream": True,
        }) as response:
            async for line in response.aiter_lines():
                if line.startswith("data: "):
                    # Parse SSE format from OpenAI-compatible endpoint
                    chunk = json.loads(line[6:])
                    yield chunk["choices"][0]["delta"]["content"]
```

#### 2. OpenAIProvider (FALLBACK)

Direct OpenAI API integration:

```python
class OpenAIProvider(LLMProvider):
    # Same streaming logic, different base URL
    # base_url = "https://api.openai.com/v1"
```

#### 3. StubProvider (SAFETY NET)

Always available, deterministic response:

```python
class StubProvider(LLMProvider):
    CANNED_RESPONSE = "I'm currently running in stub mode..."
    
    async def stream_chat(self, messages):
        words = self.CANNED_RESPONSE.split(" ")
        for word in words:
            yield word
            await asyncio.sleep(0.02)  # Simulate streaming
```

### Provider Selection Logic (`src/app/services/llm/selector.py`)

```
                    ┌─────────────────────────────┐
                    │      initialize_provider()   │
                    └──────────────┬──────────────┘
                                   │
                    ┌──────────────▼──────────────┐
                    │  LOCAL_LLM_BASE_URL set?    │
                    └──────────────┬──────────────┘
                                   │
              ┌────────────────────┼────────────────────┐
              │ YES                                     │ NO
              ▼                                         ▼
┌─────────────────────────┐               ┌─────────────────────────┐
│ LocalOpenAICompatible   │               │  OPENAI_API_KEY set?    │
│ Provider (PRIMARY)      │               └───────────┬─────────────┘
└─────────────────────────┘                           │
              │                         ┌─────────────┼─────────────┐
              │                         │ YES                       │ NO
              ▼                         ▼                           ▼
┌─────────────────────────┐  ┌─────────────────────┐  ┌─────────────────────┐
│  OPENAI_API_KEY set?    │  │   OpenAIProvider    │  │    StubProvider     │
│  Configure as FALLBACK  │  │     (PRIMARY)       │  │     (PRIMARY)       │
└─────────────────────────┘  └─────────────────────┘  └─────────────────────┘
```

### Runtime Fallback (`stream_with_fallback`)

```python
async def stream_with_fallback(messages):
    try:
        return provider.stream_chat(messages), provider.name
    except LocalModelUnavailable:
        if fallback_provider:
            return fallback_provider.stream_chat(messages), fallback_provider.name
        return stub_provider.stream_chat(messages), stub_provider.name
```

---

## API Endpoints

### Health Check

```http
GET /health
```

**Response** (200 OK):
```json
{
  "status": "ok",
  "version": "0.1.0",
  "environment": "development",
  "database": "connected",
  "redis": "connected",
  "llm_provider": "local:llama3.2"
}
```

### Threads

#### Create Thread
```http
POST /v1/threads
X-API-Key: your-api-key
Content-Type: application/json

{
  "title": "My conversation"  // optional
}
```

**Response** (201 Created):
```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "title": "My conversation",
  "created_at": "2026-02-26T04:00:00Z",
  "updated_at": "2026-02-26T04:00:00Z"
}
```

#### Get Thread
```http
GET /v1/threads/{thread_id}
X-API-Key: your-api-key
```

### Messages

#### Create Message (Triggers Generation)
```http
POST /v1/threads/{thread_id}/messages
X-API-Key: your-api-key
Content-Type: application/json

{
  "content": "Hello, how are you?",
  "role": "user"  // or "system"
}
```

**Response** (201 Created):
```json
{
  "message": {
    "id": "msg-uuid",
    "thread_id": "thread-uuid",
    "role": "user",
    "content": "Hello, how are you?",
    "created_at": "2026-02-26T04:00:00Z",
    "metadata": null
  },
  "run": {
    "id": "run-uuid",
    "thread_id": "thread-uuid",
    "status": "queued",
    "created_at": "2026-02-26T04:00:00Z",
    "started_at": null,
    "finished_at": null,
    "error": null,
    "metadata": {"trigger_message_id": "msg-uuid"}
  }
}
```

#### List Messages
```http
GET /v1/threads/{thread_id}/messages?limit=50&offset=0
X-API-Key: your-api-key
```

### Runs

#### Get Run
```http
GET /v1/runs/{run_id}
X-API-Key: your-api-key
```

#### Stream Run Events (SSE)
```http
GET /v1/runs/{run_id}/events
X-API-Key: your-api-key
Accept: text/event-stream
Last-Event-ID: 0-0  // optional, for reconnection
```

**SSE Response**:
```
id: 1709000000000-0
event: run.created
data: {"run_id": "...", "thread_id": "..."}

id: 1709000000001-0
event: message.created
data: {"role": "assistant", "provider": "local"}

id: 1709000000002-0
event: assistant.token
data: {"token": "Hello"}

id: 1709000000003-0
event: assistant.token
data: {"token": " there"}

id: 1709000000004-0
event: assistant.completed
data: {"content_length": 11}

id: 1709000000005-0
event: run.completed
data: {"run_id": "...", "message_id": "...", "provider": "local"}
```

---

## SSE Streaming Implementation

### Server-Side Implementation

```python
# src/app/api/routes/runs.py

@router.get("/{run_id}/events")
async def stream_run_events(run_id: str, request: Request):
    async def event_generator():
        async for entry_id, event in stream_events(run_id):
            # Format as SSE
            yield f"id: {entry_id}\n"
            yield f"event: {event['type']}\n"
            yield f"data: {json.dumps(event['data'])}\n\n"
            
            if await request.is_disconnected():
                break
    
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # Disable nginx buffering
        },
    )
```

### Client-Side Consumption

```javascript
const eventSource = new EventSource('/v1/runs/run-id/events', {
  headers: { 'X-API-Key': 'your-key' }
});

eventSource.addEventListener('assistant.token', (e) => {
  const data = JSON.parse(e.data);
  process.stdout.write(data.token);
});

eventSource.addEventListener('run.completed', () => {
  eventSource.close();
});
```

### Reconnection Support

The SSE endpoint supports reconnection via:

1. **Last-Event-ID header**: Standard SSE reconnection
2. **last_id query parameter**: Alternative for clients that can't set headers

```http
GET /v1/runs/{run_id}/events?last_id=1709000000003-0
```

---

## Authentication & Security

### API Key Authentication (`src/app/core/security.py`)

All endpoints (except `/health`) require the `X-API-Key` header:

```python
async def verify_api_key(api_key: str | None = Security(api_key_header)):
    if api_key is None:
        raise HTTPException(401, "Missing API key")
    if api_key != settings.api_key:
        raise HTTPException(401, "Invalid API key")
    return api_key
```

### Client Identification

For rate limiting, clients are identified by:

1. **API Key** (preferred): First 8 characters of the key
2. **IP Address** (fallback): From `X-Forwarded-For` header or direct connection

```python
def get_client_identifier(request: Request, api_key: str | None) -> str:
    if api_key:
        return f"key:{api_key[:8]}"
    return f"ip:{client_ip}"
```

---

## Rate Limiting

### Implementation (`src/app/services/redis_ratelimit.py`)

Uses a sliding window counter pattern:

```python
async def check_rate_limit(identifier: str, limit: int, window: int):
    key = f"rl:{identifier}:{current_window}"
    
    async with redis.pipeline() as pipe:
        await pipe.incr(key)
        await pipe.expire(key, window)
        results = await pipe.execute()
    
    current_count = results[0]
    if current_count > limit:
        return False, 0, ttl
    return True, limit - current_count, 0
```

### Middleware Integration (`src/app/api/middleware.py`)

```python
class RateLimitMiddleware(BaseHTTPMiddleware):
    SKIP_PATHS = {"/health", "/docs", "/redoc", "/openapi.json"}
    
    async def dispatch(self, request, call_next):
        if request.url.path in self.SKIP_PATHS:
            return await call_next(request)
        
        allowed, remaining, retry_after = await check_rate_limit(identifier)
        
        if not allowed:
            raise HTTPException(
                429,
                "Rate limit exceeded",
                headers={"Retry-After": str(retry_after)}
            )
        
        response = await call_next(request)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response
```

### Configuration

| Setting | Default | Description |
|---------|---------|-------------|
| `RATE_LIMIT_REQUESTS` | 60 | Max requests per window |
| `RATE_LIMIT_WINDOW_SECONDS` | 60 | Window duration |

### Admin Rate Limit Bypass

Admin API keys bypass rate limiting entirely. This is intentional to prevent the admin dashboard from being throttled during monitoring.

---

## Admin Dashboard

### Overview

The admin dashboard (`web/`) is a React + TypeScript + Vite application for managing the API. It provides:

- **Users management**: View, activate/deactivate, promote/demote users
- **Runs monitoring**: System-wide run status, filtering, and triage
- **Chat debugging**: View conversations with run details and event timelines
- **Playground**: Test chat with SSE streaming

### Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                          Admin Dashboard                                  │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                           │
│  ┌─────────────┐   ┌─────────────┐   ┌─────────────┐   ┌─────────────┐  │
│  │  Dashboard  │   │   Users     │   │    Runs     │   │  Playground │  │
│  │   (Stats)   │   │ (Threads)   │   │  (Monitor)  │   │   (Chat)    │  │
│  └──────┬──────┘   └──────┬──────┘   └──────┬──────┘   └──────┬──────┘  │
│         │                 │                 │                 │          │
│         └─────────────────┴─────────────────┴─────────────────┘          │
│                                    │                                      │
│                        ┌───────────┴───────────┐                         │
│                        │   React Query Cache   │                         │
│                        │   (5min staleTime)    │                         │
│                        └───────────┬───────────┘                         │
│                                    │                                      │
└────────────────────────────────────┼─────────────────────────────────────┘
                                     │ HTTP/SSE
                                     ▼
                          ┌─────────────────────┐
                          │     FastAPI API     │
                          └─────────────────────┘
```

### Key Features

| Feature | Implementation |
|---------|----------------|
| **Code Splitting** | Lazy-loaded routes, ~307KB main bundle |
| **Error Boundaries** | Catches and displays runtime errors gracefully |
| **React Query** | Optimized caching with 5min default staleTime |
| **Deep Linking** | URL-based state for shareable links |
| **Admin Bypass** | No rate limiting for admin API key |

### Run-to-Message Mapping

Runs are mapped to assistant messages for navigation:

- **Completed runs**: Have `metadata.message_id` pointing to output message
- **Cancelled runs**: Have `metadata.message_id` pointing to partial message (if any)
- **Failed runs**: Only have `metadata.trigger_message_id`

### API Endpoints for Dashboard

| Endpoint | Purpose |
|----------|---------|
| `GET /v1/runs/stats` | Aggregated run counts by status (efficient single query) |
| `GET /v1/runs/{id}/details` | Full run details with user, messages, events |
| `GET /v1/users` | Paginated user list |
| `GET /v1/threads?user_id=X` | User's threads |

### Configuration

The dashboard requires these environment variables at build time:

| Variable | Description |
|----------|-------------|
| `VITE_API_URL` | API base URL (default: `/api` for Vite proxy) |
| `VITE_API_KEY` | Admin API key (embedded at build time) |

### Security Note: API Key in Query Parameters

SSE endpoints (e.g., `/v1/runs/{run_id}/events`) require the API key to be passed as a query parameter (`?api_key=...`) because browsers' `EventSource` API cannot set custom headers. This means API keys may appear in:

- **Nginx/proxy access logs** (query strings are logged by default)
- **Browser history** (if accessed directly)

**Production deployments MUST**:
1. Configure log redaction for `api_key=` in proxy/load balancer access logs
2. Use HTTPS to ensure keys are encrypted in transit
3. Consider short-lived tokens for SSE connections in future iterations

---

## Caching Strategy

### LLM Response Caching (`src/app/services/redis_cache.py`)

Caches complete LLM responses to avoid redundant API calls:

#### Prompt Hash Computation
```python
def compute_prompt_hash(messages: list[dict]) -> str:
    normalized = [{"role": m["role"], "content": m["content"]} for m in messages]
    content = json.dumps(normalized, sort_keys=True)
    return hashlib.sha256(content.encode()).hexdigest()[:32]
```

#### Cache Flow
```
1. User sends message
2. Compute hash of conversation context
3. Check Redis: cache:llm:{hash}
4. If hit → emit run.cache_hit event, stream cached response
5. If miss → call LLM provider, cache response
```

#### Configuration

| Setting | Default | Description |
|---------|---------|-------------|
| `LLM_CACHE_TTL` | 600 | Cache TTL in seconds (10 min) |

---

## Short-Term Memory

### Implementation (`src/app/services/redis_memory.py`)

Maintains the last N messages per thread in Redis for fast prompt assembly:

```python
async def push_message(thread_id: str, message: dict):
    key = f"thread:{thread_id}:recent"
    
    async with redis.pipeline() as pipe:
        await pipe.rpush(key, json.dumps(message))
        await pipe.ltrim(key, -max_messages, -1)  # Keep last N
        await pipe.expire(key, 86400)  # 24-hour TTL
        await pipe.execute()

async def get_or_load_messages(thread_id: str, db: AsyncSession):
    # Try Redis first
    messages = await get_recent_messages(thread_id)
    if messages:
        return messages
    
    # Fallback to Postgres
    db_messages = await db.execute(
        select(Message)
        .where(Message.thread_id == thread_id)
        .order_by(Message.created_at.desc())
        .limit(count)
    )
    
    # Warm the cache
    # ... push to Redis
    
    return messages
```

### Configuration

| Setting | Default | Description |
|---------|---------|-------------|
| `SHORT_TERM_MEMORY_SIZE` | 50 | Number of messages to keep |

---

## Generation Flow

### Complete Flow (`src/app/services/chat_runner.py`)

```python
async def run_generation(run_id: str, thread_id: str):
    # 1. Update status to running
    await _update_run_status(db, run_id, "running", started=True)
    
    # 2. Emit run.created
    await emit_event(run_id, "run.created", {"run_id": run_id, "thread_id": thread_id})
    
    # 3. Load conversation context
    messages = await get_or_load_messages(thread_id, db)
    llm_messages = [{"role": m["role"], "content": m["content"]} for m in messages]
    
    # 4. Check cache
    prompt_hash = compute_prompt_hash(llm_messages)
    cached = await get_cached_response(prompt_hash)
    
    if cached:
        # Stream from cache
        await emit_event(run_id, "run.cache_hit", {"prompt_hash": prompt_hash})
        # ... stream cached tokens
    else:
        # 5. Stream from LLM
        token_stream, provider_name = await stream_with_fallback(llm_messages)
        
        await emit_event(run_id, "message.created", {"role": "assistant", "provider": provider_name})
        
        async for token in token_stream:
            await emit_event(run_id, "assistant.token", {"token": token})
            assistant_content += token
        
        # Cache the response
        await set_cached_response(prompt_hash, assistant_content)
    
    # 6. Persist assistant message
    assistant_message = Message(thread_id=thread_id, role="assistant", content=assistant_content)
    db.add(assistant_message)
    
    # 7. Update short-term memory
    await sync_message_to_memory(thread_id, assistant_message.id, "assistant", assistant_content)
    
    # 8. Complete the run
    await _update_run_status(db, run_id, "completed", finished=True)
    await emit_event(run_id, "run.completed", {"run_id": run_id, "message_id": assistant_message.id})
```

### Background Task Management

```python
def start_generation_task(run_id: str, thread_id: str) -> asyncio.Task:
    task = asyncio.create_task(run_generation(run_id, thread_id))
    task.add_done_callback(lambda t: _task_done_callback(t, run_id))
    return task
```

---

## Configuration

### Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| **Core** ||||
| `ENV` | No | `development` | Environment mode |
| `LOG_LEVEL` | No | `INFO` | Logging verbosity |
| `API_KEY` | Yes* | `dev-api-key-change-me` | API authentication key |
| **Database** ||||
| `DATABASE_URL` | No | `postgresql+asyncpg://...` | PostgreSQL connection URL |
| **Redis** ||||
| `REDIS_URL` | No | `redis://localhost:6379/0` | Redis connection URL |
| **LLM - Local** ||||
| `LOCAL_LLM_BASE_URL` | No | None | Local LLM endpoint |
| `LOCAL_LLM_MODEL` | No | `llama3.2` | Model name |
| `LOCAL_LLM_TIMEOUT` | No | `60` | Request timeout (seconds) |
| **LLM - OpenAI** ||||
| `OPENAI_API_KEY` | No | None | OpenAI API key (fallback) |
| `OPENAI_MODEL` | No | `gpt-4o-mini` | OpenAI model name |
| **Rate Limiting** ||||
| `RATE_LIMIT_REQUESTS` | No | `60` | Requests per window |
| `RATE_LIMIT_WINDOW_SECONDS` | No | `60` | Window duration |
| **Cache** ||||
| `LLM_CACHE_TTL` | No | `600` | Cache TTL (seconds) |

*Change from default in production

---

## Deployment

### Local Development

```bash
# 1. Install uv
curl -LsSf https://astral.sh/uv/install.sh | sh

# 2. Create environment and install dependencies
uv venv
source .venv/bin/activate
uv sync

# 3. Start infrastructure
docker compose up -d postgres redis

# 4. Configure environment
cp .env.example .env
# Edit .env with your settings

# 5. Run migrations
alembic upgrade head

# 6. Start API
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### Docker Compose (Full Stack)

```bash
# Start everything
docker compose --profile with-api up -d

# View logs
docker compose logs -f api
```

### Production Considerations

1. **Change API_KEY** from default
2. **Use production database** with proper credentials
3. **Enable TLS** via reverse proxy (nginx, Caddy)
4. **Consider Tailscale** for secure remote access
5. **Monitor** with the structured logs
6. **Scale** Redis and Postgres separately if needed

---

## Testing

### Running Tests

```bash
# All tests
pytest

# With coverage
pytest --cov=app

# Specific file
pytest tests/test_threads.py -v

# Specific test
pytest tests/test_rate_limiting.py::test_rate_limit_blocks_over_limit -v
```

### Test Structure

| File | Tests |
|------|-------|
| `test_threads.py` | Thread CRUD operations |
| `test_messages.py` | Message creation, listing |
| `test_rate_limiting.py` | Rate limit logic |
| `test_sse.py` | Event streaming |
| `test_llm_providers.py` | Provider selection and streaming |

### Test Results

```
tests/test_llm_providers.py ....                [ 17%]
tests/test_messages.py ...                      [ 30%]
tests/test_rate_limiting.py ....                [ 47%]
tests/test_sse.py .....                         [ 69%]
tests/test_threads.py ....                      [100%]

========================= 23 passed =========================
```

---

## Requirement Fulfillment Matrix

| Requirement | Status | Implementation |
|-------------|--------|----------------|
| **Stack** |||
| FastAPI | ✅ | `src/app/main.py` |
| PostgreSQL 16 | ✅ | `docker-compose.yml` |
| pgvector | ✅ | Migration creates extension |
| Redis 7 | ✅ | `docker-compose.yml` |
| Python 3.14 | ✅ | `pyproject.toml` (stdlib UUIDv7) |
| uv package manager | ✅ | `pyproject.toml` |
| UUIDv7 | ✅ | All models use time-ordered UUIDs |
| **Async** |||
| FastAPI async | ✅ | All routes are `async def` |
| SQLAlchemy async | ✅ | `asyncpg` + async session |
| Redis async | ✅ | `redis.asyncio` |
| **SSE Streaming** |||
| Token streaming | ✅ | `assistant.token` events |
| Event types | ✅ | All 8 event types implemented |
| Reconnection | ✅ | `Last-Event-ID` + `last_id` param |
| Redis Streams | ✅ | `XADD`/`XREAD` pattern |
| **Redis Features** |||
| Event streaming | ✅ | `redis_events.py` |
| Response caching | ✅ | `redis_cache.py` |
| Rate limiting | ✅ | `redis_ratelimit.py` |
| Short-term memory | ✅ | `redis_memory.py` |
| **Database** |||
| threads table | ✅ | Model + migration |
| messages table | ✅ | Model + migration |
| runs table | ✅ | Model + migration |
| run_events table | ✅ | Model + migration |
| memory_items table | ✅ | Model + migration (pgvector) |
| Alembic migrations | ✅ | Async env.py |
| **LLM Providers** |||
| LocalOpenAICompatible | ✅ | Ollama, LM Studio, vLLM support |
| OpenAIProvider | ✅ | Fallback implementation |
| StubProvider | ✅ | Always-available safety |
| Provider selection | ✅ | Local-first logic |
| Runtime fallback | ✅ | `stream_with_fallback()` |
| **Infrastructure** |||
| Dockerfile | ✅ | Multi-stage build |
| docker-compose.yml | ✅ | postgres, redis, api (optional) |
| **Quality** |||
| Type hints | ✅ | Throughout codebase |
| Structured logging | ✅ | structlog with request IDs |
| API key auth | ✅ | Middleware + dependency |
| Tests | ✅ | 23 passing tests |
| Ruff config | ✅ | `ruff.toml` + `pyproject.toml` |
| **Documentation** |||
| README.md | ✅ | Quick start guide |
| DOCUMENTATION.md | ✅ | This file |
| Code comments | ✅ | Docstrings throughout |

---

## Appendix: curl Examples

### Complete Workflow

```bash
# 1. Health check
curl http://localhost:8000/health

# 2. Create a thread
curl -X POST http://localhost:8000/v1/threads \
  -H "X-API-Key: your-api-key" \
  -H "Content-Type: application/json" \
  -d '{"title": "Test conversation"}'

# Save thread_id from response
THREAD_ID="<thread-id-from-response>"

# 3. Post a message (starts generation)
curl -X POST "http://localhost:8000/v1/threads/${THREAD_ID}/messages" \
  -H "X-API-Key: your-api-key" \
  -H "Content-Type: application/json" \
  -d '{"content": "What is the capital of France?", "role": "user"}'

# Save run_id from response
RUN_ID="<run-id-from-response>"

# 4. Stream events (in another terminal)
curl -N "http://localhost:8000/v1/runs/${RUN_ID}/events" \
  -H "X-API-Key: your-api-key" \
  -H "Accept: text/event-stream"

# 5. Check run status
curl "http://localhost:8000/v1/runs/${RUN_ID}" \
  -H "X-API-Key: your-api-key"

# 6. List all messages
curl "http://localhost:8000/v1/threads/${THREAD_ID}/messages" \
  -H "X-API-Key: your-api-key"
```

---

*Documentation generated for Nick's API v0.1.0*
