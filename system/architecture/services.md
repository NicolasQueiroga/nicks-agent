---
description: Service layer — Redis services, LLM providers, chat runner, and run lifecycle.
---

# Service Layer

## Redis Services

### `redis_client.py`
Singleton async Redis connection. `init_redis()` / `close_redis()` called on app lifespan.

### `redis_events.py`
Redis Streams for SSE. Key per run: `run:{run_id}:events` (⚠️ changed from old `stream:run:{run_id}`). `emit_event()` writes events. SSE endpoint reads and forwards. `MAXLEN ≈ 5000`. Stream TTL: 1 hour after completion, 24h safety TTL.

**DB fallback (Phase 4):** `stream_exists()` checks if Redis stream is alive. `get_events_from_db()` reads from `run_events` table when stream is expired — SSE endpoint replays from DB transparently. Both functions added in #33.

### `redis_memory.py`
Short-term message list per thread. Key: `memory:thread:{thread_id}`. Keeps last N messages (default 50) in a Redis list. `get_or_load_messages()` reads from Redis, falls back to DB.

### `redis_cache.py`
LLM response cache. Key: `cache:llm:{prompt_hash}`. `compute_prompt_hash()` hashes messages. TTL: 10 minutes. Prevents redundant LLM calls for identical prompts.

### `redis_ratelimit.py`
Sliding window rate limiter. Default: 60 requests / 60 seconds. Admin API key bypasses this check.

### `run_lock.py`
Thread-level run locking. Key: `lock:thread:{thread_id}:run`. Cancel flags stored in Redis. `is_cancellation_requested()` polled in generation loop. `release_run_lock()` on run completion.

## LLM Providers

### Provider Selection (`selector.py`)
`stream_with_fallback()` — tries providers in order:
1. Local LLM (if `LOCAL_LLM_BASE_URL` set) — MLX server (port 8100), Ollama, LM Studio, vLLM
2. OpenAI (if `OPENAI_API_KEY` set)
3. Stub (returns deterministic responses for testing)

### `providers.py`
- `LocalLLMProvider` — OpenAI-compatible local endpoint
- `OpenAIProvider` — Standard OpenAI client
- `StubProvider` — Returns predictable strings for testing

### `base.py`
`LLMProvider` ABC with `stream()` async generator method.

## Embedding Services (`services/embedding/`)

### `providers.py`
- `OpenAICompatibleEmbeddingProvider` — calls `/v1/embeddings` endpoint
- Works with MLX embedding server (port 8200), vLLM, any OpenAI-spec server
- Separate `EMBEDDING_BASE_URL` config (decoupled from LLM server)
- Batch embedding support (`EMBEDDING_BATCH_SIZE=32`)
- Cache by content hash in Redis (`EMBEDDING_CACHE_TTL=86400`)

### Celery Tasks
- `embed_messages` — embeds messages after run completion, stores in `memory_items`
- `reembed_all` — batch-resumable re-embedding job for model changes

## Memory Services (`services/memory/`)

### `core.py`
- Core memory CRUD operations for `user_core_memory` table
- Always-in-context facts (name, preferences, active projects)

### `tools.py`
- `core_memory_save` — tool for agent to save facts to core memory
- `core_memory_remove` — tool for agent to remove facts from core memory
- Pydantic schemas for structured tool calls

### `retrieval.py`
- `recall_memories()` — pgvector cosine search with HNSW index
- Graceful degradation on DB/embedding errors
- Config: `memory_recall_enabled`, `memory_recall_k`, `memory_recall_threshold`

### `packer.py`
- `pack_context()` — assembles system prompt (tools + core memory + recalled memories) + conversation history
- `_strip_thinking_tags()` — handles both closed and unclosed `halt` blocks

## Chat Runner (`chat_runner.py`)

Core generation logic used by both asyncio mode and Celery worker.

**Run lifecycle flow:**
1. Message received → create Run (status: `queued`)
2. Cancel-previous: Redis lock checked; prior in-progress run cancelled
3. Generation: `stream_with_fallback()` streams tokens
4. Each token → `emit_event()` to Redis stream (SSE clients receive in real-time)
5. Cancellation: `is_cancellation_requested()` polled each iteration
6. On completion: assistant Message saved, run status → `completed`, terminal event persisted to DB
7. On cancel: partial message saved with `status='partial'`, run → `cancelled`, event persisted to DB
8. On error: retry logic with exponential backoff, run → `failed` after max retries, event persisted to DB

**Event persistence (Phase 4):** Terminal events (`run.completed`, `run.failed`, `run.cancelled`) are written to the `run_events` DB table via `persist_run_events()` — enables DB-based replay after Redis TTL expires.

**Stale run cleanup:**
- `cleanup_stale_runs()` on startup — fix runs stuck in `queued`/`running`
- `start_periodic_cleanup()` — runs every 60 seconds in background

## Celery Worker (`worker/`)

### `celery_app.py`
Celery app using Redis broker. Queues: `default`, `generation`.
Task time limits: hard 600s, soft 540s. Concurrency: 4 workers.

### `tasks.py`
`generate_run(run_id, thread_id)` — Celery task that calls into chat_runner logic.
`prune_old_runs()` — Daily Celery Beat task (03:00 UTC). Soft-deletes runs older than `EVENT_RETENTION_DAYS` by setting `deleted_at`.
Toggle generation with `USE_CELERY=true` env var.

**Asyncio mode (default):** Generation runs as asyncio background task in-process.
**Celery mode:** API enqueues task, worker picks it up independently.
**Beat schedule:** Configured in `celery_app.py` — `prune_old_runs` runs daily at 03:00 UTC.
